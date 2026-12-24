"""Seed a DAFTAR library so every page has something real to render.

Two modes:

    python scripts/seed_demo.py                 # real papers from arXiv (network)
    python scripts/seed_demo.py --offline       # bundled sample texts, no network
    python scripts/seed_demo.py --reset         # empty the library first

The default mode goes through the exact same ingestion path the API uses
(metadata client + PDF download + section/chunk/embedding/extraction pipeline),
so everything in the seeded database is a genuine record with a real DOI or
arXiv ID.

There is no synthetic "demo dataset" pretending to be research. The --offline
mode exists for machines with no network: it imports a handful of short
passages that are explicitly labelled as sample text in their title, venue and
abstract prefix, so they can never be mistaken for real publications. They are
useful for exercising the UI, not for drawing conclusions.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
BACKEND_DIR = REPO_ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

# Papers that make a convincing cross-section of modern NLP/IR work and cite
# each other, which makes the knowledge graph and citation explorer non-empty.
DEFAULT_ARXIV_IDS = [
    "2004.04906",  # DPR — dense passage retrieval
    "2005.11401",  # RAG — retrieval-augmented generation
    "2104.08663",  # BEIR — IR benchmark
    "2104.08821",  # SimCSE — contrastive sentence embeddings
    "2112.09118",  # Contriever — unsupervised dense retrieval
    "1910.10683",  # T5 — text-to-text transformer
    "2004.12832",  # ColBERT — late interaction
]

COLLECTION_NAME = "Dense retrieval starter set"

# Explicitly labelled sample text. Each entry is a short original paragraph
# written for this repository; none of it claims to be a published paper.
SAMPLE_DOCUMENTS: list[dict[str, Any]] = [
    {
        "title": "Sample text: how dual encoders score passages",
        "abstract": (
            "SAMPLE TEXT bundled with DAFTAR for offline UI testing. This is not a "
            "published paper and must not be cited."
        ),
        "text": (
            "A dual encoder maps questions and passages into one shared embedding space. "
            "Each passage is encoded once, offline, and the resulting vectors are stored in an "
            "index. At query time only the question is encoded, and the nearest passages are "
            "returned by cosine similarity. The main strength is cost: encoding a corpus happens "
            "once, while each query costs a single forward pass. The main weakness is that the "
            "passage representation is fixed before the question is known, so fine-grained "
            "matching between a specific claim and a specific sentence is only approximated. "
            "This section exists so the chunker has several paragraphs of realistic technical "
            "prose to segment and so retrieval has something with distinctive vocabulary to find."
        ),
        "authors": ["DAFTAR sample corpus"],
        "venue": "DAFTAR sample documents (not published)",
    },
    {
        "title": "Sample text: why lexical and dense retrieval disagree",
        "abstract": (
            "SAMPLE TEXT bundled with DAFTAR for offline UI testing. This is not a "
            "published paper and must not be cited."
        ),
        "text": (
            "Lexical retrieval scores a passage by counting overlapping terms, weighted by how "
            "rare each term is across the corpus. It is exact: a rare identifier in a query is "
            "matched verbatim, and there is nothing to hallucinate. Dense retrieval instead scores "
            "by geometric proximity in an embedding space, so it can match a paraphrase that shares "
            "no words with the passage. The two fail in opposite directions. Lexical retrieval "
            "misses paraphrases and synonyms; dense retrieval can rank a topically related passage "
            "highly even when it does not contain the requested fact. Combining their rankings, "
            "either by reciprocal rank fusion or by a learned reranker, tends to recover the "
            "recall of the lexical system while keeping the semantic reach of the dense one. "
            "Measurements in this repository show the fused system trading a small amount of "
            "precision at ten for a wider recall, which matters more when the downstream reader "
            "is an extractive assistant that needs at least one supporting passage."
        ),
        "authors": ["DAFTAR sample corpus"],
        "venue": "DAFTAR sample documents (not published)",
    },
    {
        "title": "Sample text: evidence spans and grounded answers",
        "abstract": (
            "SAMPLE TEXT bundled with DAFTAR for offline UI testing. This is not a "
            "published paper and must not be cited."
        ),
        "text": (
            "An extractive research assistant should answer only from retrieved spans, and every "
            "sentence it produces should point at the span it came from. That constraint makes the "
            "system testable: if a sentence has no supporting span, the sentence is a bug rather "
            "than a stylistic choice. The pipeline therefore has to refuse. When the best retrieved "
            "span is not actually about the question, the correct behaviour is to say so and stop, "
            "not to compose a plausible paragraph from adjacent material. Refusal is a feature of "
            "the design, not a failure of it. Two signals drive that decision here: the maximum "
            "similarity between the question and any retrieved chunk, and the fraction of the "
            "question's content words that appear in the retrieved text. Both thresholds are "
            "calibrated per embedding model, because a fixed cut-off that works for one model is "
            "far too permissive or far too strict for another."
        ),
        "authors": ["DAFTAR sample corpus"],
        "venue": "DAFTAR sample documents (not published)",
    },
]


def _reset_library(db) -> int:
    from app.db.models import Paper, Topic
    from app.services.ingestion import delete_paper

    ids = [pid for (pid,) in db.query(Paper.id).all()]
    for pid in ids:
        delete_paper(db, pid)
    db.query(Topic).delete(synchronize_session=False)
    db.commit()
    return len(ids)


def _ensure_collection(db, name: str, description: str) -> int:
    from app.db.models import Collection, CollectionPaper

    col = db.query(Collection).filter(Collection.name == name).first()
    if col is None:
        col = Collection(name=name, description=description)
        db.add(col)
        db.flush()
    return col.id


def _attach_to_collection(db, collection_id: int, paper_ids: list[int]) -> None:
    from app.db.models import CollectionPaper

    existing = {
        pid
        for (pid,) in db.query(CollectionPaper.paper_id)
        .filter(CollectionPaper.collection_id == collection_id)
        .all()
    }
    for pid in paper_ids:
        if pid not in existing:
            db.add(CollectionPaper(collection_id=collection_id, paper_id=pid))
    db.commit()


def _report(result: dict[str, Any]) -> None:
    status = result.get("status")
    title = (result.get("title") or "")[:70]
    print(f"  [{status}] {title}")
    if result.get("message"):
        print(f"           {result['message']}")
    for warning in result.get("warnings") or []:
        print(f"           ! {warning}")


def seed_online(db) -> list[int]:
    from app.services.ingestion import import_arxiv

    print(f"Importing {len(DEFAULT_ARXIV_IDS)} papers from arXiv (this downloads PDFs)...")
    imported: list[int] = []
    for arxiv_id in DEFAULT_ARXIV_IDS:
        print(f"- arXiv:{arxiv_id}")
        try:
            result = import_arxiv(db, arxiv_id, download_pdf=True)
        except Exception as exc:  # network/parse failures must not abort the seed
            print(f"  [failed] {type(exc).__name__}: {exc}")
            continue
        _report(result)
        if result.get("paper_id"):
            imported.append(int(result["paper_id"]))
    return imported


def seed_offline(db) -> list[int]:
    from app.schemas.paper import TextImportRequest
    from app.services.ingestion import import_text

    print(f"Importing {len(SAMPLE_DOCUMENTS)} bundled sample documents (no network).")
    print("These are labelled sample text, not publications.")
    imported: list[int] = []
    for doc in SAMPLE_DOCUMENTS:
        try:
            result = import_text(db, TextImportRequest(**doc))
        except Exception as exc:
            print(f"  [failed] {doc['title']}: {type(exc).__name__}: {exc}")
            continue
        _report(result)
        if result.get("paper_id"):
            imported.append(int(result["paper_id"]))
    return imported


def main() -> int:
    parser = argparse.ArgumentParser(description="Seed a DAFTAR library with real or sample documents.")
    parser.add_argument("--offline", action="store_true", help="use bundled sample text instead of arXiv")
    parser.add_argument("--reset", action="store_true", help="delete every paper before seeding")
    parser.add_argument("--no-embed", action="store_true", help="skip embedding (BM25 only, much faster)")
    args = parser.parse_args()

    from app.core.config import get_settings
    from app.db.session import init_db, session_scope

    settings = get_settings()
    init_db()
    db = session_scope()
    try:
        print(f"Database : {settings.database_url}")
        print(f"Data dir : {settings.data_dir}")
        print(f"Embedding: {settings.embedding_model} (backend={settings.embedding_backend})")

        if args.reset:
            removed = _reset_library(db)
            print(f"Reset    : removed {removed} papers")

        if args.no_embed:
            # ingest_document honours this through the embedding helper; setting
            # the backend to "hash" keeps the run offline and fast.
            print("Note     : --no-embed sets DAFTAR_EMBEDDING_BACKEND=hash for this run")
            settings.embedding_backend = "hash"

        imported = seed_offline(db) if args.offline else seed_online(db)

        if imported:
            col_id = _ensure_collection(
                db,
                COLLECTION_NAME if not args.offline else "Sample corpus (offline)",
                "Created by scripts/seed_demo.py.",
            )
            _attach_to_collection(db, col_id, imported)
            print(f"Collection: added {len(imported)} papers to collection {col_id}")

        from app.db.models import Chunk, Embedding, Extraction, GraphEdge, Paper
        from sqlalchemy import func

        counts = {
            "papers": db.query(func.count(Paper.id)).scalar() or 0,
            "chunks": db.query(func.count(Chunk.id)).scalar() or 0,
            "embeddings": db.query(func.count(Embedding.id)).scalar() or 0,
            "extractions": db.query(func.count(Extraction.id)).scalar() or 0,
            "graph_edges": db.query(func.count(GraphEdge.id)).scalar() or 0,
        }
        print("Library totals: " + ", ".join(f"{k}={v}" for k, v in counts.items()))
        if not imported:
            print("Nothing was imported. Check the network (online mode) or the logs above.")
            return 1
        return 0
    finally:
        db.close()


if __name__ == "__main__":
    raise SystemExit(main())
