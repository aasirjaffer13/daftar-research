"""Citation intelligence: reference lookup, cited-by, local citation network and related papers."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy.orm import Session

from app.core.logging import get_logger
from app.db.models import Citation, ExternalCitation, GraphEdge, Paper
from app.graph.builder import build_library_lookup, norm_title
from app.services.metadata_clients import MetadataClient
from app.services.papers import get_paper_or_404

logger = get_logger(__name__)

CACHE_TTL = timedelta(hours=24)


def _openalex_id(paper: Paper) -> str | None:
    ext = paper.external_ids or {}
    if ext.get("openalex_id"):
        return str(ext["openalex_id"])
    if ext.get("openalex"):
        return str(ext["openalex"]).rsplit("/", 1)[-1] or None
    return None


def _s2_id(paper: Paper) -> str | None:
    if paper.doi:
        return f"DOI:{paper.doi}"
    if paper.arxiv_id:
        return f"ARXIV:{paper.arxiv_id}"
    ext = paper.external_ids or {}
    if ext.get("semantic_scholar"):
        val = str(ext["semantic_scholar"])
        return val.rsplit("/", 1)[-1]
    return None


def _is_fresh(fetched: datetime | None) -> bool:
    if fetched is None:
        return False
    if fetched.tzinfo is None:
        fetched = fetched.replace(tzinfo=timezone.utc)
    return datetime.now(timezone.utc) - fetched < CACHE_TTL


def _match_library(item: dict[str, Any], library: dict[str, Any]) -> tuple[bool, int | None]:
    doi = (item.get("doi") or "").lower()
    if doi and doi in library["doi"]:
        return True, library["doi"][doi]
    nt = norm_title(item.get("title") or "")
    if len(nt) >= 15:
        if nt in library["title"]:
            return True, library["title"][nt]
        for long_title, pid in library.get("titles_long", []):
            if len(nt) > 25 and (nt in long_title or long_title in nt):
                return True, pid
    return False, None


def _refresh_external(db: Session, paper: Paper, direction: str) -> list[str]:
    """Fetch references or cited-by from OpenAlex / Semantic Scholar and cache them."""
    client = MetadataClient()
    warnings: list[str] = []
    items: list[dict[str, Any]] = []
    provider = "openalex" if direction == "cited_by" else "semantic_scholar"
    fetched = False

    if direction == "cited_by":
        oa = _openalex_id(paper)
        if oa:
            try:
                rows = client.openalex_cited_by(oa, limit=25)
                for r in rows:
                    items.append(
                        {
                            "external_id": (r.get("external_ids") or {}).get("openalex_id") or r.get("doi"),
                            "title": r.get("title"),
                            "year": r.get("year"),
                            "authors": ", ".join((r.get("authors") or [])[:6]),
                            "venue": r.get("venue"),
                            "doi": (r.get("doi") or "").lower() or None,
                            "url": r.get("url") or (f"https://doi.org/{r['doi']}" if r.get("doi") else None),
                        }
                    )
                    fetched = True
            except Exception as exc:  # pragma: no cover - network robustness
                warnings.append(f"OpenAlex cited-by lookup failed: {exc}")
        if not items:
            s2 = _s2_id(paper)
            if s2:
                try:
                    rows = client.s2_citations(s2, limit=25)
                    provider = "semantic_scholar"
                    for r in rows:
                        items.append(
                            {
                                "external_id": (r.get("external_ids") or {}).get("DOI") or (r.get("external_ids") or {}).get("ArXiv"),
                                "title": r.get("title"),
                                "year": r.get("year"),
                                "authors": ", ".join((r.get("authors") or [])[:6]),
                                "venue": r.get("venue"),
                                "doi": (r.get("doi") or "").lower() or None,
                                "url": r.get("url"),
                            }
                        )
                        fetched = True
                except Exception as exc:  # pragma: no cover
                    warnings.append(f"Semantic Scholar cited-by lookup failed: {exc}")
            else:
                warnings.append("No DOI/arXiv/OpenAlex identifier available for external cited-by lookup.")
    else:
        s2 = _s2_id(paper)
        if s2:
            try:
                rows = client.s2_references(s2, limit=40)
                provider = "semantic_scholar"
                for r in rows:
                    items.append(
                        {
                            "external_id": (r.get("external_ids") or {}).get("DOI") or (r.get("external_ids") or {}).get("ArXiv"),
                            "title": r.get("title"),
                            "year": r.get("year"),
                            "authors": ", ".join((r.get("authors") or [])[:6]),
                            "venue": r.get("venue"),
                            "doi": (r.get("doi") or "").lower() or None,
                            "url": r.get("url"),
                        }
                    )
                    fetched = True
            except Exception as exc:  # pragma: no cover
                warnings.append(f"Semantic Scholar reference lookup failed: {exc}")
        if not fetched:
            warnings.append("External reference lookup unavailable (rate limit or offline); showing references parsed from the paper if any.")

    if fetched:
        db.query(ExternalCitation).filter(
            ExternalCitation.paper_id == paper.id, ExternalCitation.direction == direction
        ).delete(synchronize_session=False)
        library = build_library_lookup(db.query(Paper).all())
        for it in items:
            if not it.get("title"):
                continue
            in_lib, lib_id = _match_library(it, library)
            db.add(
                ExternalCitation(
                    paper_id=paper.id,
                    direction=direction,
                    provider=provider,
                    external_id=(str(it.get("external_id"))[:240] if it.get("external_id") else None),
                    title=it["title"][:500],
                    year=it.get("year"),
                    authors=(it.get("authors") or None),
                    venue=(it.get("venue") or None),
                    doi=it.get("doi"),
                    url=it.get("url"),
                    in_library=in_lib,
                )
            )
        db.commit()
    return warnings


def get_citations(db: Session, paper_id: int, *, refresh: bool = False, ensure_external: bool = True) -> dict[str, Any]:
    paper = get_paper_or_404(db, paper_id)
    warnings: list[str] = []
    providers_used: list[str] = []
    library = build_library_lookup(db.query(Paper).all())

    # Local in-library citing papers (from resolved citations)
    local_citing_rows = (
        db.query(Citation.paper_id, Paper.title, Paper.year, Paper.doi)
        .join(Paper, Paper.id == Citation.paper_id)
        .filter(Citation.resolved_paper_id == paper_id, Citation.paper_id != paper_id)
        .all()
    )
    local_citing = [
        {"paper_id": int(pid), "title": t, "year": y, "doi": d, "in_library": True, "library_paper_id": int(pid), "provider": "library", "url": f"/papers/{pid}"}
        for pid, t, y, d in local_citing_rows
    ]

    # Cached external links
    cached_refs = db.query(ExternalCitation).filter(ExternalCitation.paper_id == paper_id, ExternalCitation.direction == "references", ExternalCitation.provider != "library").all()
    cached_cited_by = db.query(ExternalCitation).filter(ExternalCitation.paper_id == paper_id, ExternalCitation.direction == "cited_by", ExternalCitation.provider != "library").all()

    if ensure_external:
        try:
            if refresh or not cached_cited_by or not all(_is_fresh(c.fetched_at) for c in cached_cited_by):
                warnings.extend(_refresh_external(db, paper, "cited_by"))
                cached_cited_by = db.query(ExternalCitation).filter(ExternalCitation.paper_id == paper_id, ExternalCitation.direction == "cited_by").all()
            if not cached_refs or (refresh and paper.doi):
                warnings.extend(_refresh_external(db, paper, "references"))
                cached_refs = db.query(ExternalCitation).filter(ExternalCitation.paper_id == paper_id, ExternalCitation.direction == "references").all()
        except Exception as exc:  # pragma: no cover
            logger.warning("Citation refresh failed for %s: %s", paper_id, exc)
            warnings.append(f"External citation refresh failed: {exc}")

    def serialize_ext(rows: list[ExternalCitation], direction: str) -> list[dict[str, Any]]:
        out = []
        for c in rows:
            in_lib, lib_id = _match_library({"doi": c.doi, "title": c.title}, library)
            out.append(
                {
                    "paper_id": paper.id,
                    "title": c.title,
                    "direction": direction,
                    "provider": c.provider,
                    "external_id": c.external_id,
                    "year": c.year,
                    "authors": c.authors,
                    "venue": c.venue,
                    "doi": c.doi,
                    "url": c.url or (f"https://doi.org/{c.doi}" if c.doi else None),
                    "in_library": in_lib,
                    "library_paper_id": lib_id,
                }
            )
        return out

    cited_by = serialize_ext([c for c in cached_cited_by if c.provider != "library"], "cited_by")
    seen_lib = {c.get("library_paper_id") or c.get("paper_id") for c in cited_by}
    # merge local citing papers that the external providers missed
    for lc in local_citing:
        if lc["paper_id"] in seen_lib:
            continue
        if any((cb.get("doi") and cb["doi"] == lc.get("doi")) or (cb.get("library_paper_id") == lc["paper_id"]) for cb in cited_by):
            continue
        cited_by.insert(0, {**lc, "direction": "cited_by", "external_id": None, "authors": None, "venue": None})

    references_ext = serialize_ext([c for c in cached_refs if c.provider != "library"], "references")
    if cached_cited_by:
        providers_used.extend(sorted({c.provider for c in cached_cited_by}))
    if cached_refs:
        providers_used.extend(sorted({c.provider for c in cached_refs if c.provider != "library"}))
    providers_used = sorted(set(providers_used))

    references: list[dict[str, Any]] = list(references_ext)
    if not references:
        # fall back to parsed reference list
        parsed = db.query(Citation).filter(Citation.paper_id == paper_id).order_by(Citation.ordinal.asc()).all()
        for c in parsed:
            references.append(
                {
                    "paper_id": paper.id,
                    "title": c.title or c.raw_reference[:220],
                    "direction": "references",
                    "provider": "parsed_reference",
                    "external_id": c.doi or c.arxiv_id,
                    "year": c.year,
                    "authors": c.authors_text,
                    "venue": c.venue,
                    "doi": c.doi,
                    "url": (f"https://doi.org/{c.doi}" if c.doi else None),
                    "in_library": c.resolved_paper_id is not None,
                    "library_paper_id": c.resolved_paper_id,
                    "raw_reference": c.raw_reference,
                }
            )
        if parsed:
            providers_used = sorted(set(providers_used) | {"parsed_reference"})

    # Local citation graph around this paper: citing and cited library papers
    citing_ids = {c["library_paper_id"] for c in cited_by if c.get("library_paper_id")}
    cited_ids = {r["library_paper_id"] for r in references if r.get("library_paper_id")}
    neighbour_ids = (citing_ids | cited_ids) - {paper.id}
    papers_by_id = {p.id: p for p in db.query(Paper).filter(Paper.id.in_(neighbour_ids | {paper.id})).all()} if neighbour_ids else {paper.id: paper}
    nodes = [{"id": f"paper:{paper.id}", "label": paper.title, "in_library": True, "focus": True}]
    edges = []
    for nid in sorted(neighbour_ids):
        if nid in papers_by_id:
            nodes.append({"id": f"paper:{nid}", "label": papers_by_id[nid].title, "in_library": True, "focus": False})
        if nid in cited_ids:
            edges.append({"source": f"paper:{paper.id}", "target": f"paper:{nid}", "type": "CITES"})
        if nid in citing_ids:
            edges.append({"source": f"paper:{nid}", "target": f"paper:{paper.id}", "type": "CITES"})
    # add relation edges from graph (EXTENDS/IMPROVES/CONTRADICTS) touching this paper
    rel_rows = (
        db.query(GraphEdge)
        .filter(
            GraphEdge.relation.in_(["EXTENDS", "IMPROVES", "CONTRADICTS"]),
            (GraphEdge.source_id == f"paper:{paper.id}") | (GraphEdge.target_id == f"paper:{paper.id}"),
        )
        .all()
    )
    existing_edge_keys = {(e["source"], e["target"], e["type"]) for e in edges}
    for e in rel_rows:
        key = (e.source_id, e.target_id, e.relation)
        if key in existing_edge_keys:
            continue
        existing_edge_keys.add(key)
        for n in (e.source_id, e.target_id):
            if all(node["id"] != n for node in nodes):
                other_id = int(n.split(":")[1]) if n.startswith("paper:") else None
                other = db.get(Paper, other_id) if other_id else None
                if other is not None:
                    nodes.append({"id": n, "label": other.title, "in_library": True, "focus": False})
        edges.append({"source": e.source_id, "target": e.target_id, "type": e.relation})

    return {
        "paper": {
            "id": paper.id,
            "title": paper.title,
            "doi": paper.doi,
            "arxiv_id": paper.arxiv_id,
            "citation_count": paper.citation_count,
            "reference_count": paper.reference_count,
            "openalex_id": _openalex_id(paper),
        },
        "references": references,
        "cited_by": cited_by,
        "counts": {
            "references": len(references),
            "cited_by": len(cited_by),
            "library_citing": len(local_citing),
            "library_cited": len([r for r in references if r.get("in_library")]),
        },
        "providers_used": providers_used,
        "network": {"nodes": nodes, "edges": edges},
        "warnings": list(dict.fromkeys(warnings)),
    }


def related_papers(db: Session, paper_id: int, *, limit: int = 8) -> dict[str, Any]:
    paper = get_paper_or_404(db, paper_id)
    rows = db.query(GraphEdge).filter(GraphEdge.paper_id.in_([p.id for p in db.query(Paper.id).all()])).all()
    my_concepts: dict[str, set[str]] = {"method": set(), "dataset": set(), "topic": set()}
    my_authors = {pa.author.name for pa in paper.paper_authors}
    my_citations: set[str] = set()
    for e in rows:
        if e.paper_id == paper.id and e.relation in {"USES_METHOD", "USES_DATASET", "STUDIES", "HAS_TOPIC"}:
            kind = {"USES_METHOD": "method", "USES_DATASET": "dataset", "STUDIES": "topic", "HAS_TOPIC": "topic"}[e.relation]
            my_concepts[kind].add(e.target_id)
        if e.paper_id == paper.id and e.relation == "CITES":
            my_citations.add(e.target_id)

    other_papers = {p.id: p for p in db.query(Paper).filter(Paper.id != paper.id).all()}
    scores: dict[int, float] = {}
    reasons: dict[int, list[str]] = {}
    from app.db.models import PaperAuthor

    for e in rows:
        if e.paper_id == paper.id or e.paper_id not in other_papers:
            continue
        pid = e.paper_id
        kind = {"USES_METHOD": "method", "USES_DATASET": "dataset", "STUDIES": "topic", "HAS_TOPIC": "topic"}.get(e.relation)
        if kind and e.target_id in my_concepts[kind]:
            weight = 2.5 if kind == "method" else (2.5 if kind == "dataset" else 1.0)
            scores[pid] = scores.get(pid, 0.0) + weight
            label = e.target_label
            reasons.setdefault(pid, [])
            if len(reasons[pid]) < 4 and f"shares {kind}: {label}" not in reasons[pid]:
                reasons[pid].append(f"shares {kind}: {label}")
    other_authors = (
        db.query(PaperAuthor.paper_id, PaperAuthor.author_id)
        .filter(PaperAuthor.paper_id.in_(other_papers.keys()))
        .all()
    )
    my_author_ids = {pa.author_id for pa in paper.paper_authors}
    for pid, aid in other_authors:
        if aid in my_author_ids:
            scores[pid] = scores.get(pid, 0.0) + 1.5
            reasons.setdefault(pid, []).append("shared author")
    # shared citation target
    for e in rows:
        if e.paper_id in other_papers and e.relation == "CITES" and e.target_id in my_citations:
            scores[e.paper_id] = scores.get(e.paper_id, 0.0) + 0.5
            reasons.setdefault(e.paper_id, []).append("cites a paper you also cite")
    del my_authors
    ranked = sorted(scores.items(), key=lambda t: (-t[1], t[0]))[:limit]
    items = []
    for pid, score in ranked:
        p = other_papers[pid]
        items.append(
            {
                "paper_id": pid,
                "title": p.title,
                "year": p.year,
                "venue": p.venue,
                "score": round(score, 2),
                "reasons": reasons.get(pid, [])[:4],
            }
        )
    return {"paper_id": paper.id, "related": items}
