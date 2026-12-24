"""Knowledge graph schemas."""

from __future__ import annotations

from pydantic import BaseModel, Field


class GraphNode(BaseModel):
    id: str
    type: str
    label: str
    paper_id: int | None = None
    degree: int = 0
    meta: dict = Field(default_factory=dict)


class GraphEdgeOut(BaseModel):
    id: str
    source: str
    target: str
    relation: str
    paper_id: int | None = None
    evidence_quote: str | None = None
    section_title: str | None = None
    page: int | None = None
    confidence: float = 0.5
    method: str = "cue"


class GraphResponse(BaseModel):
    nodes: list[GraphNode]
    edges: list[GraphEdgeOut]
    stats: dict = Field(default_factory=dict)
    clusters: list[dict] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)
