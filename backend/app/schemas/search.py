"""Schemas for semantic / hybrid search."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class SearchFilters(BaseModel):
    year_from: int | None = Field(default=None, ge=1500, le=2100)
    year_to: int | None = Field(default=None, ge=1500, le=2100)
    topic: str | None = None
    venue: str | None = None
    author: str | None = None
    section_kind: str | None = None
    collection_id: int | None = None
    paper_ids: list[int] | None = None


class SearchRequest(BaseModel):
    query: str = Field(min_length=1, max_length=1000)
    mode: Literal["hybrid", "bm25", "dense"] = "hybrid"
    top_k: int = Field(default=10, ge=1, le=50)
    filters: SearchFilters = Field(default_factory=SearchFilters)
    rerank: bool = False


class SearchHit(BaseModel):
    chunk_id: int
    paper_id: int
    paper_title: str
    authors: list[str] = Field(default_factory=list)
    year: int | None = None
    venue: str | None = None
    section_title: str | None = None
    section_kind: str | None = None
    page: int | None = None
    text: str
    score: float
    scores: dict[str, float] = Field(default_factory=dict)
    matched_terms: list[str] = Field(default_factory=list)
    explanation: str = ""


class SearchResponse(BaseModel):
    query: str
    mode: str
    embedding_model: str | None = None
    rerank_applied: bool = False
    rerank_model: str | None = None
    candidates: int = 0
    took_ms: float = 0.0
    results: list[SearchHit] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)
