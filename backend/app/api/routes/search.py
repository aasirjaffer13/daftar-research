"""Search routes."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.retrieval.service import ensure_embeddings, search_library
from app.schemas.search import SearchRequest, SearchResponse

router = APIRouter(tags=["search"])


@router.post("/search", response_model=SearchResponse)
def search(payload: SearchRequest, db: Session = Depends(get_db)) -> dict[str, Any]:
    return search_library(db, payload)


class ReindexResponse(BaseModel):
    model: str
    dim: int
    embedded: int
    total_chunks: int


@router.post("/search/reindex", response_model=ReindexResponse)
def reindex(db: Session = Depends(get_db)) -> dict[str, Any]:
    """Embed every chunk that lacks a vector for the currently active embedding model."""
    return ensure_embeddings(db)
