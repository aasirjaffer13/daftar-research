"""Graph view service: filtered subgraph payloads, ego networks and evidence lookup."""

from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from app.core.errors import NotFoundError
from app.db.models import GraphEdge
from app.graph.analytics import (
    central_nodes,
    ego_graph,
    filter_graph,
    graph_stats,
    graph_to_payload,
    load_full_graph,
    research_clusters,
)

RELATION_LABELS: dict[str, str] = {
    "AUTHORED_BY": "authored by",
    "STUDIES": "studies",
    "HAS_TOPIC": "has topic",
    "USES_METHOD": "uses method",
    "USES_DATASET": "uses dataset",
    "HAS_LIMITATION": "reports limitation",
    "CITES": "cites",
    "EXTENDS": "extends",
    "IMPROVES": "improves on",
    "CONTRADICTS": "contradicts (flagged)",
}


def get_graph(
    db: Session,
    *,
    concept_types: list[str] | None = None,
    relations: list[str] | None = None,
    paper_ids: list[int] | None = None,
    search: str | None = None,
    ego_node: str | None = None,
    depth: int = 1,
    include_clusters: bool = True,
) -> dict[str, Any]:
    full = load_full_graph(db)
    notes: list[str] = []
    g = filter_graph(
        full,
        concept_types=concept_types,
        relations=relations,
        paper_ids=set(paper_ids) if paper_ids else None,
        search=search,
    )
    if ego_node:
        if ego_node not in full:
            raise NotFoundError(f"Graph node '{ego_node}' was not found.")
        ego = ego_graph(full, ego_node, depth=depth)
        # intersect ego network with the filtered graph where possible
        keep = set(ego.nodes) & set(g.nodes) if len(g.nodes) else set(ego.nodes)
        if ego_node not in keep:
            keep.add(ego_node)
        # include everything within the ego depth even if a filter hides it
        g = filter_graph(full, relations=relations, paper_ids=set(paper_ids) if paper_ids else None)
        keep = set(ego.nodes) & set(g.nodes) if len(g.nodes) else set(ego.nodes)
        keep.add(ego_node)
        g = g.subgraph(keep).copy()
        notes.append(f"Showing the {depth}-hop neighbourhood of {ego_node}.")

    if full.number_of_nodes() == 0:
        notes.append("The knowledge graph is empty. Import and parse papers to build evidence-backed edges.")

    nodes, edges = graph_to_payload(g)
    stats = graph_stats(g)
    stats["full_nodes"] = full.number_of_nodes()
    stats["full_edges"] = full.number_of_edges()
    clusters = research_clusters(g) if include_clusters and not ego_node else []
    central = central_nodes(g, top_n=8)
    return {
        "nodes": nodes,
        "edges": edges,
        "stats": stats,
        "clusters": clusters,
        "central": central,
        "relation_labels": RELATION_LABELS,
        "notes": notes,
    }


def get_neighbors(db: Session, node_id: str, *, depth: int = 1) -> dict[str, Any]:
    full = load_full_graph(db)
    if node_id not in full:
        raise NotFoundError(f"Graph node '{node_id}' was not found.")
    ego = ego_graph(full, node_id, depth=depth)
    nodes, edges = graph_to_payload(ego, max_nodes=250, max_edges=600)
    return {
        "node_id": node_id,
        "nodes": nodes,
        "edges": edges,
        "stats": graph_stats(ego),
        "relation_labels": RELATION_LABELS,
    }


def get_edge_evidence(db: Session, edge_id: int) -> dict[str, Any]:
    row = db.get(GraphEdge, edge_id)
    if row is None:
        raise NotFoundError(f"Graph edge {edge_id} was not found.")
    return {
        "id": row.id,
        "paper_id": row.paper_id,
        "source_id": row.source_id,
        "source_label": row.source_label,
        "target_id": row.target_id,
        "target_label": row.target_label,
        "relation": row.relation,
        "evidence_quote": row.evidence_quote,
        "section_title": row.section_title,
        "page": row.page,
        "confidence": row.confidence,
        "method": row.method,
    }


def get_concepts(db: Session, *, concept_type: str | None = None, limit: int = 50) -> list[dict[str, Any]]:
    full = load_full_graph(db)
    degree = dict(full.degree())
    out = []
    for n, d in full.nodes(data=True):
        if d.get("type") == "paper":
            continue
        if concept_type and d.get("type") != concept_type:
            continue
        out.append(
            {
                "id": n,
                "label": d.get("label"),
                "type": d.get("type"),
                "degree": degree.get(n, 0),
            }
        )
    out.sort(key=lambda c: (-c["degree"], str(c["label"]).lower()))
    return out[:limit]
