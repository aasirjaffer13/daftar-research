"""Per-paper processing pipeline: sections → chunks → embeddings → extraction → topics → citations → graph."""

from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from app.core.logging import get_logger
from app.db.base import utcnow
from app.db.models import (
    Chunk,
    Citation,
    Embedding,
    Extraction,
    GraphEdge,
    Paper,
    PaperTopic,
    Section,
    Topic,
)
from app.extraction.paper_analysis import FIELDS, TextSection, analyze_paper
from app.graph.builder import build_edges_for_paper, build_library_lookup, norm_title, persist_edges
from app.pipelines.pdf_parser import ParsedDocument
from app.pipelines.references import parse_reference_list
from app.pipelines.sections import EXCLUDED_KINDS, chunk_section, segment_sections
from app.retrieval.service import ensure_embeddings

logger = get_logger(__name__)

MAX_TOPICS = 10


def synthetic_abstract_document(abstract: str) -> ParsedDocument:
    """Wrap an abstract so the section/chunk/extraction pipeline can run without a PDF."""
    text = f"Abstract\n{abstract.strip()}"
    return ParsedDocument(full_text=text, pages=[], page_count=0)


def _cleanup_children(db: Session, paper_id: int) -> None:
    chunk_ids = [row[0] for row in db.query(Chunk.id).filter(Chunk.paper_id == paper_id).all()]
    if chunk_ids:
        for i in range(0, len(chunk_ids), 800):
            db.query(Embedding).filter(Embedding.chunk_id.in_(chunk_ids[i : i + 800])).delete(synchronize_session=False)
    db.query(Chunk).filter(Chunk.paper_id == paper_id).delete(synchronize_session=False)
    db.query(Section).filter(Section.paper_id == paper_id).delete(synchronize_session=False)
    db.query(Extraction).filter(Extraction.paper_id == paper_id).delete(synchronize_session=False)
    db.query(GraphEdge).filter(GraphEdge.paper_id == paper_id).delete(synchronize_session=False)
    db.query(Citation).filter(Citation.paper_id == paper_id).delete(synchronize_session=False)
    db.query(PaperTopic).filter(PaperTopic.paper_id == paper_id).delete(synchronize_session=False)
    db.flush()


def _upsert_topics(db: Session, paper: Paper, topic_defs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    existing = {t.name: t for t in db.query(Topic).all()}
    linked: set[int] = set()
    out: list[dict[str, Any]] = []
    for t in topic_defs:
        raw_name = (t.get("name") or "").strip()
        if not raw_name:
            continue
        name = " ".join(raw_name.lower().split())[:160]
        display = (t.get("display_name") or raw_name).strip()[:160]
        topic = existing.get(name)
        if topic is None:
            topic = Topic(name=name, display_name=display)
            db.add(topic)
            db.flush()
            existing[name] = topic
        if topic.id in linked:
            continue
        linked.add(topic.id)
        db.add(
            PaperTopic(
                paper_id=paper.id,
                topic_id=topic.id,
                score=float(t.get("score", 0.0) or 0.0),
                source=str(t.get("source", "extracted"))[:24],
            )
        )
        out.append({"name": name, "display_name": topic.display_name, "score": float(t.get("score", 0.0) or 0.0), "source": t.get("source", "extracted")})
        if len(out) >= MAX_TOPICS:
            break
    return out


def _resolve_reference_target(ref: dict[str, Any], library: dict[str, Any], self_id: int) -> int | None:
    doi = (ref.get("doi") or "").lower()
    if doi and doi in library["doi"]:
        pid = library["doi"][doi]
        return pid if pid != self_id else None
    arxiv = ref.get("arxiv_id")
    if arxiv and arxiv in library.get("arxiv", {}):
        pid = library["arxiv"][arxiv]
        return pid if pid != self_id else None
    nt = norm_title(ref.get("title") or "")
    if len(nt) >= 12:
        pid = library["title"].get(nt)
        if pid is None:
            for long_title, cand in library.get("titles_long", []):
                if len(nt) > 25 and (nt in long_title or long_title in nt):
                    pid = cand
                    break
        if pid is not None and pid != self_id:
            return pid
    return None


def ingest_document(
    db: Session,
    paper: Paper,
    *,
    doc: ParsedDocument | None,
    metadata: dict[str, Any] | None = None,
    references: list[dict[str, Any]] | None = None,
    embed: bool = True,
) -> dict[str, Any]:
    """(Re)build all derived data for ``paper`` from ``doc`` and optional API metadata."""
    metadata = metadata or {}
    warnings: list[str] = []
    stats: dict[str, Any] = {}

    # Scalar metadata enrichment (never overwrite existing resolved values with None)
    for field in ("abstract", "year", "venue", "doi", "arxiv_id", "url", "citation_count", "reference_count", "is_open_access"):
        if getattr(paper, field, None) in (None, "") and metadata.get(field) not in (None, "", []):
            setattr(paper, field, metadata[field])
    if not paper.title or paper.title.strip().lower() in {"untitled", "unknown"}:
        if metadata.get("title"):
            paper.title = metadata["title"]
    if metadata.get("citation_count") is not None:
        paper.citation_count = metadata["citation_count"]
    if metadata.get("reference_count") is not None:
        paper.reference_count = metadata["reference_count"]

    _cleanup_children(db, paper.id)
    span_list = []
    full_text = doc.full_text if doc is not None else ""
    pages = doc.pages if doc is not None else []

    if full_text.strip():
        span_list = segment_sections(full_text, pages)
    if not span_list and paper.abstract:
        span_list = []
        from app.pipelines.sections import SectionSpan

        span_list = [
            SectionSpan(
                title="Abstract",
                kind="abstract",
                ordinal=0,
                char_start=0,
                char_end=len(paper.abstract),
                page_start=None,
                page_end=None,
                text=paper.abstract.strip(),
            )
        ]
        full_text = paper.abstract
        pages = []
        if doc is None:
            doc = synthetic_abstract_document(paper.abstract)

    has_body = any(s.kind not in {"abstract"} and len(s.text) > 50 for s in span_list)
    paper.has_fulltext = bool(pages) and has_body
    if not span_list:
        paper.parse_status = "metadata_only"
        paper.parse_error = None
        # still capture authors/topics in the graph
        paper.paper_authors  # ensure loaded
        db.flush()
        from app.db.models import Author, PaperAuthor

        # ensure author rows exist
        if not paper.paper_authors and metadata.get("authors"):
            for i, name in enumerate(metadata["authors"]):
                name = name.strip()
                if not name:
                    continue
                author = db.query(Author).filter(Author.name == name).first() or Author(name=name)
                db.add(author)
                db.flush()
                db.add(PaperAuthor(paper_id=paper.id, author_id=author.id, position=i))
        db.flush()
        db.refresh(paper)
        analysis = analyze_paper(paper.title, paper.abstract, [], [])
        topic_defs = [
            {**kp, "source": "keyphrase"} for kp in analysis.keyphrases[:6]
        ] + [
            {"name": k, "display_name": k, "score": 0.4, "source": "external"}
            for k in (metadata.get("keywords") or [])[:6]
            if isinstance(k, str)
        ]
        topics = _upsert_topics(db, paper, topic_defs)
        library = build_library_lookup(db.query(Paper).all())
        edges = build_edges_for_paper(
            paper,
            sections=[],
            pages=[],
            topics=topics,
            keyphrases=analysis.keyphrases[:6],
            methods=[],
            datasets=[],
            limitations=[],
            citations=[],
            library=library,
            primary_keyphrases=[kp["name"] for kp in analysis.keyphrases[:2]],
        )
        stats["edges"] = persist_edges(db, paper.id, edges)
        paper.updated_at = utcnow()
        db.commit()
        stats.update({"sections": 0, "chunks": 0, "extractions": 0, "topics": len(topics), "citations": 0, "embedded": 0})
        return stats

    # 1) Sections
    section_models: list[Section] = []
    for span in span_list:
        sec = Section(
            paper_id=paper.id,
            title=span.title[:255],
            kind=span.kind,
            ordinal=span.ordinal,
            page_start=span.page_start,
            page_end=span.page_end,
            char_start=span.char_start,
            char_end=span.char_end,
            text=span.text,
        )
        db.add(sec)
        section_models.append(sec)
    db.flush()
    stats["sections"] = len(section_models)

    # 2) Chunks
    chunk_models: list[Chunk] = []
    ordinal = 0
    for sec, span in zip(section_models, span_list, strict=True):
        if span.kind in EXCLUDED_KINDS:
            continue
        for cspan in chunk_section(span.text, span.char_start, pages):
            chunk = Chunk(
                paper_id=paper.id,
                section_id=sec.id,
                ordinal=ordinal,
                page=cspan.page,
                char_start=cspan.char_start,
                char_end=cspan.char_end,
                text=cspan.text,
            )
            db.add(chunk)
            chunk_models.append(chunk)
            ordinal += 1
    db.flush()
    stats["chunks"] = len(chunk_models)
    # Commit parsed structure before the optional embedding step so a failed
    # model download cannot roll back the parsed paper.
    db.commit()

    # Abstract fallback from parsed sections
    abstract_span = next((s for s in span_list if s.kind == "abstract"), None)
    if not paper.abstract and abstract_span is not None:
        candidate = abstract_span.text.strip()
        if 60 <= len(candidate) <= 4000:
            paper.abstract = candidate

    # 3) Embeddings
    if embed and chunk_models:
        try:
            emb = ensure_embeddings(db, items=[(c.id, paper.title, c.text) for c in chunk_models])
            stats["embedded"] = emb["embedded"]
            stats["embedding_model"] = emb["model"]
        except Exception as exc:  # pragma: no cover - runtime robustness
            logger.warning("Embedding step failed for paper %s: %s", paper.id, exc)
            db.rollback()
            warnings.append(
                "Embedding step failed; chunks are stored and searchable via BM25. Reindex to generate vectors."
            )
            stats["embedded"] = 0
    else:
        stats["embedded"] = 0

    # 4) Structured extraction
    text_sections = [
        TextSection(
            title=s.title,
            kind=s.kind,
            text=s.text,
            char_start=s.char_start or 0,
            char_end=s.char_end,
            page_start=s.page_start,
            ordinal=s.ordinal,
        )
        for s, sp in zip(section_models, span_list, strict=True)
        if s.kind not in {"references", "acknowledgements", "front_matter"}
    ]
    analysis = analyze_paper(paper.title, paper.abstract, text_sections, pages)
    extraction_count = 0
    for fld in FIELDS:
        for idx, item in enumerate(analysis.fields.get(fld, [])):
            db.add(
                Extraction(
                    paper_id=paper.id,
                    field=fld,
                    value=item["value"][:4000],
                    evidence_quote=item["evidence_quote"][:4000],
                    section_title=(item.get("section_title") or None),
                    page=item.get("page"),
                    char_start=item.get("char_start"),
                    char_end=item.get("char_end"),
                    confidence=float(item.get("confidence", 0.5)),
                    method=item.get("method", "rule"),
                    ordinal=idx,
                )
            )
            extraction_count += 1
    stats["extractions"] = extraction_count

    # 5) Topics
    topic_defs: list[dict[str, Any]] = []
    for kp in analysis.keyphrases:
        topic_defs.append({"name": kp["name"], "display_name": kp["display_name"], "score": kp["score"], "source": "keyphrase"})
    for kw in metadata.get("keywords") or []:
        if isinstance(kw, str) and 2 <= len(kw) <= 80:
            topic_defs.append({"name": kw, "display_name": kw, "score": 0.4, "source": "external"})
    topics = _upsert_topics(db, paper, topic_defs)
    stats["topics"] = len(topics)

    # 6) Citations
    ref_section = next((sp for sp in span_list if sp.kind == "references"), None)
    ref_dicts: list[dict[str, Any]] = []
    if references:
        for r in references:
            if not isinstance(r, dict):
                continue
            ref_dicts.append(
                {
                    "raw_reference": (r.get("raw_reference") or r.get("title") or "")[:2000],
                    "title": r.get("title"),
                    "authors_text": r.get("authors_text") or r.get("authors"),
                    "year": r.get("year") if isinstance(r.get("year"), int) else _safe_year(r.get("year")),
                    "venue": r.get("venue"),
                    "doi": (r.get("doi") or "").lower() or None,
                    "arxiv_id": r.get("arxiv_id"),
                }
            )
        if not ref_section and ref_dicts:
            # references came from an API, not from PDF text; ordinal is API order
            pass
    elif ref_section is not None:
        ref_dicts = parse_reference_list(ref_section.text)

    ref_dicts = [r for r in ref_dicts if r.get("raw_reference") or r.get("title") or r.get("doi")]
    library = build_library_lookup(db.query(Paper).all())
    # ensure the current paper itself is in the lookup
    if paper.doi:
        library["doi"].setdefault(paper.doi.lower(), paper.id)
    if paper.arxiv_id:
        library.setdefault("arxiv", {}).setdefault(paper.arxiv_id, paper.id)
    citation_models: list[Citation] = []
    for idx, r in enumerate(ref_dicts[:150]):
        target = _resolve_reference_target(r, library, paper.id)
        cit = Citation(
            paper_id=paper.id,
            ordinal=idx,
            raw_reference=(r.get("raw_reference") or r.get("title") or r.get("doi") or "")[:4000],
            title=(r.get("title") or None),
            authors_text=(r.get("authors_text") or None),
            year=r.get("year"),
            venue=(r.get("venue") or None),
            doi=(r.get("doi") or None),
            arxiv_id=(r.get("arxiv_id") or None),
            resolved_paper_id=target,
        )
        db.add(cit)
        citation_models.append(cit)
    db.flush()
    stats["citations"] = len(citation_models)

    # 7) Knowledge graph edges
    edges = build_edges_for_paper(
        paper,
        sections=text_sections,
        pages=pages,
        topics=topics,
        keyphrases=analysis.keyphrases,
        methods=analysis.methods,
        datasets=analysis.datasets,
        limitations=analysis.fields.get("limitations", []),
        citations=citation_models,
        library=library,
        primary_keyphrases=[kp["name"] for kp in analysis.keyphrases[:2]],
    )
    stats["edges"] = persist_edges(db, paper.id, edges)

    paper.parse_status = "parsed"
    paper.parse_error = None
    paper.updated_at = utcnow()
    db.commit()
    stats["warnings"] = warnings
    return stats


def _safe_year(value: Any) -> int | None:
    if value is None:
        return None
    try:
        year = int(str(value)[:4])
        return year if 1500 <= year <= 2100 else None
    except (TypeError, ValueError):
        return None
