"""Pre-download embedding weights at image build time.

Run during ``docker build`` so the first request after a cold start is fast and
the container works without egress. Failure is not fatal: the embedding layer
degrades to the deterministic hashed n-gram embedder (see
``app/retrieval/embeddings.py``).
"""

from __future__ import annotations

import os
import sys

os.environ.setdefault("TOKENIZERS_PARALLELISM", "false")
os.environ.setdefault("HF_HUB_DISABLE_TELEMETRY", "1")

MODEL = os.environ.get("DAFTAR_EMBEDDING_MODEL", "BAAI/bge-small-en-v1.5")


def main() -> int:
    try:
        from sentence_transformers import SentenceTransformer

        SentenceTransformer(MODEL)
    except Exception as exc:  # pragma: no cover - network dependent
        print(f"WARNING: could not pre-cache {MODEL}: {exc}", file=sys.stderr)
        return 0
    print(f"cached {MODEL}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
