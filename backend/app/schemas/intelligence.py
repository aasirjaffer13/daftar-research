"""Schemas for paper analysis, comparison, gaps, citations and assistant."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

ANALYSIS_FIELDS: list[str] = [
    "problem_statement",
    "hypothesis",
    "contribution",
    "methodology",
    "datasets",
    "metrics",
    "findings",
    "limitations",
    "future_work",
]


class ExtractedItem(BaseModel):
    value: str
    evidence_quote: str
    section_title: str | None = None
    page: int | None = None
    char_start: int | None = None
    char_end: int | None = None
    confidence: float = 0.5
    method: str = "rule"


class PaperAnalysis(BaseModel):
    paper_id: int
    title: str
    fields: dict[str, list[ExtractedItem]]
    missing_fields: list[str] = Field(default_factory=list)
    methods: list[dict] = Field(default_factory=list)
    datasets: list[dict] = Field(default_factory=list)
    metrics: list[str] = Field(default_factory=list)
    extraction_mode: str = "rule"
    llm_used: bool = False


class CompareRequest(BaseModel):
    paper_ids: list[int] = Field(min_length=2, max_length=6)
    include_llm: bool = False


class CitationOut(BaseModel):
    paper_id: int
    title: str
    direction: str  # references | cited_by
    provider: str
    external_id: str | None = None
    year: int | None = None
    authors: str | None = None
    venue: str | None = None
    doi: str | None = None
    url: str | None = None
    in_library: bool = False
    library_paper_id: int | None = None


class AskRequest(BaseModel):
    question: str = Field(min_length=3, max_length=2000)
    conversation_id: int | None = None
    paper_ids: list[int] | None = None
    top_k: int = Field(default=8, ge=2, le=20)
    mode: Literal["auto", "extractive"] = "auto"
