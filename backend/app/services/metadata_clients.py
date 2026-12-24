"""Metadata clients for Crossref, OpenAlex, Semantic Scholar, arXiv and Unpaywall.

Design:
* All calls are optional and degrade gracefully (``None`` / empty list) with logs.
* Polite-pool identifiers come from settings; no secret is hardcoded.
* Output is normalised into a single ``PaperMetadata`` dict shape.
"""

from __future__ import annotations

import html
import re
import time
import xml.etree.ElementTree as ET
from typing import Any
from urllib.parse import quote

import httpx

from app.core.config import get_settings
from app.core.logging import get_logger

logger = get_logger(__name__)

USER_AGENT = "DAFTAR/0.1 (research intelligence; mailto:daftar@example.org)"
ATOM_NS = {"a": "http://www.w3.org/2005/Atom", "arxiv": "http://arxiv.org/schemas/atom"}


def normalize_doi(raw: str) -> str | None:
    if not raw:
        return None
    doi = raw.strip()
    doi = re.sub(r"^(https?://(dx\.)?doi\.org/|doi:\s*)", "", doi, flags=re.IGNORECASE).strip()
    doi = doi.rstrip(".,;)]}")
    if not re.match(r"^10\.\d{4,9}/\S+$", doi):
        return None
    return doi.lower()


def normalize_arxiv_id(raw: str) -> str | None:
    if not raw:
        return None
    s = raw.strip()
    s = re.sub(r"^https?://(www\.)?arxiv\.org/(abs|pdf)/", "", s, flags=re.IGNORECASE)
    s = re.sub(r"^arxiv:\s*", "", s, flags=re.IGNORECASE)
    s = re.sub(r"\.pdf$", "", s)
    s = re.sub(r"v\d+$", "", s)
    if re.match(r"^\d{4}\.\d{4,5}$", s) or re.match(r"^[a-z\-]+(\.[A-Z]{2})?/\d{7}$", s):
        return s
    return None


def _strip_tags(text: str | None) -> str | None:
    if not text:
        return None
    cleaned = re.sub(r"<[^>]+>", " ", text)
    cleaned = html.unescape(re.sub(r"\s+", " ", cleaned)).strip()
    return cleaned or None


def _empty_metadata(source: str) -> dict[str, Any]:
    return {
        "title": None,
        "abstract": None,
        "year": None,
        "venue": None,
        "doi": None,
        "arxiv_id": None,
        "authors": [],
        "url": None,
        "pdf_url": None,
        "citation_count": None,
        "reference_count": None,
        "is_open_access": None,
        "keywords": [],
        "references": [],
        "external_ids": {},
        "source": source,
    }


def _merge_metadata(base: dict[str, Any], extra: dict[str, Any]) -> dict[str, Any]:
    """Fill missing fields of ``base`` from ``extra`` without overwriting resolved values."""
    for key, value in extra.items():
        if key in {"authors", "keywords", "references", "external_ids"}:
            if not base.get(key) and value:
                base[key] = value
            elif key == "external_ids" and value:
                merged = dict(base.get("external_ids") or {})
                for k, v in value.items():
                    merged.setdefault(k, v)
                base[key] = merged
        elif base.get(key) in (None, "", []) and value not in (None, "", []):
            base[key] = value
    return base


class MetadataClient:
    def __init__(self, timeout: float | None = None) -> None:
        self.settings = get_settings()
        self.timeout = timeout or self.settings.http_timeout_seconds
        self.headers = {"User-Agent": USER_AGENT, "Accept": "application/json"}

    # ── low-level ────────────────────────────────────────────────────────────
    def _get(self, url: str, *, params: dict | None = None, headers: dict | None = None, retries: int = 2):
        hdrs = {**self.headers, **(headers or {})}
        last_exc: Exception | None = None
        for attempt in range(retries + 1):
            try:
                with httpx.Client(timeout=self.timeout, follow_redirects=True, headers=hdrs) as client:
                    resp = client.get(url, params=params)
                if resp.status_code == 200:
                    return resp
                if resp.status_code == 404:
                    return None
                if resp.status_code in (429, 500, 502, 503, 504) and attempt < retries:
                    time.sleep(1.2 * (attempt + 1))
                    continue
                logger.warning("GET %s -> HTTP %s", url, resp.status_code)
                return None
            except httpx.HTTPError as exc:
                last_exc = exc
                if attempt < retries:
                    time.sleep(1.0 * (attempt + 1))
                    continue
        logger.warning("GET %s failed: %s", url, last_exc)
        return None

    def _get_json(self, url: str, *, params: dict | None = None, headers: dict | None = None):
        resp = self._get(url, params=params, headers=headers)
        if resp is None:
            return None
        try:
            return resp.json()
        except ValueError:
            logger.warning("Non-JSON response from %s", url)
            return None

    # ── Crossref ─────────────────────────────────────────────────────────────
    def crossref_by_doi(self, doi: str) -> dict[str, Any] | None:
        doi = normalize_doi(doi) or doi
        params = {}
        if self.settings.crossref_mailto:
            params["mailto"] = self.settings.crossref_mailto
        data = self._get_json(f"https://api.crossref.org/works/{quote(doi, safe='')}", params=params)
        if not data or "message" not in data:
            return None
        msg = data["message"]
        meta = _empty_metadata("crossref")
        titles = msg.get("title") or []
        meta["title"] = _strip_tags(titles[0]) if titles else None
        meta["abstract"] = _strip_tags(msg.get("abstract"))
        year = None
        for key in ("published", "published-print", "published-online", "issued", "created"):
            parts = (msg.get(key) or {}).get("date-parts") or []
            if parts and parts[0] and isinstance(parts[0][0], int):
                year = parts[0][0]
                break
        meta["year"] = year
        containers = msg.get("container-title") or []
        meta["venue"] = containers[0] if containers else (msg.get("publisher") or None)
        meta["doi"] = normalize_doi(msg.get("DOI") or doi)
        meta["url"] = msg.get("URL")
        meta["authors"] = [
            " ".join(p for p in (a.get("given"), a.get("family")) if p).strip()
            for a in (msg.get("author") or [])
            if (a.get("given") or a.get("family"))
        ]
        meta["citation_count"] = msg.get("is-referenced-by-count")
        meta["reference_count"] = msg.get("reference-count")
        refs = []
        for ref in msg.get("reference") or []:
            if not isinstance(ref, dict):
                continue
            refs.append(
                {
                    "title": _strip_tags(ref.get("article-title") or ref.get("volume-title") or ref.get("unstructured")),
                    "doi": normalize_doi(ref.get("DOI") or "") or None,
                    "year": str(ref.get("year")) if ref.get("year") else None,
                    "authors_text": ref.get("author"),
                    "venue": ref.get("journal-title"),
                    "raw_reference": ref.get("unstructured") or ref.get("article-title") or "",
                }
            )
        meta["references"] = refs
        meta["keywords"] = [k for k in (msg.get("subject") or []) if isinstance(k, str)]
        return meta

    # ── OpenAlex ─────────────────────────────────────────────────────────────
    @staticmethod
    def _abstract_from_inverted(inv: dict | None) -> str | None:
        if not inv:
            return None
        pairs: list[tuple[int, str]] = []
        for word, positions in inv.items():
            for pos in positions or []:
                pairs.append((int(pos), word))
        if not pairs:
            return None
        pairs.sort()
        return " ".join(w for _, w in pairs)

    @staticmethod
    def _openalex_work_url(identifier: str) -> str:
        if identifier.lower().startswith("doi:"):
            return f"https://api.openalex.org/works/{quote(identifier, safe=':/.')}"
        if identifier.lower().startswith("https://doi.org/"):
            return f"https://api.openalex.org/works/{quote(identifier, safe=':/.')}"
        if identifier.startswith("W"):
            return f"https://api.openalex.org/works/{identifier}"
        return f"https://api.openalex.org/works/doi:{quote(identifier, safe='/')}"

    def openalex_by_identifier(self, identifier: str) -> dict[str, Any] | None:
        params = {}
        if self.settings.openalex_mailto:
            params["mailto"] = self.settings.openalex_mailto
        data = self._get_json(self._openalex_work_url(identifier), params=params)
        if not data or not data.get("id"):
            return None
        return self._parse_openalex_work(data)

    def _parse_openalex_work(self, w: dict[str, Any]) -> dict[str, Any]:
        meta = _empty_metadata("openalex")
        meta["title"] = _strip_tags(w.get("display_name") or w.get("title"))
        meta["abstract"] = self._abstract_from_inverted(w.get("abstract_inverted_index"))
        meta["year"] = w.get("publication_year")
        primary = w.get("primary_location") or {}
        source = primary.get("source") or {}
        meta["venue"] = source.get("display_name")
        meta["doi"] = normalize_doi(w.get("doi") or "")
        meta["url"] = primary.get("landing_page_url") or w.get("doi")
        meta["authors"] = [
            (a.get("author") or {}).get("display_name", "").strip()
            for a in (w.get("authorships") or [])
            if (a.get("author") or {}).get("display_name")
        ]
        meta["citation_count"] = w.get("cited_by_count")
        meta["reference_count"] = len(w.get("referenced_works") or []) or None
        oa = w.get("open_access") or {}
        best = w.get("best_oa_location") or {}
        meta["is_open_access"] = oa.get("is_oa")
        meta["pdf_url"] = best.get("pdf_url")
        if not meta["url"] and oa.get("oa_url"):
            meta["url"] = oa.get("oa_url")
        ids = w.get("ids") or {}
        ext: dict[str, str] = {}
        for key in ("openalex", "doi", "arxiv", "semantic_scholar", "pubmed"):
            if ids.get(key):
                ext[key] = ids[key]
        if w.get("id"):
            ext.setdefault("openalex", w["id"])
            ext["openalex_id"] = w["id"].rsplit("/", 1)[-1]
        arxiv = ids.get("arxiv")
        if arxiv:
            meta["arxiv_id"] = normalize_arxiv_id(arxiv)
        meta["external_ids"] = ext
        keywords = []
        for kw in w.get("keywords") or []:
            if isinstance(kw, dict) and kw.get("display_name"):
                keywords.append(kw["display_name"])
        for topic in [w.get("primary_topic")] + list(w.get("topics") or []):
            if isinstance(topic, dict) and topic.get("display_name"):
                keywords.append(topic["display_name"])
        meta["keywords"] = list(dict.fromkeys(keywords))
        return meta

    def openalex_search(self, query: str, *, limit: int = 10) -> list[dict[str, Any]]:
        params: dict[str, Any] = {
            "search": query,
            "per-page": min(max(limit, 1), 25),
            "select": "id,doi,display_name,publication_year,primary_location,authorships,cited_by_count,open_access,abstract_inverted_index,ids",
        }
        if self.settings.openalex_mailto:
            params["mailto"] = self.settings.openalex_mailto
        data = self._get_json("https://api.openalex.org/works", params=params)
        if not data:
            return []
        return [self._parse_openalex_work(w) for w in data.get("results") or []]

    def openalex_cited_by(self, openalex_id: str, *, limit: int = 25) -> list[dict[str, Any]]:
        params: dict[str, Any] = {
            "filter": f"cites:{openalex_id}",
            "per-page": min(max(limit, 1), 50),
            "sort": "cited_by_count:desc",
            "select": "id,doi,display_name,publication_year,primary_location,authorships,cited_by_count",
        }
        if self.settings.openalex_mailto:
            params["mailto"] = self.settings.openalex_mailto
        data = self._get_json("https://api.openalex.org/works", params=params)
        if not data:
            return []
        return [self._parse_openalex_work(w) for w in data.get("results") or []]

    # ── Semantic Scholar ─────────────────────────────────────────────────────
    def _s2_headers(self) -> dict[str, str]:
        headers = {}
        if self.settings.s2_api_key:
            headers["x-api-key"] = self.settings.s2_api_key
        return headers

    def s2_by_doi(self, doi: str) -> dict[str, Any] | None:
        doi = normalize_doi(doi) or doi
        fields = (
            "title,abstract,year,venue,authors,externalIds,citationCount,referenceCount,"
            "openAccessPdf,url,fieldsOfStudy"
        )
        data = self._get_json(
            f"https://api.semanticscholar.org/graph/v1/paper/DOI:{quote(doi, safe='')}",
            params={"fields": fields},
            headers=self._s2_headers(),
        )
        if not data or not data.get("title"):
            return None
        return self._parse_s2(data)

    def s2_by_arxiv(self, arxiv_id: str) -> dict[str, Any] | None:
        fields = (
            "title,abstract,year,venue,authors,externalIds,citationCount,referenceCount,"
            "openAccessPdf,url,fieldsOfStudy"
        )
        data = self._get_json(
            f"https://api.semanticscholar.org/graph/v1/paper/ARXIV:{quote(arxiv_id, safe='')}",
            params={"fields": fields},
            headers=self._s2_headers(),
        )
        if not data or not data.get("title"):
            return None
        return self._parse_s2(data)

    def _parse_s2(self, data: dict[str, Any]) -> dict[str, Any]:
        meta = _empty_metadata("semantic_scholar")
        meta["title"] = data.get("title")
        meta["abstract"] = data.get("abstract")
        meta["year"] = data.get("year")
        meta["venue"] = data.get("venue") or None
        ext = data.get("externalIds") or {}
        meta["doi"] = normalize_doi(ext.get("DOI") or "")
        if ext.get("ArXiv"):
            meta["arxiv_id"] = normalize_arxiv_id(ext["ArXiv"])
        meta["authors"] = [a.get("name", "").strip() for a in (data.get("authors") or []) if a.get("name")]
        meta["citation_count"] = data.get("citationCount")
        meta["reference_count"] = data.get("referenceCount")
        meta["url"] = data.get("url")
        pdf = data.get("openAccessPdf") or {}
        meta["pdf_url"] = pdf.get("url")
        if pdf.get("url"):
            meta["is_open_access"] = True
        meta["external_ids"] = {k: str(v) for k, v in ext.items() if v}
        meta["keywords"] = list(data.get("fieldsOfStudy") or [])
        return meta

    def s2_references(self, paper_id: str, *, limit: int = 40) -> list[dict[str, Any]]:
        """``paper_id`` is a Semantic Scholar id or ``DOI:...``/``ARXIV:...`` prefixed id."""
        fields = "title,year,venue,authors,externalIds,abstract,citationCount"
        data = self._get_json(
            f"https://api.semanticscholar.org/graph/v1/paper/{quote(paper_id, safe=':')}/references",
            params={"fields": fields, "limit": min(max(limit, 1), 100)},
            headers=self._s2_headers(),
        )
        if not data:
            return []
        out = []
        for item in data.get("data") or []:
            cited = item.get("citedPaper") or {}
            if cited.get("title"):
                out.append(self._parse_s2(cited))
        return out

    def s2_citations(self, paper_id: str, *, limit: int = 25) -> list[dict[str, Any]]:
        fields = "title,year,venue,authors,externalIds,abstract,citationCount"
        data = self._get_json(
            f"https://api.semanticscholar.org/graph/v1/paper/{quote(paper_id, safe=':')}/citations",
            params={"fields": fields, "limit": min(max(limit, 1), 100)},
            headers=self._s2_headers(),
        )
        if not data:
            return []
        out = []
        for item in data.get("data") or []:
            citing = item.get("citingPaper") or {}
            if citing.get("title"):
                out.append(self._parse_s2(citing))
        return out

    # ── arXiv ────────────────────────────────────────────────────────────────
    def arxiv_by_id(self, arxiv_id: str) -> dict[str, Any] | None:
        aid = normalize_arxiv_id(arxiv_id)
        if not aid:
            return None
        resp = self._get("https://export.arxiv.org/api/query", params={"id_list": aid})
        if resp is None:
            return None
        entries = self._parse_arxiv_feed(resp.text)
        return entries[0] if entries else None

    def arxiv_search(self, query: str, *, limit: int = 10) -> list[dict[str, Any]]:
        resp = self._get(
            "https://export.arxiv.org/api/query",
            params={"search_query": f"all:{query}", "max_results": min(max(limit, 1), 25), "sortBy": "relevance"},
        )
        if resp is None:
            return []
        return self._parse_arxiv_feed(resp.text)

    def _parse_arxiv_feed(self, xml_text: str) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        try:
            root = ET.fromstring(xml_text)
        except ET.ParseError:
            return out
        for entry in root.findall("a:entry", ATOM_NS):
            meta = _empty_metadata("arxiv")
            id_url = (entry.findtext("a:id", default="", namespaces=ATOM_NS) or "").strip()
            meta["arxiv_id"] = normalize_arxiv_id(id_url)
            meta["title"] = _strip_tags(entry.findtext("a:title", default="", namespaces=ATOM_NS))
            meta["abstract"] = _strip_tags(entry.findtext("a:summary", default="", namespaces=ATOM_NS))
            published = entry.findtext("a:published", default="", namespaces=ATOM_NS) or ""
            meta["year"] = int(published[:4]) if published[:4].isdigit() else None
            meta["authors"] = [
                (a.findtext("a:name", default="", namespaces=ATOM_NS) or "").strip()
                for a in entry.findall("a:author", ATOM_NS)
            ]
            meta["authors"] = [a for a in meta["authors"] if a]
            journal_ref = entry.findtext("arxiv:journal_ref", default="", namespaces=ATOM_NS)
            doi = entry.findtext("arxiv:doi", default="", namespaces=ATOM_NS)
            meta["venue"] = _strip_tags(journal_ref) or "arXiv"
            meta["doi"] = normalize_doi(doi) if doi else None
            meta["url"] = f"https://arxiv.org/abs/{meta['arxiv_id']}" if meta["arxiv_id"] else id_url
            meta["pdf_url"] = f"https://arxiv.org/pdf/{meta['arxiv_id']}" if meta["arxiv_id"] else None
            meta["is_open_access"] = True
            meta["external_ids"] = {"arxiv": meta["arxiv_id"]} if meta["arxiv_id"] else {}
            out.append(meta)
        return out

    # ── Unpaywall (open-access PDF discovery for DOI imports) ───────────────
    def unpaywall_pdf_url(self, doi: str) -> str | None:
        email = self.settings.unpaywall_email or self.settings.crossref_mailto
        if not email:
            return None
        doi = normalize_doi(doi) or doi
        data = self._get_json(f"https://api.unpaywall.org/v2/{quote(doi, safe='')}", params={"email": email})
        if not data:
            return None
        best = data.get("best_oa_location") or {}
        return best.get("url_for_pdf") or best.get("url")

    # ── High-level resolution ────────────────────────────────────────────────
    def resolve_doi(self, doi: str) -> dict[str, Any] | None:
        norm = normalize_doi(doi)
        if not norm:
            return None
        merged: dict[str, Any] | None = None
        for name, fn in (
            ("openalex", lambda: self.openalex_by_identifier(f"doi:{norm}")),
            ("crossref", lambda: self.crossref_by_doi(norm)),
            ("s2", lambda: self.s2_by_doi(norm)),
        ):
            try:
                result = fn()
            except Exception as exc:  # pragma: no cover - client robustness
                logger.warning("%s lookup failed for %s: %s", name, norm, exc)
                result = None
            if result:
                if merged is None:
                    merged = result
                else:
                    _merge_metadata(merged, result)
        if merged is not None:
            merged["doi"] = merged.get("doi") or norm
            if merged.get("source") == "openalex" and merged.get("reference_count") is None:
                merged["reference_count"] = None
        return merged

    def resolve_arxiv(self, arxiv_id: str) -> dict[str, Any] | None:
        aid = normalize_arxiv_id(arxiv_id)
        if not aid:
            return None
        merged = self.arxiv_by_id(aid)
        s2 = None
        try:
            s2 = self.s2_by_arxiv(aid)
        except Exception as exc:  # pragma: no cover
            logger.warning("S2 lookup failed for arXiv %s: %s", aid, exc)
        if merged is None:
            merged = s2
        elif s2:
            _merge_metadata(merged, s2)
        if merged is not None:
            merged.setdefault("arxiv_id", aid)
            merged["arxiv_id"] = merged.get("arxiv_id") or aid
            merged.setdefault("external_ids", {})
            merged["external_ids"].setdefault("arxiv", aid)
        return merged

    def fetch_pdf_bytes(self, url: str, *, max_bytes: int) -> bytes | None:
        try:
            with httpx.Client(
                timeout=max(self.timeout, 30.0), follow_redirects=True, headers={"User-Agent": USER_AGENT}
            ) as client:
                with client.stream("GET", url) as resp:
                    if resp.status_code != 200:
                        return None
                    ctype = resp.headers.get("content-type", "")
                    chunks: list[bytes] = []
                    total = 0
                    for chunk in resp.iter_bytes():
                        total += len(chunk)
                        if total > max_bytes:
                            logger.warning("PDF download exceeded %s bytes: %s", max_bytes, url)
                            return None
                        chunks.append(chunk)
                    data = b"".join(chunks)
                    if b"%PDF" not in data[:1024] and "pdf" not in ctype.lower():
                        return None
                    return data
        except httpx.HTTPError as exc:
            logger.warning("PDF download failed %s: %s", url, exc)
            return None
