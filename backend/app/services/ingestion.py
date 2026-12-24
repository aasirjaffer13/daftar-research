"""Paper ingestion: PDF upload, DOI, arXiv, URL, raw text, external search and reindexing."""

from __future__ import annotations

import hashlib
import json
import re
import uuid
from pathlib import Path
from typing import Any
from urllib.parse import quote, urlparse

import httpx
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import NotFoundError, ValidationError
from app.core.logging import get_logger
from app.db.models import (
    Author,
    CollectionPaper,
    GraphEdge,
    Paper,
    PaperAuthor,
    PaperTopic,
)
from app.graph.builder import build_library_lookup, norm_title
from app.pipelines.ingest_paper import ingest_document, synthetic_abstract_document
from app.pipelines.pdf_parser import ParsedDocument, parse_pdf_bytes, validate_pdf_bytes
from app.pipelines.sections import segment_sections
from app.schemas.paper import TextImportRequest
from app.services.metadata_clients import MetadataClient, normalize_arxiv_id, normalize_doi

logger = get_logger(__name__)

MAX_LOCAL_METADATA_FILE = "metadata_only_papers.jsonl"


def _humanize_filename(name: str | None) -> str | None:
    if not name:
        return None
    stem = Path(name).stem.replace("_", " ").replace("-", " ").strip()
    if len(stem) < 6 or re.fullmatch(r"[0-9a-f\-]{16,}", stem):
        return None
    return stem


def _save_pdf(data: bytes) -> str:
    settings = get_settings()
    settings.ensure_dirs()
    filename = f"{uuid.uuid4().hex}.pdf"
    (settings.upload_dir / filename).write_bytes(data)
    return filename


def _paper_pdf_path(paper: Paper) -> Path | None:
    if not paper.pdf_path:
        return None
    path = get_settings().upload_dir / paper.pdf_path
    return path if path.exists() else None


def set_authors(db: Session, paper: Paper, names: list[str]) -> None:
    clean = [n.strip() for n in dedupe(names) if n and 1 < len(n.strip()) <= 200][:40]
    if not paper.paper_authors:
        for i, name in enumerate(clean):
            author = db.query(Author).filter(Author.name == name).first()
            if author is None:
                author = Author(name=name)
                db.add(author)
                db.flush()
            db.add(PaperAuthor(paper_id=paper.id, author_id=author.id, position=i))
    db.flush()


def dedupe(names: list[str]) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for n in names:
        key = " ".join(n.lower().split())
        if key and key not in seen:
            seen.add(key)
            out.append(" ".join(n.split()))
    return out


def add_to_collection(db: Session, paper_id: int, collection_id: int | None) -> None:
    if collection_id is None:
        return
    exists = (
        db.query(CollectionPaper)
        .filter(CollectionPaper.collection_id == collection_id, CollectionPaper.paper_id == paper_id)
        .first()
    )
    if exists is None:
        db.add(CollectionPaper(collection_id=collection_id, paper_id=paper_id))
        db.flush()


def _find_existing(db: Session, *, doi: str | None = None, arxiv_id: str | None = None, sha256: str | None = None, title: str | None = None) -> Paper | None:
    if sha256:
        hit = db.query(Paper).filter(Paper.sha256 == sha256).first()
        if hit:
            return hit
    if doi:
        hit = db.query(Paper).filter(Paper.doi == doi.lower()).first()
        if hit:
            return hit
    if arxiv_id:
        hit = db.query(Paper).filter(Paper.arxiv_id == arxiv_id).first()
        if hit:
            return hit
    if title:
        nt = norm_title(title)
        if len(nt) > 15:
            for p in db.query(Paper).all():
                if norm_title(p.title) == nt:
                    return p
    return None


def _duplicate_result(paper: Paper, message: str = "Already in the library.") -> dict[str, Any]:
    return {"status": "duplicate", "paper_id": paper.id, "title": paper.title, "message": message, "warnings": []}


def _failed_result(message: str) -> dict[str, Any]:
    return {"status": "failed", "paper_id": None, "title": None, "message": message, "warnings": []}


def _extract_arxiv_id_from_text(text: str) -> str | None:
    m = re.search(r"arXiv[:\s]+(\d{4}\.\d{4,5}|[a-z\-]+(?:\.[A-Z]{2})?/\d{7})", text[:4000], re.IGNORECASE)
    return normalize_arxiv_id(m.group(1)) if m else None


def _abstract_from_doc(doc: ParsedDocument) -> str | None:
    if not doc.full_text:
        return None
    for span in segment_sections(doc.full_text, doc.pages):
        if span.kind == "abstract" and 60 <= len(span.text) <= 4000:
            return span.text
    return None


def _safe_pdf_download(client: MetadataClient, url: str | None) -> tuple[ParsedDocument | None, bytes | None, list[str]]:
    warnings: list[str] = []
    if not url:
        return None, None, warnings
    settings = get_settings()
    data = client.fetch_pdf_bytes(url, max_bytes=settings.max_upload_bytes)
    if not data:
        warnings.append("Open-access PDF could not be downloaded; metadata-only record created.")
        return None, None, warnings
    try:
        validate_pdf_bytes(data, max_bytes=settings.max_upload_bytes)
        doc = parse_pdf_bytes(data, max_pages=settings.max_pdf_pages)
    except ValidationError as exc:
        warnings.append(f"Downloaded PDF was not usable: {exc.message}")
        return None, None, warnings
    return doc, data, warnings


def import_pdf_bytes(
    db: Session,
    data: bytes,
    *,
    filename: str | None = None,
    source: str = "pdf_upload",
    url: str | None = None,
    collection_id: int | None = None,
) -> dict[str, Any]:
    settings = get_settings()
    validate_pdf_bytes(data, max_bytes=settings.max_upload_bytes)
    doc = parse_pdf_bytes(data, max_pages=settings.max_pdf_pages)
    sha = hashlib.sha256(data).hexdigest()

    if not doc.full_text and not doc.title:
        return _failed_result("The PDF contains no extractable text (it may be a scanned image) and no metadata.")

    doi = doc.doi
    arxiv_id = _extract_arxiv_id_from_text(doc.full_text)
    existing = _find_existing(db, doi=doi, arxiv_id=arxiv_id, sha256=sha)
    if existing:
        return _duplicate_result(existing)

    meta: dict[str, Any] = {}
    client = MetadataClient()
    if doi:
        resolved = client.resolve_doi(doi)
        if resolved:
            meta = resolved
    if not meta and arxiv_id:
        resolved = client.resolve_arxiv(arxiv_id)
        if resolved:
            meta = resolved
    if not meta and doc.title:
        # Title-based lookup is intentionally skipped: a same-titled paper may be a different work.
        meta = {}

    # Duplicate check again using resolved identifiers (e.g. PDF had no DOI but metadata resolved one)
    if meta.get("doi") or meta.get("arxiv_id"):
        existing = _find_existing(db, doi=(meta.get("doi") or "").lower() or None, arxiv_id=meta.get("arxiv_id"))
        if existing:
            return _duplicate_result(existing, "Already in the library (matched by resolved identifier).")

    title = (
        (meta.get("title") or "").strip()
        or (doc.title or "").strip()
        or _humanize_filename(filename)
        or "Untitled"
    )
    keywords = meta.get("keywords") or []
    paper = Paper(
        title=title[:1000],
        abstract=meta.get("abstract") or _abstract_from_doc(doc),
        year=meta.get("year"),
        venue=meta.get("venue") or None,
        doi=(meta.get("doi") or doi or None),
        arxiv_id=(meta.get("arxiv_id") or arxiv_id or None),
        url=(meta.get("url") or url or None),
        source=source,
        sha256=sha,
        citation_count=meta.get("citation_count"),
        reference_count=meta.get("reference_count"),
        is_open_access=meta.get("is_open_access"),
        metadata_source=meta.get("source") or "pdf_embedded",
        external_ids=meta.get("external_ids") or {},
        parse_status="pending",
    )
    paper.pdf_path = _save_pdf(data)
    db.add(paper)
    db.flush()
    set_authors(db, paper, meta.get("authors") or doc.authors or [])
    add_to_collection(db, paper.id, collection_id)
    db.commit()
    db.refresh(paper)

    stats = ingest_document(db, paper, doc=doc, metadata=meta, references=meta.get("references"))
    warnings = list(doc.warnings) + list(stats.get("warnings", []))
    if not doc.full_text:
        warnings.append("No extractable text found in the PDF; only metadata was indexed.")
    return {
        "status": "imported",
        "paper_id": paper.id,
        "title": paper.title,
        "message": f"Imported with {stats.get('chunks', 0)} indexed chunks, {stats.get('extractions', 0)} extraction items and {stats.get('edges', 0)} graph edges.",
        "warnings": warnings,
    }


def import_doi(
    db: Session,
    doi: str,
    *,
    download_pdf: bool | None = None,
    collection_id: int | None = None,
) -> dict[str, Any]:
    norm = normalize_doi(doi)
    if not norm:
        raise ValidationError(f"'{doi}' is not a valid DOI. Expected a DOI such as 10.48550/arXiv.1706.03762.")
    existing = _find_existing(db, doi=norm)
    if existing:
        return _duplicate_result(existing)

    client = MetadataClient()
    meta = client.resolve_doi(norm)
    if not meta or not meta.get("title"):
        return _failed_result(
            f"No metadata found for DOI {norm} in OpenAlex, Crossref or Semantic Scholar. Check the DOI or your network connection."
        )
    meta["doi"] = norm

    settings = get_settings()
    want_pdf = settings.oa_pdf_download if download_pdf is None else download_pdf
    doc: ParsedDocument | None = None
    pdf_bytes: bytes | None = None
    warnings: list[str] = []
    if want_pdf:
        pdf_url = meta.get("pdf_url")
        if not pdf_url and settings.unpaywall_email:
            pdf_url = client.unpaywall_pdf_url(norm)
        if pdf_url:
            doc, pdf_bytes, pdf_warnings = _safe_pdf_download(client, pdf_url)
            warnings.extend(pdf_warnings)
        else:
            warnings.append("No open-access PDF URL was found; indexing title and abstract only.")
    if doc is None and meta.get("abstract"):
        doc = synthetic_abstract_document(meta["abstract"])

    paper = Paper(
        title=(meta.get("title") or "Untitled")[:1000],
        abstract=meta.get("abstract"),
        year=meta.get("year"),
        venue=meta.get("venue") or None,
        doi=norm,
        arxiv_id=meta.get("arxiv_id"),
        url=meta.get("url") or f"https://doi.org/{norm}",
        source="doi",
        pdf_path=_save_pdf(pdf_bytes) if (pdf_bytes and doc is not None and doc.pages) else None,
        citation_count=meta.get("citation_count"),
        reference_count=meta.get("reference_count"),
        is_open_access=meta.get("is_open_access"),
        metadata_source=meta.get("source"),
        external_ids=meta.get("external_ids") or {},
        parse_status="pending",
    )
    db.add(paper)
    db.flush()
    set_authors(db, paper, meta.get("authors") or [])
    add_to_collection(db, paper.id, collection_id)
    db.commit()
    db.refresh(paper)

    stats = ingest_document(db, paper, doc=doc, metadata=meta, references=meta.get("references"))
    warnings.extend(stats.get("warnings", []))
    return {
        "status": "imported",
        "paper_id": paper.id,
        "title": paper.title,
        "message": f"Imported from DOI metadata ({meta.get('source') or 'api'}) with {stats.get('chunks', 0)} chunks and {stats.get('edges', 0)} graph edges.",
        "warnings": warnings,
    }


def import_arxiv(
    db: Session,
    arxiv_id: str,
    *,
    download_pdf: bool = True,
    collection_id: int | None = None,
) -> dict[str, Any]:
    aid = normalize_arxiv_id(arxiv_id)
    if not aid:
        raise ValidationError(f"'{arxiv_id}' is not a recognised arXiv identifier (e.g. 1706.03762).")
    existing = _find_existing(db, arxiv_id=aid)
    if existing:
        return _duplicate_result(existing)

    client = MetadataClient()
    meta = client.resolve_arxiv(aid)
    if not meta or not meta.get("title"):
        return _failed_result(f"arXiv metadata for {aid} could not be retrieved. Check the identifier or your network connection.")

    settings = get_settings()
    warnings: list[str] = []
    doc: ParsedDocument | None = None
    pdf_path: str | None = None
    if download_pdf:
        pdf_url = meta.get("pdf_url") or f"https://arxiv.org/pdf/{aid}"
        data = client.fetch_pdf_bytes(pdf_url, max_bytes=settings.max_upload_bytes)
        if data:
            try:
                validate_pdf_bytes(data, max_bytes=settings.max_upload_bytes)
                doc = parse_pdf_bytes(data, max_pages=settings.max_pdf_pages)
                pdf_path = _save_pdf(data)
            except ValidationError as exc:
                warnings.append(f"arXiv PDF was not usable: {exc.message}")
        else:
            warnings.append("arXiv PDF download failed; indexing title and abstract only.")
    if doc is None and meta.get("abstract"):
        doc = synthetic_abstract_document(meta["abstract"])

    paper = Paper(
        title=(meta.get("title") or "Untitled")[:1000],
        abstract=meta.get("abstract"),
        year=meta.get("year"),
        venue=meta.get("venue") or "arXiv",
        doi=meta.get("doi"),
        arxiv_id=aid,
        url=meta.get("url") or f"https://arxiv.org/abs/{aid}",
        source="arxiv",
        pdf_path=pdf_path,
        citation_count=meta.get("citation_count"),
        reference_count=meta.get("reference_count"),
        is_open_access=True,
        metadata_source=meta.get("source"),
        external_ids=meta.get("external_ids") or {"arxiv": aid},
        parse_status="pending",
    )
    db.add(paper)
    db.flush()
    set_authors(db, paper, meta.get("authors") or [])
    add_to_collection(db, paper.id, collection_id)
    db.commit()
    db.refresh(paper)

    stats = ingest_document(db, paper, doc=doc, metadata=meta, references=meta.get("references"))
    warnings.extend(stats.get("warnings", []))
    return {
        "status": "imported",
        "paper_id": paper.id,
        "title": paper.title,
        "message": f"Imported from arXiv ({'full text parsed' if pdf_path else 'abstract only'}) with {stats.get('chunks', 0)} chunks and {stats.get('edges', 0)} graph edges.",
        "warnings": warnings,
    }


_CITATION_META_RE = re.compile(
    r'<meta\s+[^>]*?(?:name|property)=["\'](citation_[a-z_]+|og:title|dc\.title)["\'][^>]*?content=["\']([^"\']+)["\']',
    re.IGNORECASE,
)


def _parse_citation_meta(html_text: str) -> dict[str, Any]:
    tags: dict[str, list[str]] = {}
    for name, content in _CITATION_META_RE.findall(html_text[:400_000]):
        tags.setdefault(name.lower(), []).append(content.strip())
    title = (tags.get("citation_title") or tags.get("og:title") or tags.get("dc.title") or [None])[0]
    doi = (tags.get("citation_doi") or [None])[0]
    year = (tags.get("citation_publication_date") or tags.get("citation_date") or [None])[0]
    year_int = None
    if year:
        m = re.search(r"((?:19|20)\d{2})", year)
        year_int = int(m.group(1)) if m else None
    return {
        "title": title,
        "doi": normalize_doi(doi) if doi else None,
        "authors": tags.get("citation_author", []),
        "year": year_int,
        "venue": (tags.get("citation_journal_title") or tags.get("citation_conference_title") or [None])[0],
        "abstract": (tags.get("citation_abstract") or [None])[0],
        "pdf_url": (tags.get("citation_pdf_url") or [None])[0],
    }


def import_url(db: Session, url: str, *, collection_id: int | None = None) -> dict[str, Any]:
    url = url.strip()
    parsed = urlparse(url)
    if parsed.scheme not in {"http", "https"}:
        raise ValidationError("URL must start with http:// or https://.")
    host = parsed.netloc.lower()
    if "arxiv.org" in host:
        m = re.search(r"/(?:abs|pdf)/(.+?)(?:\.pdf)?$", parsed.path)
        if m:
            return import_arxiv(db, m.group(1), download_pdf=True, collection_id=collection_id)
    if "doi.org" in host:
        doi = parsed.path.lstrip("/")
        return import_doi(db, doi, collection_id=collection_id)

    settings = get_settings()
    client = MetadataClient()
    if parsed.path.lower().endswith(".pdf"):
        data = client.fetch_pdf_bytes(url, max_bytes=settings.max_upload_bytes)
        if not data:
            return _failed_result("The PDF could not be downloaded from that URL.")
        return import_pdf_bytes(db, data, filename=Path(parsed.path).name, source="url", url=url, collection_id=collection_id)

    try:
        with httpx.Client(timeout=client.timeout, follow_redirects=True, headers={"User-Agent": "DAFTAR/0.1"}) as hc:
            resp = hc.get(url)
    except httpx.HTTPError as exc:
        return _failed_result(f"Could not fetch URL: {exc}")
    if resp.status_code != 200:
        return _failed_result(f"URL returned HTTP {resp.status_code}.")
    ctype = resp.headers.get("content-type", "").lower()
    if "pdf" in ctype or resp.content[:5] == b"%PDF-":
        return import_pdf_bytes(db, resp.content, filename=Path(parsed.path).name or "download.pdf", source="url", url=url, collection_id=collection_id)
    meta = _parse_citation_meta(resp.text)
    if meta["doi"]:
        return import_doi(db, meta["doi"], collection_id=collection_id)
    if not meta["title"]:
        return _failed_result("No PDF, DOI or citation metadata was found at that URL.")
    existing = _find_existing(db, title=meta["title"])
    if existing:
        return _duplicate_result(existing)
    doc = None
    pdf_path = None
    warnings: list[str] = []
    if meta["pdf_url"]:
        data = client.fetch_pdf_bytes(meta["pdf_url"], max_bytes=settings.max_upload_bytes)
        if data:
            try:
                validate_pdf_bytes(data, max_bytes=settings.max_upload_bytes)
                doc = parse_pdf_bytes(data, max_pages=settings.max_pdf_pages)
                pdf_path = _save_pdf(data)
            except ValidationError as exc:
                warnings.append(f"Linked PDF was not usable: {exc.message}")
    if doc is None and meta.get("abstract"):
        doc = synthetic_abstract_document(meta["abstract"])
    paper = Paper(
        title=meta["title"][:1000],
        abstract=meta.get("abstract"),
        year=meta.get("year"),
        venue=meta.get("venue"),
        doi=meta.get("doi"),
        url=url,
        source="url",
        pdf_path=pdf_path,
        metadata_source="citation_meta_tags",
        external_ids={},
        parse_status="pending",
    )
    db.add(paper)
    db.flush()
    set_authors(db, paper, meta.get("authors") or [])
    add_to_collection(db, paper.id, collection_id)
    db.commit()
    db.refresh(paper)
    stats = ingest_document(db, paper, doc=doc, metadata={"keywords": []})
    return {
        "status": "imported",
        "paper_id": paper.id,
        "title": paper.title,
        "message": f"Imported from page citation metadata with {stats.get('chunks', 0)} chunks.",
        "warnings": warnings + list(stats.get("warnings", [])),
    }


def import_text(db: Session, payload: TextImportRequest) -> dict[str, Any]:
    text = payload.text.strip()
    if len(text) < 80:
        raise ValidationError("Text must be at least 80 characters.")
    doc = parse_text_document(payload)
    sha = hashlib.sha256(text.encode("utf-8")).hexdigest()
    existing = _find_existing(db, doi=payload.doi, sha256=sha, title=payload.title)
    if existing:
        return _duplicate_result(existing)
    paper = Paper(
        title=payload.title.strip()[:1000],
        abstract=payload.abstract,
        year=payload.year,
        venue=payload.venue,
        doi=normalize_doi(payload.doi) if payload.doi else None,
        source="manual_text",
        sha256=sha,
        metadata_source="manual",
        parse_status="pending",
    )
    db.add(paper)
    db.flush()
    set_authors(db, paper, payload.authors)
    add_to_collection(db, paper.id, payload.collection_id)
    db.commit()
    db.refresh(paper)
    stats = ingest_document(db, paper, doc=doc, metadata={"keywords": []})
    return {
        "status": "imported",
        "paper_id": paper.id,
        "title": paper.title,
        "message": f"Imported raw text with {stats.get('chunks', 0)} chunks.",
        "warnings": stats.get("warnings", []),
    }


def parse_text_document(payload: TextImportRequest) -> ParsedDocument:
    parts: list[str] = []
    if payload.abstract:
        parts.append(f"Abstract\n{payload.abstract.strip()}")
    parts.append(payload.text.strip())
    full_text = "\n\n".join(parts)
    return ParsedDocument(full_text=full_text, pages=[], page_count=0, title=payload.title, authors=list(payload.authors), doi=normalize_doi(payload.doi) if payload.doi else None)


def reprocess_paper(db: Session, paper_id: int, *, embed: bool = True) -> dict[str, Any]:
    paper = db.get(Paper, paper_id)
    if paper is None:
        raise NotFoundError(f"Paper {paper_id} not found.")
    doc: ParsedDocument | None = None
    warnings: list[str] = []
    pdf = _paper_pdf_path(paper)
    if pdf is not None:
        try:
            doc = parse_pdf_bytes(pdf.read_bytes(), max_pages=get_settings().max_pdf_pages)
        except ValidationError as exc:
            warnings.append(f"Stored PDF could not be re-parsed: {exc.message}")
    if doc is None and paper.abstract:
        doc = synthetic_abstract_document(paper.abstract)
    metadata: dict[str, Any] = {}
    if paper.doi:
        resolved = MetadataClient().resolve_doi(paper.doi)
        if resolved:
            metadata = {
                k: v
                for k, v in resolved.items()
                if k in {"keywords", "references", "authors", "citation_count", "reference_count", "venue", "year", "abstract", "is_open_access"}
            }
    has_pdf = doc is not None and bool(doc.pages)
    refs = None if has_pdf else metadata.get("references")
    stats = ingest_document(db, paper, doc=doc, metadata=metadata, references=refs, embed=embed)
    stats["warnings"] = warnings + list(stats.get("warnings", []))
    return stats


def search_external(db: Session, query: str, *, source: str = "openalex", limit: int = 10) -> list[dict[str, Any]]:
    q = query.strip()
    if len(q) < 2:
        raise ValidationError("Search query is too short.")
    client = MetadataClient()
    results: list[dict[str, Any]] = []
    if source == "arxiv":
        results = client.arxiv_search(q, limit=limit)
    else:
        try:
            results = client.openalex_search(q, limit=limit)
        except Exception as exc:  # pragma: no cover
            logger.warning("OpenAlex search failed: %s", exc)
        if not results:
            results = client.arxiv_search(q, limit=limit)
    library = build_library_lookup(db.query(Paper).all())
    out: list[dict[str, Any]] = []
    for r in results:
        doi = (r.get("doi") or "").lower() or None
        in_lib = bool((doi and doi in library["doi"]) or (r.get("arxiv_id") and r["arxiv_id"] in library.get("arxiv", {})))
        abstract = r.get("abstract") or ""
        out.append(
            {
                "title": r.get("title"),
                "year": r.get("year"),
                "venue": r.get("venue"),
                "doi": doi,
                "arxiv_id": r.get("arxiv_id"),
                "authors": (r.get("authors") or [])[:8],
                "citation_count": r.get("citation_count"),
                "is_open_access": r.get("is_open_access"),
                "abstract": abstract[:500] + ("…" if len(abstract) > 500 else ""),
                "source": r.get("source"),
                "in_library": in_lib,
            }
        )
    return out


def delete_paper(db: Session, paper_id: int) -> None:
    paper = db.get(Paper, paper_id)
    if paper is None:
        raise NotFoundError(f"Paper {paper_id} not found.")
    pdf = _paper_pdf_path(paper)
    db.query(GraphEdge).filter(GraphEdge.target_id == f"paper:{paper_id}").delete(synchronize_session=False)
    # Null out references from other papers pointing at this one
    from app.db.models import Citation

    db.query(Citation).filter(Citation.resolved_paper_id == paper_id).update({"resolved_paper_id": None}, synchronize_session=False)
    db.query(PaperTopic).filter(PaperTopic.paper_id == paper_id).delete(synchronize_session=False)
    db.delete(paper)
    db.commit()
    if pdf is not None:
        try:
            pdf.unlink(missing_ok=True)
        except OSError:  # pragma: no cover
            pass


def library_counts(db: Session) -> dict[str, int]:
    return {
        "papers": db.query(Paper).count(),
        "with_fulltext": db.query(Paper).filter(Paper.has_fulltext.is_(True)).count(),
        "parsed": db.query(Paper).filter(Paper.parse_status == "parsed").count(),
    }
