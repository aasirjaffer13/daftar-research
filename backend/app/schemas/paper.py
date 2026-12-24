"""Pydantic response/request schemas for papers and library."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class AuthorOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    name: str


class TopicOut(BaseModel):
    name: str
    display_name: str
    score: float = 0.0


class PaperSummary(BaseModel):
    id: int
    title: str
    abstract: str | None = None
    year: int | None = None
    venue: str | None = None
    doi: str | None = None
    arxiv_id: str | None = None
    url: str | None = None
    source: str
    has_fulltext: bool = False
    parse_status: str = "pending"
    parse_error: str | None = None
    citation_count: int | None = None
    authors: list[str] = Field(default_factory=list)
    topics: list[str] = Field(default_factory=list)
    created_at: datetime | None = None


class PaperDetail(PaperSummary):
    reference_count: int | None = None
    is_open_access: bool | None = None
    metadata_source: str | None = None
    sections: list[dict] = Field(default_factory=list)
    extractions: list[dict] = Field(default_factory=list)
    citations: list[dict] = Field(default_factory=list)
    collections: list[dict] = Field(default_factory=list)
    pdf_available: bool = False
    word_count: int = 0


class PaperUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=1000)
    abstract: str | None = None
    year: int | None = Field(default=None, ge=1500, le=2100)
    venue: str | None = Field(default=None, max_length=255)
    doi: str | None = None


class PaperListResponse(BaseModel):
    items: list[PaperSummary]
    total: int
    page: int
    page_size: int
    facets: dict = Field(default_factory=dict)


class DoiImportRequest(BaseModel):
    doi: str = Field(min_length=3, max_length=255)
    download_pdf: bool | None = None
    collection_id: int | None = None


class ArxivImportRequest(BaseModel):
    arxiv_id: str = Field(min_length=4, max_length=64)
    download_pdf: bool = True
    collection_id: int | None = None


class UrlImportRequest(BaseModel):
    url: str = Field(min_length=8, max_length=2000)
    collection_id: int | None = None


class BatchImportRequest(BaseModel):
    dois: list[str] = Field(default_factory=list, max_length=20)
    arxiv_ids: list[str] = Field(default_factory=list, max_length=20)
    collection_id: int | None = None


class ImportResult(BaseModel):
    status: Literal["imported", "duplicate", "failed"]
    paper_id: int | None = None
    title: str | None = None
    message: str | None = None
    warnings: list[str] = Field(default_factory=list)


class TextImportRequest(BaseModel):
    title: str = Field(min_length=2, max_length=1000)
    text: str = Field(min_length=80)
    abstract: str | None = None
    authors: list[str] = Field(default_factory=list)
    year: int | None = Field(default=None, ge=1500, le=2100)
    venue: str | None = None
    doi: str | None = None
    collection_id: int | None = None


class CollectionCreate(BaseModel):
    name: str = Field(min_length=1, max_length=160)
    description: str | None = Field(default=None, max_length=1000)
    paper_ids: list[int] = Field(default_factory=list)


class CollectionOut(BaseModel):
    id: int
    name: str
    description: str | None = None
    paper_count: int = 0
    created_at: datetime | None = None


class CollectionDetail(CollectionOut):
    papers: list[PaperSummary] = Field(default_factory=list)
