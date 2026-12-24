"""Optional cross-encoder reranking with a deterministic lexical fallback."""

from __future__ import annotations

import threading

from app.core.config import get_settings
from app.core.logging import get_logger
from app.retrieval.bm25 import tokenize
from app.retrieval.embeddings import resolve_device

logger = get_logger(__name__)

_lock = threading.RLock()
_cross_encoder = None
_cross_encoder_name: str | None = None
_load_failed: set[str] = set()


class LexicalReranker:
    """Fallback scorer: IDF-weighted query-term coverage of the candidate text."""

    name = "lexical-overlap"

    def score(self, query: str, texts: list[str]) -> list[float]:
        q_terms = list(dict.fromkeys(tokenize(query)))
        if not q_terms:
            return [0.0] * len(texts)
        out: list[float] = []
        for text in texts:
            doc_terms = set(tokenize(text))
            hits = sum(1 for t in q_terms if t in doc_terms)
            out.append(hits / len(q_terms))
        return out


def _get_cross_encoder(model_name: str):
    global _cross_encoder, _cross_encoder_name
    with _lock:
        if _cross_encoder is not None and _cross_encoder_name == model_name:
            return _cross_encoder
        if model_name in _load_failed:
            return None
        try:
            from sentence_transformers import CrossEncoder

            device = resolve_device(get_settings().embedding_device)
            _cross_encoder = CrossEncoder(model_name, device=device)
            _cross_encoder_name = model_name
            logger.info("Loaded cross-encoder reranker %s on %s", model_name, device)
            return _cross_encoder
        except Exception as exc:
            logger.warning("Cross-encoder %s unavailable (%s); lexical reranker will be used", model_name, exc)
            _load_failed.add(model_name)
            _cross_encoder = None
            return None


def rerank(
    query: str,
    candidates: list[tuple[str, str]],
    *,
    model_name: str | None = None,
    top_n: int | None = None,
    prefer_cross_encoder: bool = True,
) -> tuple[list[tuple[str, float]], str, bool]:
    """Reorder ``(key, text)`` candidates against ``query``.

    Returns ``(ranked [(key, score)], reranker_name, used_fallback)``.
    """
    if not candidates:
        return [], "none", False
    settings = get_settings()
    model = model_name or settings.reranker_model
    limited = candidates[: (top_n or len(candidates))]
    if prefer_cross_encoder:
        ce = _get_cross_encoder(model)
        if ce is not None:
            try:
                raw = ce.predict([(query, text) for _, text in limited], batch_size=32, show_progress_bar=False)
                scored = [(key, float(s)) for (key, _), s in zip(limited, raw, strict=True)]
                scored.sort(key=lambda t: -t[1])
                return scored, model, False
            except Exception as exc:  # pragma: no cover - runtime robustness
                logger.warning("Cross-encoder scoring failed (%s); using lexical fallback", exc)
    lex = LexicalReranker()
    scores = lex.score(query, [text for _, text in limited])
    scored = [(key, float(s)) for (key, _), s in zip(limited, scores, strict=True)]
    scored.sort(key=lambda t: -t[1])
    return scored, lex.name, True


def release_reranker() -> None:
    global _cross_encoder, _cross_encoder_name
    with _lock:
        _cross_encoder = None
        _cross_encoder_name = None
