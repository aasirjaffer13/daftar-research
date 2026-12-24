"""Embedding backends with lazy loading, caching, batching and hardware-aware device selection.

Priority:
1. ``sentence_transformers`` model when available (CUDA if present, else CPU).
2. transformers mean-pooling for BERT-style scientific encoders (e.g. SciBERT).
3. deterministic hashed n-gram vectors (offline fallback; always available).
"""

from __future__ import annotations

import threading
from dataclasses import dataclass
from typing import Any, Protocol

import numpy as np

from app.core.config import get_settings
from app.core.logging import get_logger

logger = get_logger(__name__)

HASH_MODEL_NAME = "hash-ngram-512"
# Models whose architecture is not a sentence-transformers embedding model → mean pooling.
MEAN_POOL_MODELS = {"allenai/scibert_scivocab_uncased", "allenai/scibert_scivocab_cased", "allenai/scibert_scivocab_uncased"}
DEFAULT_MAX_SEQ_LENGTH = 384


class Embedder(Protocol):
    name: str
    dim: int

    def encode(self, texts: list[str], *, is_query: bool = False) -> np.ndarray: ...


class HashEmbedder:
    """Offline fallback: deterministic hashed word + bigram TF vectors (L2 normalised)."""

    name = HASH_MODEL_NAME
    dim = 512

    def __init__(self) -> None:
        from sklearn.feature_extraction.text import HashingVectorizer

        self._vec = HashingVectorizer(
            n_features=self.dim,
            alternate_sign=False,
            norm="l2",
            ngram_range=(1, 2),
            lowercase=True,
            token_pattern=r"(?u)\b[a-zA-Z][a-zA-Z0-9\-]{1,}\b",
            stop_words="english",
        )

    def encode(self, texts: list[str], *, is_query: bool = False) -> np.ndarray:
        matrix = self._vec.transform(texts or [""])
        return np.asarray(matrix.toarray(), dtype=np.float32)


class SentenceTransformerEmbedder:
    def __init__(self, name: str, device: str, batch_size: int, max_seq_length: int) -> None:
        from sentence_transformers import SentenceTransformer

        self.name = name
        self.batch_size = batch_size
        self._device = device
        kwargs: dict[str, Any] = {"device": device}
        if device == "cuda":
            try:
                import torch

                kwargs["model_kwargs"] = {"torch_dtype": torch.float16}
            except Exception:  # pragma: no cover
                pass
        model = SentenceTransformer(name, **kwargs)
        try:
            model.max_seq_length = max_seq_length
        except Exception:  # pragma: no cover
            pass
        self._model = model
        get_dim = getattr(model, "get_embedding_dimension", None) or model.get_sentence_embedding_dimension
        self.dim = int(get_dim() or 0)
        logger.info("Loaded sentence-transformers model %s on %s (dim=%s)", name, device, self.dim)

    def encode(self, texts: list[str], *, is_query: bool = False) -> np.ndarray:
        if not texts:
            return np.zeros((0, self.dim), dtype=np.float32)
        # BGE retrieval models are trained to prepend an instruction to short queries
        # (passages are encoded without it). Only applied when encoding a query.
        if is_query and "bge" in self.name.lower():
            prefix = "Represent this sentence for searching relevant passages: "
            texts = [t if t.startswith(prefix) else f"{prefix}{t}" for t in texts]
        emb = self._model.encode(
            texts,
            batch_size=self.batch_size,
            show_progress_bar=False,
            convert_to_numpy=True,
            normalize_embeddings=True,
        )
        emb = np.asarray(emb, dtype=np.float32)
        if emb.ndim == 1:
            emb = emb.reshape(1, -1)
        return emb

    def unload(self) -> None:
        self._model = None
        try:
            import torch

            if torch.cuda.is_available():
                torch.cuda.empty_cache()
        except Exception:  # pragma: no cover
            pass


class TransformersMeanEmbedder:
    """Mean-pooled encoder for BERT-style models such as SciBERT."""

    def __init__(self, name: str, device: str, batch_size: int, max_seq_length: int) -> None:
        import torch
        from transformers import AutoModel, AutoTokenizer

        self.name = name
        self.device = device
        self.batch_size = batch_size
        self.max_seq_length = max_seq_length
        self._torch = torch
        self._tokenizer = AutoTokenizer.from_pretrained(name)
        self._model = AutoModel.from_pretrained(name)
        self._model.eval()
        self._model.to(device)
        if device == "cuda":
            try:
                self._model.half()
            except Exception:  # pragma: no cover
                pass
        self.dim = int(self._model.config.hidden_size)
        logger.info("Loaded transformers mean-pool model %s on %s (dim=%s)", name, device, self.dim)

    def encode(self, texts: list[str], *, is_query: bool = False) -> np.ndarray:
        torch = self._torch
        if not texts:
            return np.zeros((0, self.dim), dtype=np.float32)
        chunks: list[np.ndarray] = []
        for start in range(0, len(texts), self.batch_size):
            batch = [t if (t and t.strip()) else " " for t in texts[start : start + self.batch_size]]
            enc = self._tokenizer(
                batch,
                padding=True,
                truncation=True,
                max_length=self.max_seq_length,
                return_tensors="pt",
            )
            enc = {k: v.to(self.device) for k, v in enc.items()}
            with torch.no_grad():
                output = self._model(**enc).last_hidden_state
                mask = enc["attention_mask"].unsqueeze(-1).to(output.dtype)
                summed = (output * mask).sum(dim=1)
                counts = mask.sum(dim=1).clamp(min=1e-9)
                pooled = summed / counts
                pooled = torch.nn.functional.normalize(pooled.float(), p=2, dim=1)
            chunks.append(pooled.cpu().numpy().astype(np.float32))
        return np.vstack(chunks)

    def unload(self) -> None:
        self._model = None
        self._tokenizer = None
        try:
            if self._torch.cuda.is_available():
                self._torch.cuda.empty_cache()
        except Exception:  # pragma: no cover
            pass


def resolve_device(preference: str | None = None) -> str:
    pref = (preference or get_settings().embedding_device or "auto").lower()
    if pref in {"cpu", "cuda"}:
        return pref
    try:
        import torch

        return "cuda" if torch.cuda.is_available() else "cpu"
    except Exception:
        return "cpu"


@dataclass
class _CacheEntry:
    embedder: Embedder
    heavy: bool


_lock = threading.RLock()
_cache: dict[str, _CacheEntry] = {}
_hash_embedder: HashEmbedder | None = None
_active_heavy: str | None = None


def _get_hash() -> HashEmbedder:
    global _hash_embedder
    if _hash_embedder is None:
        _hash_embedder = HashEmbedder()
    return _hash_embedder


def _unload_other_heavy(keep: str) -> None:
    global _active_heavy
    for key, entry in list(_cache.items()):
        if key != keep and entry.heavy and hasattr(entry.embedder, "unload"):
            try:
                entry.embedder.unload()  # type: ignore[attr-defined]
            except Exception:  # pragma: no cover
                pass
            del _cache[key]
    _active_heavy = keep


def _load_embedder(model_name: str) -> tuple[Embedder, bool]:
    settings = get_settings()
    backend = settings.embedding_backend.lower()
    if model_name == HASH_MODEL_NAME or backend == "hash":
        return _get_hash(), False
    device = resolve_device(settings.embedding_device)
    max_len = settings.embedding_max_seq_length if model_name not in MEAN_POOL_MODELS else max(512, settings.embedding_max_seq_length)
    if model_name in MEAN_POOL_MODELS:
        return TransformersMeanEmbedder(model_name, device, settings.embedding_batch_size, max_len), True
    try:
        embedder = SentenceTransformerEmbedder(model_name, device, settings.embedding_batch_size, max_len)
        return embedder, True
    except Exception as exc:
        logger.warning("Could not load sentence-transformers model %s (%s); trying transformers mean pooling", model_name, exc)
    try:
        return TransformersMeanEmbedder(model_name, device, settings.embedding_batch_size, max_len), True
    except Exception as exc:
        logger.warning("Could not load transformers model %s (%s)", model_name, exc)
        raise


def get_embedder(model_name: str | None = None, *, allow_fallback: bool = True) -> Embedder:
    """Return a cached embedder for ``model_name`` (defaults to settings)."""
    settings = get_settings()
    requested = model_name or settings.embedding_model
    if settings.embedding_backend.lower() == "hash":
        return _get_hash()
    with _lock:
        if requested in _cache:
            return _cache[requested].embedder
        try:
            embedder, heavy = _load_embedder(requested)
        except Exception as exc:
            if not allow_fallback:
                raise
            logger.warning("Embedding backend unavailable for %s (%s); falling back to %s", requested, exc, HASH_MODEL_NAME)
            embedder, heavy = _get_hash(), False
        if heavy:
            _unload_other_heavy(requested)
        _cache[requested] = _CacheEntry(embedder=embedder, heavy=heavy)
        return embedder


def embed_texts(
    texts: list[str],
    *,
    model_name: str | None = None,
    is_query: bool = False,
    allow_fallback: bool = True,
) -> tuple[str, np.ndarray]:
    """Embed texts, returning ``(actual_model_name, float32 matrix)``."""
    if not texts:
        embedder = get_embedder(model_name, allow_fallback=allow_fallback)
        return embedder.name, np.zeros((0, embedder.dim), dtype=np.float32)
    embedder = get_embedder(model_name, allow_fallback=allow_fallback)
    vectors = embedder.encode(texts, is_query=is_query)
    return embedder.name, vectors


def active_model_name(model_name: str | None = None) -> str:
    return get_embedder(model_name).name


def model_dim(model_name: str) -> int | None:
    try:
        return get_embedder(model_name).dim
    except Exception:
        return None


def release_all() -> None:
    """Free loaded transformer models (used between experiments)."""
    global _active_heavy
    with _lock:
        for entry in _cache.values():
            if entry.heavy and hasattr(entry.embedder, "unload"):
                try:
                    entry.embedder.unload()  # type: ignore[attr-defined]
                except Exception:  # pragma: no cover
                    pass
        _cache.clear()
        _active_heavy = None


def cached_models() -> list[str]:
    return sorted(_cache.keys())
