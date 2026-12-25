"""Shared pytest fixtures.

Environment is configured *before* the app is imported so tests run fully
offline with the deterministic hashed-ngram embedding fallback and a temporary
SQLite database; no network access or model downloads are needed.
"""

from __future__ import annotations

import os
import tempfile
from pathlib import Path

import pytest

_TMP = Path(tempfile.mkdtemp(prefix="daftar_test_"))
os.environ["DAFTAR_DATA_DIR"] = str(_TMP / "data")
os.environ["DAFTAR_DATABASE_URL"] = f"sqlite:///{(_TMP / 'data' / 'test.db').as_posix()}"
os.environ["DAFTAR_EMBEDDING_BACKEND"] = "hash"
os.environ["DAFTAR_EMBEDDING_MODEL"] = "BAAI/bge-small-en-v1.5"
os.environ["DAFTAR_ENABLE_RERANKER"] = "false"
os.environ["DAFTAR_LLM_PROVIDER"] = "none"
os.environ["DAFTAR_SEED_TOKEN"] = "test-seed-token"
os.environ["DAFTAR_EXPERIMENTS_DIR"] = str(Path(__file__).resolve().parents[2] / "experiments")

from fastapi.testclient import TestClient  # noqa: E402

from app.core.config import get_settings  # noqa: E402
from app.db.session import drop_db, init_db  # noqa: E402
from app.main import app  # noqa: E402

SAMPLE_PAPERS: list[dict] = [
    {
        "title": "Dense Retrieval for Scientific Claim Verification",
        "abstract": (
            "Scientific claim verification requires retrieving relevant evidence from a large corpus. "
            "We propose a dense retrieval model trained with contrastive learning on scientific abstracts. "
            "Experiments on the SciFact dataset show that our hybrid retrieval approach improves recall over BM25. "
            "However, the method is limited by computational cost and depends on large labelled datasets."
        ),
        "authors": ["A. Researcher", "B. Scientist"],
        "year": 2023,
        "venue": "Proceedings of NLP Conference",
        "doi": "10.1000/test.1",
        "text": (
            "Introduction\n"
            "Scientific claim verification is the task of deciding whether a claim is supported or refuted by evidence. "
            "Prior work relied on sparse lexical retrieval such as BM25. Dense passage retrieval with BERT encoders has "
            "recently improved recall on open-domain question answering [1].\n\n"
            "Methodology\n"
            "We use a bi-encoder based on SciBERT and train it with contrastive learning using in-batch negatives. "
            "We use the SciFact dataset and evaluate with recall and nDCG. We also compare against BM25 and a cross-encoder reranker. "
            "Our approach extends the dense retrieval model of [1] and improves upon it.\n\n"
            "Results\n"
            "On SciFact, our hybrid retriever achieves nDCG of 0.71 and outperforms BM25 by 12 points. "
            "It improves upon the dense baseline. The cross-encoder reranker further improves precision.\n\n"
            "Limitations\n"
            "Our approach is limited by computational cost at inference time and requires large labelled datasets for training. "
            "The method does not generalize to low-resource domains. Future work should explore distillation and domain adaptation.\n\n"
            "References\n"
            "[1] Karpukhin, V. et al. Dense Passage Retrieval for Open-Domain Question Answering. 2020.\n"
            "[2] Wadden, D. et al. Fact or Fiction: Verifying Scientific Claims. 2020."
        ),
    },
    {
        "title": "Efficient Sparse Retrieval with BM25 for Scientific Search",
        "abstract": (
            "Sparse lexical retrieval remains a strong baseline for scientific search. We study BM25 parameter sensitivity "
            "on the SciFact dataset. Results show that BM25 achieves competitive recall at very low computational cost, "
            "but fails to capture semantic paraphrases. The main limitation is vocabulary mismatch."
        ),
        "authors": ["C. Engineer"],
        "year": 2021,
        "venue": "Journal of Information Retrieval",
        "doi": "10.1000/test.2",
        "text": (
            "Introduction\n"
            "Sparse lexical retrieval with BM25 is widely used for scientific search. Dense retrieval methods have been "
            "proposed but they are limited by computational cost.\n\n"
            "Methodology\n"
            "We evaluate BM25 on the SciFact dataset using recall and MRR. We vary the k1 and b parameters.\n\n"
            "Results\n"
            "BM25 achieves a recall of 0.65 on SciFact at low latency. However, it fails on paraphrased queries and "
            "underperforms dense retrieval on semantic queries.\n\n"
            "Limitations\n"
            "The main limitation is vocabulary mismatch, and the approach is limited to exact lexical overlap. "
            "Future work should combine sparse retrieval with dense reranking.\n\n"
            "References\n"
            "[1] Robertson, S. The Probabilistic Relevance Framework: BM25 and Beyond. 2009."
        ),
    },
    {
        "title": "Graph Neural Networks for Citation Recommendation",
        "abstract": (
            "Citation recommendation can be framed as link prediction on a citation graph. We propose a graph neural network "
            "that aggregates neighbourhood information. Experiments on the DBLP dataset show improvements in recall. "
            "The method is limited by scalability to large graphs and lacks interpretability."
        ),
        "authors": ["D. Analyst", "E. Graph"],
        "year": 2022,
        "venue": "Graph Learning Workshop",
        "doi": "10.1000/test.3",
        "text": (
            "Introduction\n"
            "Citation recommendation helps researchers find relevant papers. Graph neural networks can model citation structure.\n\n"
            "Methodology\n"
            "We propose a graph neural network with attention pooling trained on the DBLP dataset. We evaluate with recall and F1.\n\n"
            "Results\n"
            "Our model improves recall over matrix factorization baselines. The approach extends graph convolutional networks "
            "and outperforms them.\n\n"
            "Limitations\n"
            "Our method is limited by scalability to large citation graphs and lacks interpretability. Future work should study "
            "inductive settings.\n\n"
            "References\n"
            "[1] Kipf, T. Semi-Supervised Classification with Graph Convolutional Networks. 2017."
        ),
    },
]


@pytest.fixture()
def client():
    """Function-scoped API client with a clean database for every test."""
    get_settings().ensure_dirs()
    drop_db()
    init_db()
    with TestClient(app) as c:
        yield c


def import_sample(client: TestClient, index: int) -> int:
    resp = client.post("/api/v1/papers/import/text", json=SAMPLE_PAPERS[index])
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["status"] == "imported", body
    return int(body["paper_id"])


@pytest.fixture()
def seeded(client: TestClient) -> list[int]:
    return [import_sample(client, i) for i in range(len(SAMPLE_PAPERS))]
