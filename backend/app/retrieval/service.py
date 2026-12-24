"""Search orchestration: candidate loading, embedding guarantees, BM25 + dense + RRF + rerank."""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Any

import numpy as np
from sqlalchemy import select as db_select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.logging import get_logger
from app.db.models import (
    Author,
    Chunk,
    CollectionPaper,
    Embedding,
    Paper,
    PaperAuthor,
    PaperTopic,
    Section,
    Topic,
)
from app.retrieval.bm25 import BM25Index, tokenize
from app.retrieval.embeddings import active_model_name, embed_texts, get_embedder
from app.retrieval.rerank import rerank
from app.schemas.search import SearchFilters, SearchRequest

logger = get_logger(__name__)

RRF_K = 60


@dataclass
class Candidate:
    chunk_id: int
    paper_id: int
    text: str
    page: int | None
    section_title: str | None
    section_kind: str | None
    paper_title: str
    year: int | None
    venue: str | None


def _id_chunks(ids: list[int], size: int = 800):
    for i in range(0, len(ids), size):
        yield ids[i : i + size]


def embed_input(paper_title: str, text: str) -> str:
    title = (paper_title or "").strip()
    return f"{title}\n{text}" if title else text


def _apply_candidate_filters(query, filters: SearchFilters):
    if filters.year_from is not None:
        query = query.filter(Paper.year.isnot(None), Paper.year >= filters.year_from)
    if filters.year_to is not None:
        query = query.filter(Paper.year.isnot(None), Paper.year <= filters.year_to)
    if filters.venue:
        query = query.filter(Paper.venue.ilike(f"%{filters.venue.strip()}%"))
    if filters.author:
        sub = (
            db_select_paper_ids_by_author(filters.author)
        )
        query = query.filter(Paper.id.in_(sub))
    if filters.topic:
        topic_sub = (
            db_select(PaperTopic.paper_id)
            .join(Topic, Topic.id == PaperTopic.topic_id)
            .where(Topic.name.ilike(f"%{filters.topic.strip().lower()}%"))
        )
        query = query.filter(Paper.id.in_(topic_sub))
    if filters.section_kind:
        query = query.filter(Section.kind == filters.section_kind)
    if filters.collection_id is not None:
        query = query.filter(
            Paper.id.in_(db_select(CollectionPaper.paper_id).where(CollectionPaper.collection_id == filters.collection_id))
        )
    if filters.paper_ids:
        query = query.filter(Paper.id.in_(filters.paper_ids))
    return query


def db_select_paper_ids_by_author(name: str):
    return (
        db_select(PaperAuthor.paper_id)
        .join(Author, Author.id == PaperAuthor.author_id)
        .where(Author.name.ilike(f"%{name.strip()}%"))
    )


def fetch_candidates(db: Session, filters: SearchFilters | None = None, *, paper_ids: list[int] | None = None) -> list[Candidate]:
    filters = filters or SearchFilters()
    if paper_ids:
        filters = filters.model_copy(update={"paper_ids": paper_ids})
    query = (
        db.query(
            Chunk.id,
            Chunk.paper_id,
            Chunk.text,
            Chunk.page,
            Section.title,
            Section.kind,
            Paper.title,
            Paper.year,
            Paper.venue,
        )
        .join(Paper, Paper.id == Chunk.paper_id)
        .outerjoin(Section, Section.id == Chunk.section_id)
    )
    query = _apply_candidate_filters(query, filters)
    rows = query.all()
    return [
        Candidate(
            chunk_id=int(r[0]),
            paper_id=int(r[1]),
            text=r[2] or "",
            page=r[3],
            section_title=r[4],
            section_kind=r[5],
            paper_title=r[6] or f"Paper {r[1]}",
            year=r[7],
            venue=r[8],
        )
        for r in rows
    ]


def ensure_embeddings(
    db: Session,
    *,
    items: list[tuple[int, str, str]] | None = None,
    model_name: str | None = None,
) -> dict[str, Any]:
    """Ensure every chunk has an embedding for the active model.

    ``items`` is a list of ``(chunk_id, paper_title, chunk_text)``. When omitted,
    all chunks in the library are considered.
    """
    settings = get_settings()
    embedder = get_embedder(model_name or settings.embedding_model)
    model = embedder.name
    existing_ids = {row[0] for row in db.query(Embedding.chunk_id).filter(Embedding.model == model).all()}

    if items is None:
        items = [
            (int(cid), title or "", text or "")
            for cid, title, text in db.query(Chunk.id, Paper.title, Chunk.text).join(Paper, Paper.id == Chunk.paper_id).all()
        ]
    missing = [it for it in items if it[0] not in existing_ids]
    embedded = 0
    batch = max(settings.embedding_batch_size * 2, 16)
    for start in range(0, len(missing), batch):
        part = missing[start : start + batch]
        texts = [embed_input(title, text) for _, title, text in part]
        actual, vectors = embed_texts(texts, model_name=model, allow_fallback=False)
        for (chunk_id, _, _), vec in zip(part, vectors, strict=True):
            if chunk_id in existing_ids:
                continue
            db.add(Embedding(chunk_id=chunk_id, model=actual, dim=int(vec.shape[0]), vector=[round(float(x), 6) for x in vec]))
            embedded += 1
        db.flush()
    db.commit()
    return {"model": model, "dim": embedder.dim, "embedded": embedded, "total_chunks": len(items)}


def _load_dense_matrix(db: Session, model: str, chunk_ids: list[int], dim: int) -> tuple[np.ndarray, np.ndarray]:
    ids_out: list[int] = []
    vecs: list[list[float]] = []
    for group in _id_chunks(chunk_ids):
        for cid, vector in db.query(Embedding.chunk_id, Embedding.vector).filter(
            Embedding.model == model, Embedding.chunk_id.in_(group)
        ):
            ids_out.append(int(cid))
            vecs.append(vector)
    if not vecs:
        return np.zeros(0, dtype=np.int64), np.zeros((0, dim), dtype=np.float32)
    matrix = np.asarray(vecs, dtype=np.float32)
    norms = np.linalg.norm(matrix, axis=1, keepdims=True)
    norms[norms == 0] = 1.0
    matrix = matrix / norms
    return np.asarray(ids_out, dtype=np.int64), matrix


def _authors_map(db: Session, paper_ids: list[int]) -> dict[int, list[str]]:
    if not paper_ids:
        return {}
    out: dict[int, list[str]] = {}
    for pid, name in (
        db.query(PaperAuthor.paper_id, Author.name)
        .join(Author, Author.id == PaperAuthor.author_id)
        .filter(PaperAuthor.paper_id.in_(paper_ids))
        .order_by(PaperAuthor.paper_id, PaperAuthor.position)
    ):
        out.setdefault(int(pid), []).append(name)
    return out


def _short_sentence(text: str, limit: int = 260) -> str:
    text = " ".join((text or "").split())
    if len(text) <= limit:
        return text
    cut = text[:limit]
    last_space = cut.rfind(" ")
    return cut[:last_space] + "…"


def search_library(db: Session, request: SearchRequest, *, embedding_model: str | None = None) -> dict[str, Any]:
    t0 = time.perf_counter()
    settings = get_settings()
    notes: list[str] = []
    candidates = fetch_candidates(db, request.filters)
    if not candidates:
        return {
            "query": request.query,
            "mode": request.mode,
            "embedding_model": None,
            "rerank_applied": False,
            "rerank_model": None,
            "candidates": 0,
            "took_ms": round((time.perf_counter() - t0) * 1000, 1),
            "results": [],
            "notes": ["No indexed chunks match the filters. Import papers or relax the filters."],
        }

    by_id = {c.chunk_id: c for c in candidates}
    pool = min(len(candidates), max(50, request.top_k * 5))
    bm25_scores: dict[int, float] = {}
    bm25_rank: dict[int, int] = {}
    dense_scores: dict[int, float] = {}
    dense_rank: dict[int, int] = {}
    bm25_index: BM25Index | None = None
    embedding_model_used: str | None = None
    rerank_applied = False
    rerank_model: str | None = None
    fused: dict[int, float] = {}

    if request.mode in ("bm25", "hybrid"):
        bm25_index = BM25Index([c.chunk_id for c in candidates], [c.text for c in candidates])
        for rank, (cid, score) in enumerate(bm25_index.search(request.query, top_k=pool), start=1):
            bm25_scores[cid] = score
            bm25_rank[cid] = rank

    if request.mode in ("dense", "hybrid"):
        model_name = active_model_name(embedding_model or settings.embedding_model)
        embedding_model_used = model_name
        if model_name.startswith("hash-"):
            notes.append("Transformer embedding model unavailable; using the offline hashed-ngram embedding backend.")
        items = [(c.chunk_id, c.paper_title, c.text) for c in candidates]
        try:
            ensure_embeddings(db, items=items, model_name=model_name)
        except Exception as exc:  # pragma: no cover - defensive
            logger.warning("Embedding failed (%s); falling back to BM25 only", exc)
            notes.append("Dense retrieval failed for this query; results are lexical only.")
        dim = get_embedder(model_name).dim
        ids_arr, matrix = _load_dense_matrix(db, model_name, [c.chunk_id for c in candidates], dim)
        if len(ids_arr) > 0:
            _, qvec = embed_texts([request.query], model_name=model_name, is_query=True)
            q = np.asarray(qvec, dtype=np.float32).reshape(-1)
            qn = np.linalg.norm(q)
            if qn > 0:
                q = q / qn
            sims = matrix @ q
            k = min(pool, len(sims))
            top_idx = np.argsort(-sims)[:k]
            for rank, idx in enumerate(top_idx, start=1):
                cid = int(ids_arr[idx])
                if cid not in by_id:
                    continue
                dense_scores[cid] = float(sims[idx])
                dense_rank[cid] = rank

    if request.mode == "bm25":
        ranked_ids = [cid for cid, _ in sorted(bm25_scores.items(), key=lambda t: -t[1])]
    elif request.mode == "dense":
        ranked_ids = [cid for cid, _ in sorted(dense_scores.items(), key=lambda t: -t[1])]
    else:
        for cid, rank in bm25_rank.items():
            fused[cid] = fused.get(cid, 0.0) + 1.0 / (RRF_K + rank)
        for cid, rank in dense_rank.items():
            fused[cid] = fused.get(cid, 0.0) + 1.0 / (RRF_K + rank)
        ranked_ids = [cid for cid, _ in sorted(fused.items(), key=lambda t: -t[1])]

    # Optional reranking
    want_rerank = request.rerank or settings.enable_reranker
    rerank_scores: dict[int, float] = {}
    if want_rerank and ranked_ids:
        rerank_pool_ids = ranked_ids[: max(request.top_k, settings.rerank_top_n)]
        pairs = [(str(cid), embed_input(by_id[cid].paper_title, by_id[cid].text)) for cid in rerank_pool_ids]
        ordered, used_name, used_fallback = rerank(request.query, pairs, top_n=len(pairs))
        rerank_applied = True
        rerank_model = used_name
        if used_fallback:
            notes.append(f"Cross-encoder unavailable; reranked with deterministic {used_name}.")
        rerank_order: list[int] = []
        for key, score in ordered:
            cid = int(key)
            rerank_scores[cid] = score
            rerank_order.append(cid)
        # keep any remaining ranked ids after the reranked pool
        ranked_ids = rerank_order + [cid for cid in ranked_ids if cid not in rerank_scores]
        ranked_ids = ranked_ids[: len(rerank_pool_ids)]

    top_ids = ranked_ids[: request.top_k]
    authors = _authors_map(db, list({by_id[cid].paper_id for cid in top_ids}))
    query_terms = list(dict.fromkeys(tokenize(request.query)))

    results: list[dict[str, Any]] = []
    for cid in top_ids:
        c = by_id[cid]
        scores: dict[str, float] = {}
        if cid in bm25_scores:
            scores["bm25"] = round(bm25_scores[cid], 4)
            scores["bm25_rank"] = float(bm25_rank[cid])
        if cid in dense_scores:
            scores["dense"] = round(dense_scores[cid], 4)
            scores["dense_rank"] = float(dense_rank[cid])
        if cid in fused:
            scores["rrf"] = round(fused[cid], 6)
        if cid in rerank_scores:
            scores["rerank"] = round(rerank_scores[cid], 4)

        if rerank_applied and cid in rerank_scores:
            final_score = rerank_scores[cid]
        elif request.mode == "hybrid":
            final_score = fused.get(cid, 0.0)
        elif request.mode == "bm25":
            final_score = bm25_scores.get(cid, 0.0)
        else:
            final_score = dense_scores.get(cid, 0.0)
        scores["final"] = round(float(final_score), 6)

        # matched terms (lexical overlap)
        if bm25_index is not None:
            pos = next((i for i, cid2 in enumerate(bm25_index.doc_ids) if cid2 == cid), None)
            matched = bm25_index.matched_terms(request.query, pos) if pos is not None else []
        else:
            doc_terms = set(tokenize(c.text)) | set(tokenize(c.paper_title))
            matched = [t for t in query_terms if t in doc_terms]

        explanation_parts: list[str] = []
        if cid in dense_scores and request.mode in ("dense", "hybrid"):
            explanation_parts.append(
                f"semantic similarity {dense_scores[cid]:.3f} with the query embedding ({embedding_model_used})"
            )
        if cid in bm25_scores and request.mode in ("bm25", "hybrid"):
            explanation_parts.append(f"BM25 lexical score {bm25_scores[cid]:.2f}")
        if request.mode == "hybrid" and cid in fused:
            explanation_parts.append(f"reciprocal-rank-fusion score {fused[cid]:.4f}")
        if matched:
            explanation_parts.append("matched terms: " + ", ".join(matched[:6]))
        if cid in rerank_scores:
            explanation_parts.append(f"rerank score {rerank_scores[cid]:.3f} ({rerank_model})")
        if not explanation_parts:
            explanation_parts.append("retrieved by the selected retrieval mode")

        results.append(
            {
                "chunk_id": c.chunk_id,
                "paper_id": c.paper_id,
                "paper_title": c.paper_title,
                "authors": authors.get(c.paper_id, []),
                "year": c.year,
                "venue": c.venue,
                "section_title": c.section_title,
                "section_kind": c.section_kind,
                "page": c.page,
                "text": c.text,
                "score": float(final_score),
                "scores": scores,
                "matched_terms": matched[:10],
                "explanation": "; ".join(explanation_parts).capitalize() + ".",
            }
        )

    took_ms = round((time.perf_counter() - t0) * 1000, 1)
    return {
        "query": request.query,
        "mode": request.mode,
        "embedding_model": embedding_model_used,
        "rerank_applied": rerank_applied,
        "rerank_model": rerank_model,
        "candidates": len(candidates),
        "took_ms": took_ms,
        "results": results,
        "notes": notes,
    }
