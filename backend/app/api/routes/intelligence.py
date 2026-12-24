"""Analysis, comparison, gap discovery, citations and the research assistant."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.errors import ValidationError
from app.db.session import get_db
from app.schemas.intelligence import AskRequest, CompareRequest
from app.services import analysis as analysis_service
from app.services import assistant as assistant_service
from app.services import citations as citations_service
from app.services import gaps as gaps_service

router = APIRouter(tags=["intelligence"])


# ── Single-paper analysis ───────────────────────────────────────────────────


@router.get("/papers/{paper_id}/analysis")
def get_analysis(paper_id: int, db: Session = Depends(get_db)) -> dict[str, Any]:
    return analysis_service.get_analysis(db, paper_id)


@router.get("/papers/{paper_id}/brief")
def get_brief(paper_id: int, use_llm: bool = Query(default=False), db: Session = Depends(get_db)) -> dict[str, Any]:
    return analysis_service.generate_brief(db, paper_id, use_llm=use_llm)


# ── Multi-paper comparison ──────────────────────────────────────────────────


@router.post("/compare")
def compare(payload: CompareRequest, db: Session = Depends(get_db)) -> dict[str, Any]:
    try:
        return analysis_service.compare_papers(db, payload.paper_ids, include_llm=payload.include_llm)
    except ValueError as exc:
        raise ValidationError(str(exc)) from exc


# ── Research gap discovery ──────────────────────────────────────────────────


class GapRequest(BaseModel):
    collection_id: int | None = None
    paper_ids: list[int] | None = Field(default=None, max_length=200)


@router.post("/gaps/discover")
def discover_gaps(payload: GapRequest | None = None, db: Session = Depends(get_db)) -> dict[str, Any]:
    payload = payload or GapRequest()
    if payload.collection_id is not None and payload.paper_ids:
        raise ValidationError("Provide either collection_id or paper_ids, not both.")
    return gaps_service.discover_gaps(db, collection_id=payload.collection_id, paper_ids=payload.paper_ids)


# ── Citations ───────────────────────────────────────────────────────────────


@router.get("/papers/{paper_id}/citations")
def paper_citations(
    paper_id: int,
    refresh: bool = Query(default=False),
    external: bool = Query(default=True),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return citations_service.get_citations(db, paper_id, refresh=refresh, ensure_external=external)


@router.get("/papers/{paper_id}/related")
def paper_related(paper_id: int, limit: int = Query(default=8, ge=1, le=30), db: Session = Depends(get_db)) -> dict[str, Any]:
    return citations_service.related_papers(db, paper_id, limit=limit)


# ── Assistant ───────────────────────────────────────────────────────────────


@router.post("/assistant/ask")
def assistant_ask(payload: AskRequest, db: Session = Depends(get_db)) -> dict[str, Any]:
    return assistant_service.ask(db, payload)


@router.get("/assistant/conversations")
def assistant_conversations(db: Session = Depends(get_db)) -> dict[str, Any]:
    return {"conversations": assistant_service.list_conversations(db)}


@router.get("/assistant/conversations/{conversation_id}")
def assistant_conversation(conversation_id: int, db: Session = Depends(get_db)) -> dict[str, Any]:
    return assistant_service.get_conversation(db, conversation_id)


@router.delete("/assistant/conversations/{conversation_id}")
def assistant_delete(conversation_id: int, db: Session = Depends(get_db)) -> dict[str, Any]:
    assistant_service.delete_conversation(db, conversation_id)
    return {"deleted": True, "conversation_id": conversation_id}
