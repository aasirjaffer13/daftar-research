"""Dashboard aggregation: library-wide counters and distributions."""

from __future__ import annotations

from collections import Counter
from typing import Any

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.db.models import (
    Author,
    Chunk,
    Collection,
    Conversation,
    Embedding,
    Extraction,
    GraphEdge,
    Paper,
    PaperTopic,
    Section,
    Topic,
)
from app.extraction.lexicon import LIMITATION_THEMES
from app.services.papers import serialize_paper, topics_for_papers, authors_for_papers


def _rows(db: Session, q) -> list[Any]:
    return list(q.all())


def get_dashboard(db: Session) -> dict[str, Any]:
    papers = db.query(Paper).all()
    total_papers = len(papers)
    with_fulltext = sum(1 for p in papers if p.has_fulltext)
    parsed = sum(1 for p in papers if p.parse_status == "parsed")
    total_chunks = db.query(func.count(Chunk.id)).scalar() or 0
    embedded_chunks = db.query(func.count(func.distinct(Embedding.chunk_id))).scalar() or 0
    total_extractions = db.query(func.count(Extraction.id)).scalar() or 0
    total_edges = db.query(func.count(GraphEdge.id)).scalar() or 0
    total_collections = db.query(func.count(Collection.id)).scalar() or 0
    total_conversations = db.query(func.count(Conversation.id)).scalar() or 0
    total_authors = db.query(func.count(Author.id)).scalar() or 0
    total_topics = db.query(func.count(Topic.id)).scalar() or 0

    year_counts = Counter(p.year for p in papers if p.year)
    years = [{"year": int(y), "count": int(c)} for y, c in sorted(year_counts.items())]
    years_desc = list(reversed(years))

    venue_counts = Counter((p.venue or "Unknown venue").strip() for p in papers)
    venues = [{"venue": v, "count": c} for v, c in venue_counts.most_common(8)]

    source_counts = Counter(p.source or "unknown" for p in papers)
    sources = [{"source": s, "count": c} for s, c in source_counts.most_common()]

    topic_rows = _rows(
        db,
        db.query(Topic.display_name, func.count(PaperTopic.paper_id))
        .join(PaperTopic, PaperTopic.topic_id == Topic.id)
        .group_by(Topic.id)
        .order_by(func.count(PaperTopic.paper_id).desc(), Topic.display_name.asc())
        .limit(12),
    )
    top_topics = [{"label": name, "count": int(c)} for name, c in topic_rows]

    rel_rows = _rows(
        db,
        db.query(GraphEdge.relation, func.count(GraphEdge.id)).group_by(GraphEdge.relation),
    )
    relations = [{"relation": r, "count": int(c)} for r, c in sorted(rel_rows, key=lambda t: -t[1])]

    concept_counts: dict[str, list[tuple[str, int]]] = {"method": [], "dataset": [], "limitation": []}
    for rel, bucket in (("USES_METHOD", "method"), ("USES_DATASET", "dataset"), ("HAS_LIMITATION", "limitation")):
        rows = _rows(
            db,
            db.query(GraphEdge.target_label, func.count(GraphEdge.id))
            .filter(GraphEdge.relation == rel)
            .group_by(GraphEdge.target_label)
            .order_by(func.count(GraphEdge.id).desc(), GraphEdge.target_label.asc())
            .limit(8),
        )
        concept_counts[bucket] = [(label, int(c)) for label, c in rows]
    top_methods = [{"label": l, "count": c} for l, c in concept_counts["method"]]
    top_datasets = [{"label": l, "count": c} for l, c in concept_counts["dataset"]]
    top_limitations = [{"label": l, "count": c} for l, c in concept_counts["limitation"]]

    field_rows = _rows(
        db, db.query(Extraction.field, func.count(Extraction.id)).group_by(Extraction.field)
    )
    field_counts = {str(f): int(c) for f, c in field_rows}
    from app.extraction.paper_analysis import FIELDS

    field_coverage = [
        {"field": f, "count": field_counts.get(f, 0), "papers": _papers_with_field(db, f)}
        for f in FIELDS
    ]

    recent = (
        db.query(Paper).order_by(Paper.created_at.desc(), Paper.id.desc()).limit(6).all()
    )
    ids = [p.id for p in recent]
    authors_map = authors_for_papers(db, ids)
    topics_map = topics_for_papers(db, ids)
    recent_papers = [serialize_paper(p, authors_map.get(p.id, []), topics_map.get(p.id, [])) for p in recent]

    embedding_models = [
        {"model": m, "count": int(c)}
        for m, c in db.query(Embedding.model, func.count(Embedding.id)).group_by(Embedding.model).all()
    ]

    return {
        "totals": {
            "papers": total_papers,
            "with_fulltext": with_fulltext,
            "parsed": parsed,
            "chunks": int(total_chunks),
            "embedded_chunks": int(embedded_chunks),
            "extractions": int(total_extractions),
            "graph_edges": int(total_edges),
            "collections": int(total_collections),
            "conversations": int(total_conversations),
            "authors": int(total_authors),
            "topics": int(total_topics),
        },
        "distributions": {
            "papers_by_year": years,
            "papers_by_year_recent": years_desc[:12],
            "papers_by_venue": venues,
            "papers_by_source": sources,
            "top_topics": top_topics,
            "relations": relations,
            "top_methods": top_methods,
            "top_datasets": top_datasets,
            "top_limitations": top_limitations,
            "field_coverage": field_coverage,
            "embedding_models": embedding_models,
        },
        "recent_papers": recent_papers,
        "readiness": {
            "can_search": total_chunks > 0,
            "can_analyze": parsed > 0,
            "can_compare": parsed >= 2,
            "can_explore_graph": total_edges > 0,
            "can_discover_gaps": total_extractions > 0,
            "can_assist": total_chunks > 0,
        },
    }


def _papers_with_field(db: Session, field: str) -> int:
    return int(
        db.query(func.count(func.distinct(Extraction.paper_id)))
        .filter(Extraction.field == field)
        .scalar()
        or 0
    )
