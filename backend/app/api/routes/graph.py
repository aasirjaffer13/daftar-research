"""Knowledge graph routes."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.services import graph as graph_service

router = APIRouter(tags=["graph"])


@router.get("/graph")
def get_graph(
    concept_type: list[str] | None = Query(default=None, description="Repeatable: author, topic, method, dataset, limitation"),
    relation: list[str] | None = Query(default=None, description="Repeatable relation filter"),
    paper_id: list[int] | None = Query(default=None, description="Repeatable paper id filter"),
    q: str | None = Query(default=None, max_length=200),
    ego: str | None = Query(default=None, description="Node id to centre the view on"),
    depth: int = Query(default=1, ge=1, le=3),
    clusters: bool = Query(default=True),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return graph_service.get_graph(
        db,
        concept_types=concept_type,
        relations=relation,
        paper_ids=paper_id,
        search=q,
        ego_node=ego,
        depth=depth,
        include_clusters=clusters,
    )


@router.get("/graph/concepts")
def graph_concepts(
    concept_type: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=300),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return {"concepts": graph_service.get_concepts(db, concept_type=concept_type, limit=limit)}


@router.get("/graph/neighbors/{node_id:path}")
def graph_neighbors(node_id: str, depth: int = Query(default=1, ge=1, le=3), db: Session = Depends(get_db)) -> dict[str, Any]:
    return graph_service.get_neighbors(db, node_id, depth=depth)


@router.get("/graph/edges/{edge_id}")
def graph_edge(edge_id: int, db: Session = Depends(get_db)) -> dict[str, Any]:
    return graph_service.get_edge_evidence(db, edge_id)
