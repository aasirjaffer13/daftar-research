"""Library queries and paper serialisation."""

from __future__ import annotations

from typing import Any

from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from app.core.errors import NotFoundError
from app.db.models import (
    Author,
    Citation,
    Collection,
    CollectionPaper,
    Extraction,
    Paper,
    PaperAuthor,
    PaperTopic,
    Section,
    Topic,
)
from app.schemas.paper import PaperUpdate

SORT_OPTIONS = {
    "newest": Paper.created_at.desc(),
    "oldest": Paper.created_at.asc(),
    "year_desc": Paper.year.desc().nullslast(),
    "year_asc": Paper.year.asc().nullslast(),
    "title": Paper.title.asc(),
    "citations": Paper.citation_count.desc().nullslast(),
}


def topics_for_papers(db: Session, paper_ids: list[int]) -> dict[int, list[dict[str, Any]]]:
    if not paper_ids:
        return {}
    rows = (
        db.query(PaperTopic.paper_id, Topic.name, Topic.display_name, PaperTopic.score, PaperTopic.source)
        .join(Topic, Topic.id == PaperTopic.topic_id)
        .filter(PaperTopic.paper_id.in_(paper_ids))
        .order_by(PaperTopic.score.desc())
        .all()
    )
    out: dict[int, list[dict[str, Any]]] = {}
    for pid, name, display, score, source in rows:
        out.setdefault(int(pid), []).append({"name": name, "display_name": display, "score": float(score or 0.0), "source": source})
    return out


def authors_for_papers(db: Session, paper_ids: list[int]) -> dict[int, list[str]]:
    if not paper_ids:
        return {}
    rows = (
        db.query(PaperAuthor.paper_id, Author.name)
        .join(Author, Author.id == PaperAuthor.author_id)
        .filter(PaperAuthor.paper_id.in_(paper_ids))
        .order_by(PaperAuthor.paper_id, PaperAuthor.position)
        .all()
    )
    out: dict[int, list[str]] = {}
    for pid, name in rows:
        out.setdefault(int(pid), []).append(name)
    return out


def serialize_paper(paper: Paper, authors: list[str] | None = None, topics: list[dict] | None = None) -> dict[str, Any]:
    author_names = authors if authors is not None else [pa.author.name for pa in paper.paper_authors]
    topic_list = topics if topics is not None else []
    return {
        "id": paper.id,
        "title": paper.title,
        "abstract": paper.abstract,
        "year": paper.year,
        "venue": paper.venue,
        "doi": paper.doi,
        "arxiv_id": paper.arxiv_id,
        "url": paper.url,
        "source": paper.source,
        "has_fulltext": bool(paper.has_fulltext),
        "parse_status": paper.parse_status,
        "parse_error": paper.parse_error,
        "citation_count": paper.citation_count,
        "authors": author_names,
        "topics": [t["display_name"] for t in topic_list],
        "created_at": paper.created_at,
    }


def list_papers(
    db: Session,
    *,
    query: str | None = None,
    year_from: int | None = None,
    year_to: int | None = None,
    topic: str | None = None,
    venue: str | None = None,
    author: str | None = None,
    source: str | None = None,
    has_fulltext: bool | None = None,
    collection_id: int | None = None,
    sort: str = "newest",
    page: int = 1,
    page_size: int = 20,
) -> dict[str, Any]:
    q = db.query(Paper)
    if query:
        like = f"%{query.strip()}%"
        author_sub = (
            db.query(PaperAuthor.paper_id)
            .join(Author, Author.id == PaperAuthor.author_id)
            .filter(Author.name.ilike(like))
        )
        q = q.filter(or_(Paper.title.ilike(like), Paper.abstract.ilike(like), Paper.venue.ilike(like), Paper.id.in_(author_sub)))
    if year_from is not None:
        q = q.filter(Paper.year.isnot(None), Paper.year >= year_from)
    if year_to is not None:
        q = q.filter(Paper.year.isnot(None), Paper.year <= year_to)
    if venue:
        q = q.filter(Paper.venue.ilike(f"%{venue.strip()}%"))
    if author:
        author_sub = (
            db.query(PaperAuthor.paper_id)
            .join(Author, Author.id == PaperAuthor.author_id)
            .filter(Author.name.ilike(f"%{author.strip()}%"))
        )
        q = q.filter(Paper.id.in_(author_sub))
    if source:
        q = q.filter(Paper.source == source)
    if has_fulltext is not None:
        q = q.filter(Paper.has_fulltext.is_(bool(has_fulltext)))
    if topic:
        topic_sub = (
            db.query(PaperTopic.paper_id)
            .join(Topic, Topic.id == PaperTopic.topic_id)
            .filter(Topic.name.ilike(f"%{topic.strip().lower()}%"))
        )
        q = q.filter(Paper.id.in_(topic_sub))
    if collection_id is not None:
        q = q.filter(Paper.id.in_(db.query(CollectionPaper.paper_id).filter(CollectionPaper.collection_id == collection_id)))

    total = q.count()
    order = SORT_OPTIONS.get(sort, SORT_OPTIONS["newest"])
    page = max(1, page)
    page_size = min(max(page_size, 1), 100)
    papers = q.order_by(order, Paper.id.desc()).offset((page - 1) * page_size).limit(page_size).all()
    ids = [p.id for p in papers]
    authors = authors_for_papers(db, ids)
    topics = topics_for_papers(db, ids)
    items = [serialize_paper(p, authors.get(p.id, []), topics.get(p.id, [])) for p in papers]

    # Facets over the whole library (cheap aggregate queries; libraries here are thousands, not millions)
    years = [
        {"year": int(y), "count": int(c)}
        for y, c in db.query(Paper.year, func.count(Paper.id)).filter(Paper.year.isnot(None)).group_by(Paper.year).order_by(Paper.year.desc()).limit(40)
    ]
    venues = [
        {"venue": v, "count": int(c)}
        for v, c in db.query(Paper.venue, func.count(Paper.id)).filter(Paper.venue.isnot(None), Paper.venue != "").group_by(Paper.venue).order_by(func.count(Paper.id).desc()).limit(12)
    ]
    topic_rows = (
        db.query(Topic.name, Topic.display_name, func.count(PaperTopic.paper_id).label("n"))
        .join(PaperTopic, PaperTopic.topic_id == Topic.id)
        .group_by(Topic.id)
        .order_by(func.count(PaperTopic.paper_id).desc(), Topic.display_name.asc())
        .limit(20)
        .all()
    )
    sources = [{"source": s, "count": int(c)} for s, c in db.query(Paper.source, func.count(Paper.id)).group_by(Paper.source)]
    return {
        "items": items,
        "total": int(total),
        "page": page,
        "page_size": page_size,
        "facets": {
            "years": years,
            "venues": venues,
            "topics": [{"name": n, "display_name": d, "count": int(c)} for n, d, c in topic_rows],
            "sources": sources,
            "fulltext": int(db.query(Paper).filter(Paper.has_fulltext.is_(True)).count()),
        },
    }


def get_paper_or_404(db: Session, paper_id: int) -> Paper:
    paper = db.get(Paper, paper_id)
    if paper is None:
        raise NotFoundError(f"Paper {paper_id} not found.")
    return paper


def get_paper_detail(db: Session, paper_id: int) -> dict[str, Any]:
    paper = get_paper_or_404(db, paper_id)
    authors = [pa.author.name for pa in paper.paper_authors]
    topics = topics_for_papers(db, [paper.id]).get(paper.id, [])
    data = serialize_paper(paper, authors, topics)
    sections = [
        {
            "id": s.id,
            "title": s.title,
            "kind": s.kind,
            "ordinal": s.ordinal,
            "page_start": s.page_start,
            "page_end": s.page_end,
            "char_start": s.char_start,
            "char_end": s.char_end,
            "word_count": len(s.text.split()),
            "text": s.text,
        }
        for s in sorted(paper.sections, key=lambda x: x.ordinal)
    ]
    extractions = [
        {
            "id": e.id,
            "field": e.field,
            "value": e.value,
            "evidence_quote": e.evidence_quote,
            "section_title": e.section_title,
            "page": e.page,
            "char_start": e.char_start,
            "char_end": e.char_end,
            "confidence": e.confidence,
            "method": e.method,
            "ordinal": e.ordinal,
        }
        for e in sorted(paper.extractions, key=lambda x: (x.field, x.ordinal))
    ]
    citations = [
        {
            "id": c.id,
            "ordinal": c.ordinal,
            "raw_reference": c.raw_reference,
            "title": c.title,
            "authors_text": c.authors_text,
            "year": c.year,
            "venue": c.venue,
            "doi": c.doi,
            "arxiv_id": c.arxiv_id,
            "resolved_paper_id": c.resolved_paper_id,
        }
        for c in sorted(paper.citations, key=lambda x: x.ordinal)
    ]
    collections = [{"id": cp.collection.id, "name": cp.collection.name} for cp in paper.collections]
    data.update(
        {
            "reference_count": paper.reference_count,
            "is_open_access": paper.is_open_access,
            "metadata_source": paper.metadata_source,
            "sections": sections,
            "extractions": extractions,
            "citations": citations,
            "collections": collections,
            "pdf_available": bool(paper.pdf_path),
            "word_count": sum(s["word_count"] for s in sections),
        }
    )
    return data


def update_paper(db: Session, paper_id: int, payload: PaperUpdate) -> dict[str, Any]:
    paper = get_paper_or_404(db, paper_id)
    updates = payload.model_dump(exclude_unset=True, exclude_none=True)
    for key, value in updates.items():
        if key == "doi":
            value = value.strip().lower() if value else value
        setattr(paper, key, value)
    db.commit()
    return get_paper_detail(db, paper_id)


# ── Collections ──────────────────────────────────────────────────────────────


def serialize_collection(db: Session, collection: Collection) -> dict[str, Any]:
    count = db.query(CollectionPaper).filter(CollectionPaper.collection_id == collection.id).count()
    return {
        "id": collection.id,
        "name": collection.name,
        "description": collection.description,
        "paper_count": int(count),
        "created_at": collection.created_at,
    }


def list_collections(db: Session) -> list[dict[str, Any]]:
    return [serialize_collection(db, c) for c in db.query(Collection).order_by(Collection.name.asc()).all()]


def get_collection_detail(db: Session, collection_id: int) -> dict[str, Any]:
    collection = db.get(Collection, collection_id)
    if collection is None:
        raise NotFoundError(f"Collection {collection_id} not found.")
    data = serialize_collection(db, collection)
    paper_ids = [cp.paper_id for cp in collection.papers]
    papers = db.query(Paper).filter(Paper.id.in_(paper_ids)).all() if paper_ids else []
    authors = authors_for_papers(db, paper_ids)
    topics = topics_for_papers(db, paper_ids)
    data["papers"] = [serialize_paper(p, authors.get(p.id, []), topics.get(p.id, [])) for p in papers]
    return data


def unused_extraction_stats(db: Session, paper_id: int) -> dict[str, int]:
    rows = db.query(Extraction.field, func.count(Extraction.id)).filter(Extraction.paper_id == paper_id).group_by(Extraction.field).all()
    return {f: int(c) for f, c in rows}
