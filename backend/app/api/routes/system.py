"""System meta, health and experiment endpoints."""

from __future__ import annotations

import platform
import sys
import threading
from importlib import metadata as importlib_metadata
from typing import Any

from fastapi import APIRouter, Depends
from sqlalchemy import func, text
from sqlalchemy.orm import Session

from app import __version__
from app.core.config import get_settings
from app.db.models import Chunk, Embedding, Extraction, GraphEdge, Paper
from app.db.session import get_db
from app.retrieval.embeddings import HASH_MODEL_NAME, cached_models
from app.services import experiments as experiments_service

router = APIRouter(tags=["system"])


_DISTRIBUTIONS = (
    ("fastapi", "fastapi"),
    ("sqlalchemy", "sqlalchemy"),
    ("pydantic", "pydantic"),
    ("numpy", "numpy"),
    ("torch", "torch"),
    ("transformers", "transformers"),
    ("sentence-transformers", "sentence_transformers"),
    ("networkx", "networkx"),
    ("PyMuPDF", "pymupdf"),
)

_cuda_flag: bool | None = None
_cuda_lock = threading.Lock()


def _versions() -> dict[str, str | None]:
    """Read package versions from metadata without importing heavy libraries."""
    out: dict[str, str | None] = {"python": sys.version.split()[0], "platform": platform.platform()}
    for dist, label in _DISTRIBUTIONS:
        try:
            out[label] = importlib_metadata.version(dist)
        except Exception:
            out[label] = None
    return out


def _probe_cuda() -> bool:
    global _cuda_flag
    try:
        import torch

        _cuda_flag = bool(torch.cuda.is_available())
    except Exception:
        _cuda_flag = False
    return _cuda_flag


def warm_cuda_probe() -> None:
    """Start the torch/CUDA probe off the request path (torch import is slow on first use)."""
    if _cuda_flag is None:
        threading.Thread(target=_probe_cuda, daemon=True, name="cuda-probe").start()


def cuda_available() -> bool | None:
    """True/False when known, None while the background probe is still running."""
    if _cuda_flag is None:
        warm_cuda_probe()
    return _cuda_flag


@router.get("/health")
def health(db: Session = Depends(get_db)) -> dict[str, Any]:
    db_ok = True
    try:
        db.execute(text("SELECT 1"))
    except Exception:
        db_ok = False
    return {"status": "ok" if db_ok else "degraded", "database": db_ok, "version": __version__}


@router.get("/meta")
def meta(db: Session = Depends(get_db)) -> dict[str, Any]:
    settings = get_settings()
    versions = _versions()
    cuda = cuda_available()
    embedding_models = [
        {"model": m, "dim": int(d), "count": int(c)}
        for m, d, c in db.query(Embedding.model, Embedding.dim, func.count(Embedding.id)).group_by(Embedding.model, Embedding.dim).all()
    ]
    chunks = int(db.query(func.count(Chunk.id)).scalar() or 0)
    embedded = int(db.query(func.count(func.distinct(Embedding.chunk_id))).scalar() or 0)
    backend = settings.embedding_backend.lower()
    active = HASH_MODEL_NAME if backend == "hash" else settings.embedding_model
    if backend == "auto":
        active = embedding_models[0]["model"] if embedding_models else settings.embedding_model
    device = settings.embedding_device if settings.embedding_device in {"cpu", "cuda"} else ("cuda" if cuda else "cpu")
    warnings: list[str] = []
    if any(m["model"].startswith("hash-") for m in embedding_models) and settings.embedding_model != HASH_MODEL_NAME:
        warnings.append(
            "Some stored vectors were produced by the offline hashed-ngram fallback. "
            "Run 'Reindex' after the transformer model is available to upgrade them."
        )
    return {
        "app": settings.app_name,
        "version": __version__,
        "env": settings.env,
        "embedding": {
            "configured_model": settings.embedding_model,
            "active_model": active,
            "backend_setting": backend,
            "device_preference": settings.embedding_device,
            "device": device,
            "cuda_available": cuda,
            "cuda_probe_pending": cuda is None,
            "batch_size": settings.embedding_batch_size,
            "max_seq_length": settings.embedding_max_seq_length,
            "loaded_models": cached_models(),
            "stored_models": embedding_models,
            "dim": next((m["dim"] for m in embedding_models if m["model"] == active), None),
        },
        "reranker": {
            "enabled_by_default": settings.enable_reranker,
            "model": settings.reranker_model,
            "top_n": settings.rerank_top_n,
        },
        "llm": {
            "enabled": settings.llm_enabled,
            "provider": settings.llm_provider,
            "model": settings.llm_model or None,
        },
        "counts": {
            "papers": int(db.query(func.count(Paper.id)).scalar() or 0),
            "chunks": chunks,
            "embedded_chunks": embedded,
            "extractions": int(db.query(func.count(Extraction.id)).scalar() or 0),
            "graph_edges": int(db.query(func.count(GraphEdge.id)).scalar() or 0),
        },
        "features": {
            "fulltext_parsing": True,
            "semantic_search": True,
            "reranker_available": True,
            "structured_extraction": True,
            "comparative_analysis": True,
            "knowledge_graph": True,
            "gap_discovery": True,
            "citation_intelligence": True,
            "grounded_assistant": True,
            "llm_assisted": settings.llm_enabled,
            "external_metadata": True,
        },
        "versions": versions,
        "warnings": warnings,
    }


@router.get("/dashboard")
def dashboard(db: Session = Depends(get_db)) -> dict[str, Any]:
    from app.services.dashboard import get_dashboard

    return get_dashboard(db)


@router.get("/experiments")
def experiments() -> dict[str, Any]:
    return experiments_service.list_experiments()


@router.get("/experiments/{name}")
def experiment_detail(name: str) -> dict[str, Any]:
    return experiments_service.get_experiment(name)
