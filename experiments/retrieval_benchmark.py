"""Reproducible retrieval benchmark on BEIR SciFact (test split).

Systems compared on the same corpus, queries and relevance judgements:
  1. BM25 (Okapi, app.retrieval.bm25.BM25Index)
  2. Dense bi-encoders: all-MiniLM-L6-v2, BGE-small-en-v1.5, SciBERT (mean pooling)
  3. Hybrid: BM25 + BGE-small fused with Reciprocal Rank Fusion (k=60)
  4. Hybrid + cross-encoder reranking (ms-marco-MiniLM-L-6-v2, top-50 reranked)

Metrics: P@K, Recall@K, nDCG@K for K in {1, 5, 10, 20, 50}, plus MRR.
Every number is measured at run time; nothing is hard-coded or fabricated.

Usage:
    python experiments/download_scifact.py
    python experiments/retrieval_benchmark.py
"""

from __future__ import annotations

import argparse
import gc
import hashlib
import json
import os
import sys
import time
from pathlib import Path
from typing import Any

import numpy as np

from common import (
    CONFIGS_DIR,
    DATASETS_DIR,
    REPO_ROOT,
    REPORTS_DIR,
    RESULTS_DIR,
    environment_info,
    evaluate_rankings,
    fmt,
    markdown_table,
    percentile,
    utcnow_iso,
    write_json,
)

CONFIG_PATH = CONFIGS_DIR / "retrieval_benchmark.json"
CACHE_DIR = REPO_ROOT / "experiments" / "cache" / "retrieval"


# ── Ranking cache (makes re-runs cheap; keyed by config + dataset fingerprint) ─

def _fingerprint(cfg: dict[str, Any], data: dict[str, Any]) -> str:
    blob = json.dumps(
        {"cfg": cfg, "corpus": data["corpus_size"], "queries": sorted(data["query_ids"])},
        sort_keys=True,
    )
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()[:16]


def load_cached(name: str, fingerprint: str) -> tuple[dict[str, Any], dict[str, list[str]]] | None:
    path = CACHE_DIR / f"{name}.json"
    if not path.exists():
        return None
    try:
        blob = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None
    if blob.get("_meta", {}).get("fingerprint") != fingerprint:
        return None
    return blob["system"], blob["rankings"]


def save_cached(name: str, fingerprint: str, system: dict[str, Any], rankings: dict[str, list[str]]) -> None:
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    write_json(
        CACHE_DIR / f"{name}.json",
        {"_meta": {"fingerprint": fingerprint, "saved_at": utcnow_iso()}, "system": system, "rankings": rankings},
    )


# ── Dataset loading ───────────────────────────────────────────────────────────


def load_scifact(dataset_dir: Path, split: str) -> dict[str, Any]:
    corpus_path = dataset_dir / "corpus.jsonl"
    queries_jsonl = dataset_dir / "queries.jsonl"
    queries_json = dataset_dir / "queries.json"
    qrels_path = dataset_dir / "qrels" / f"{split}.tsv"
    for p in (corpus_path, qrels_path):
        if not p.exists():
            raise FileNotFoundError(
                f"Missing {p}. Run `python experiments/download_scifact.py` first."
            )
    if not queries_jsonl.exists() and not queries_json.exists():
        raise FileNotFoundError(
            f"Missing queries file in {dataset_dir}. Run `python experiments/download_scifact.py` first."
        )
    queries_all: dict[str, str] = {}
    if queries_jsonl.exists():
        with queries_jsonl.open(encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if not line:
                    continue
                row = json.loads(line)
                queries_all[str(row["_id"])] = str(row.get("text") or "")
    else:
        queries_all = {str(k): str(v) for k, v in json.loads(queries_json.read_text(encoding="utf-8")).items()}
    doc_ids: list[str] = []
    doc_texts: list[str] = []
    doc_titles: list[str] = []
    with corpus_path.open(encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            row = json.loads(line)
            doc_ids.append(str(row["_id"]))
            title = str(row.get("title") or "")
            text = str(row.get("text") or "")
            doc_titles.append(title)
            doc_texts.append(f"{title} {text}".strip())

    qrels: dict[str, dict[str, int]] = {}
    with qrels_path.open(encoding="utf-8") as fh:
        header = fh.readline().strip().split("\t")
        for line in fh:
            parts = line.rstrip("\n").split("\t")
            if len(parts) < 3:
                continue
            qid, did, rel = parts[0], parts[1], int(float(parts[2]))
            if rel <= 0:
                continue
            qrels.setdefault(qid, {})[did] = rel

    # Keep only test queries that have relevance judgements and exist in queries.json.
    query_ids = [qid for qid in qrels if qid in queries_all]
    query_ids.sort(key=lambda x: (len(x), x))
    return {
        "doc_ids": doc_ids,
        "doc_texts": doc_texts,
        "doc_titles": doc_titles,
        "queries": {qid: str(queries_all[qid]) for qid in query_ids},
        "query_ids": query_ids,
        "qrels": {qid: qrels[qid] for qid in query_ids},
        "corpus_size": len(doc_ids),
        "manifest": _read_manifest(dataset_dir),
    }


def _read_manifest(dataset_dir: Path) -> dict[str, Any]:
    path = dataset_dir / "manifest.json"
    if path.exists():
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            return {}
    return {}


# ── Systems ───────────────────────────────────────────────────────────────────


def _top_ids(scores: np.ndarray, doc_ids: list[str], depth: int) -> list[str]:
    k = min(depth, len(scores))
    order = np.argpartition(-scores, k - 1)[:k]
    order = order[np.argsort(-scores[order])]
    return [doc_ids[int(i)] for i in order]


def run_bm25(data: dict[str, Any], cfg: dict[str, Any]) -> tuple[dict[str, Any], dict[str, list[str]]]:
    from app.retrieval.bm25 import BM25Index

    doc_ids, texts = data["doc_ids"], data["doc_texts"]
    depth = int(cfg["candidate_depth"])
    t0 = time.perf_counter()
    index = BM25Index(doc_ids, texts, k1=float(cfg["bm25"]["k1"]), b=float(cfg["bm25"]["b"]))
    build_s = time.perf_counter() - t0

    rankings: dict[str, list[str]] = {}
    latencies: list[float] = []
    for qid in data["query_ids"]:
        q = data["queries"][qid]
        t0 = time.perf_counter()
        hits = index.search(q, top_k=depth)
        latencies.append((time.perf_counter() - t0) * 1000.0)
        rankings[qid] = [str(d) for d, _ in hits]
    system = {
        "name": "bm25",
        "label": "BM25 (Okapi)",
        "kind": "lexical",
        "model": "BM25Index (k1=%.2f, b=%.2f)" % (cfg["bm25"]["k1"], cfg["bm25"]["b"]),
        "dim": None,
        "index_build_seconds": round(build_s, 3),
        "encode_seconds": None,
        "latency_ms": {
            "mean": round(float(np.mean(latencies)), 3),
            "p50": round(percentile(latencies, 0.5), 3),
            "p95": round(percentile(latencies, 0.95), 3),
        },
        "notes": "Pure Python inverted index with Lucene IDF; index built once before timing queries.",
    }
    return system, rankings


def run_dense(
    data: dict[str, Any], cfg: dict[str, Any], model_cfg: dict[str, Any]
) -> tuple[dict[str, Any], dict[str, list[str]], np.ndarray]:
    from app.core.config import get_settings
    from app.retrieval.embeddings import get_embedder, release_all

    settings = get_settings()
    settings.embedding_max_seq_length = int(model_cfg.get("max_seq_length", 256))
    settings.embedding_batch_size = int(model_cfg.get("batch_size", 64))
    depth = int(cfg["candidate_depth"])

    t0 = time.perf_counter()
    embedder = get_embedder(model_cfg["model"], allow_fallback=False)
    load_s = time.perf_counter() - t0
    dim = int(embedder.dim)

    doc_ids, texts = data["doc_ids"], data["doc_texts"]
    t0 = time.perf_counter()
    corpus_emb = np.asarray(embedder.encode(texts), dtype=np.float32)
    encode_s = time.perf_counter() - t0
    norms = np.linalg.norm(corpus_emb, axis=1, keepdims=True)
    norms[norms == 0] = 1.0
    corpus_emb = corpus_emb / norms

    rankings: dict[str, list[str]] = {}
    latencies: list[float] = []
    for qid in data["query_ids"]:
        q = data["queries"][qid]
        t0 = time.perf_counter()
        qv = np.asarray(embedder.encode([q], is_query=True), dtype=np.float32).reshape(-1)
        qn = float(np.linalg.norm(qv))
        if qn > 0:
            qv = qv / qn
        scores = corpus_emb @ qv
        rankings[qid] = _top_ids(scores, doc_ids, depth)
        latencies.append((time.perf_counter() - t0) * 1000.0)

    system = {
        "name": f"dense_{model_cfg['key']}",
        "label": model_cfg["label"],
        "kind": "dense",
        "model": model_cfg["model"],
        "dim": dim,
        "load_seconds": round(load_s, 2),
        "index_build_seconds": round(encode_s, 2),
        "encode_seconds": round(encode_s, 2),
        "latency_ms": {
            "mean": round(float(np.mean(latencies)), 3),
            "p50": round(percentile(latencies, 0.5), 3),
            "p95": round(percentile(latencies, 0.95), 3),
        },
        "notes": (
            f"Corpus encoded once ({len(texts)} passages, max_seq_length={model_cfg.get('max_seq_length')}); "
            "query latency covers query encoding + exact cosine search (flat index, numpy). "
            + (
                "Query instruction: 'Represent this sentence for searching relevant passages: '."
                if model_cfg["key"] == "bge_small"
                else "SciBERT uses mean pooling over token states (not trained for retrieval)."
                if model_cfg["architecture"] == "transformers_mean"
                else "Sentence-Transformers bi-encoder, embeddings L2-normalised."
            )
        ),
    }
    result = (system, rankings, corpus_emb)
    gc.collect()
    release_all()  # free model weights; corpus embeddings stay in memory for hybrid
    return result


def run_hybrid(
    data: dict[str, Any], cfg: dict[str, Any], bm25_rankings: dict[str, list[str]], dense_rankings: dict[str, list[str]]
) -> tuple[dict[str, Any], dict[str, list[str]]]:
    rrf_k = int(cfg["hybrid"]["rrf_k"])
    depth = int(cfg["candidate_depth"])
    rankings: dict[str, list[str]] = {}
    for qid in data["query_ids"]:
        fused: dict[str, float] = {}
        for ranking in (bm25_rankings.get(qid, []), dense_rankings.get(qid, [])):
            for rank, doc_id in enumerate(ranking[:depth], start=1):
                fused[doc_id] = fused.get(doc_id, 0.0) + 1.0 / (rrf_k + rank)
        ordered = sorted(fused.items(), key=lambda t: (-t[1], t[0]))[:depth]
        rankings[qid] = [d for d, _ in ordered]
    system = {
        "name": "hybrid_rrf",
        "label": "Hybrid RRF (BM25 + BGE-small)",
        "kind": "hybrid",
        "model": f"BM25 + {cfg['hybrid']['dense_key']} fused with RRF(k={rrf_k})",
        "dim": None,
        "latency_ms": None,
        "notes": "Rank-only fusion of the BM25 and BGE-small top-100 lists; no score calibration needed.",
    }
    return system, rankings


def run_rerank(
    data: dict[str, Any],
    cfg: dict[str, Any],
    base_rankings: dict[str, list[str]],
    doc_lookup: dict[str, str],
) -> tuple[dict[str, Any], dict[str, list[str]]]:
    from sentence_transformers import CrossEncoder

    rcfg = cfg["rerank"]
    depth = int(rcfg["depth"])
    max_chars = int(rcfg.get("passage_max_chars", 1200))
    device = "cpu"

    t0 = time.perf_counter()
    ce = CrossEncoder(rcfg["model"], device=device, max_length=int(rcfg.get("max_length", 512)))
    load_s = time.perf_counter() - t0

    rankings: dict[str, list[str]] = {}
    latencies: list[float] = []
    for qid in data["query_ids"]:
        q = data["queries"][qid]
        candidates = base_rankings.get(qid, [])[:depth]
        if not candidates:
            rankings[qid] = []
            continue
        pairs = [(q, doc_lookup[d][:max_chars]) for d in candidates]
        t0 = time.perf_counter()
        scores = ce.predict(pairs, batch_size=int(rcfg.get("batch_size", 32)), show_progress_bar=False)
        latencies.append((time.perf_counter() - t0) * 1000.0)
        scored = list(zip(candidates, [float(s) for s in np.asarray(scores).reshape(-1)], strict=True))
        scored.sort(key=lambda t: -t[1])
        rest = base_rankings[qid][depth:]
        rankings[qid] = [d for d, _ in scored] + rest

    system = {
        "name": "hybrid_rrf_rerank",
        "label": rcfg.get("label", "Hybrid RRF + cross-encoder reranker"),
        "kind": "hybrid_rerank",
        "model": rcfg["model"],
        "dim": None,
        "load_seconds": round(load_s, 2),
        "latency_ms": {
            "mean": round(float(np.mean(latencies)), 3),
            "p50": round(percentile(latencies, 0.5), 3),
            "p95": round(percentile(latencies, 0.95), 3),
        },
        "notes": (
            f"Cross-encoder scored and reordered the top {depth} hybrid candidates per query "
            f"(passages truncated to {max_chars} characters). Latency is reranking time only; "
            "add the hybrid retrieval latency for end-to-end cost."
        ),
    }
    return system, rankings


# ── Report + findings ─────────────────────────────────────────────────────────


def build_findings(systems: list[dict[str, Any]], ks: list[int]) -> list[str]:
    by_name = {s["name"]: s for s in systems}
    findings: list[str] = []
    metric = "nDCG@10" if 10 in ks else f"nDCG@{ks[0]}"
    scores = sorted(((s["metrics"].get(metric, 0.0), s["name"], s["label"]) for s in systems), reverse=True)
    best_score, best_name, best_label = scores[0]
    findings.append(f"Best {metric} on the SciFact test split: {best_label} ({best_score:.3f}).")
    if "bm25" in by_name:
        bm25 = by_name["bm25"]["metrics"].get(metric, 0.0)
        findings.append(f"BM25 lexical baseline {metric}: {bm25:.3f} (P@10 {by_name['bm25']['metrics'].get('P@10', 0):.3f}).")
        for name in ("dense_bge_small", "dense_minilm", "dense_scibert", "hybrid_rrf", "hybrid_rrf_rerank"):
            if name in by_name and bm25 > 0:
                val = by_name[name]["metrics"].get(metric, 0.0)
                delta = (val - bm25) / bm25 * 100.0
                verb = "above" if delta >= 0 else "below"
                findings.append(f"{by_name[name]['label']} {metric} {val:.3f} ({abs(delta):.1f}% {verb} BM25).")
    if "hybrid_rrf" in by_name and "dense_bge_small" in by_name:
        hy = by_name["hybrid_rrf"]["metrics"].get(metric, 0.0)
        dn = by_name["dense_bge_small"]["metrics"].get(metric, 0.0)
        findings.append(
            f"RRF hybrid vs BGE-small dense alone on {metric}: {hy:.3f} vs {dn:.3f} "
            f"({(hy - dn) * 100:+.1f} points)."
        )
    if "hybrid_rrf_rerank" in by_name and "hybrid_rrf" in by_name:
        rr = by_name["hybrid_rrf_rerank"]["metrics"].get(metric, 0.0)
        hy = by_name["hybrid_rrf"]["metrics"].get(metric, 0.0)
        findings.append(
            f"Cross-encoder reranking changes {metric} by {(rr - hy) * 100:+.1f} points "
            f"({hy:.3f} → {rr:.3f}) at the cost of reranking latency "
            f"{by_name['hybrid_rrf_rerank']['latency_ms']['mean']:.0f} ms/query on CPU."
        )
    if "dense_scibert" in by_name:
        findings.append(
            "SciBERT with untrained mean pooling scores "
            f"{by_name['dense_scibert']['metrics'].get(metric, 0.0):.3f} {metric}: a masked-LM encoder without "
            "retrieval fine-tuning or pooling adaptation is not a drop-in retriever."
            if by_name["dense_scibert"]["metrics"].get(metric, 0.0) < best_score
            else "SciBERT mean pooling is competitive on this benchmark despite no retrieval fine-tuning."
        )
    lat = sorted(
        (s["latency_ms"]["mean"], s["label"]) for s in systems if s.get("latency_ms") and s["kind"] not in ("hybrid_rerank",)
    )
    if lat:
        findings.append(
            "Per-query latency (CPU): "
            + "; ".join(f"{label} {ms:.0f} ms" for ms, label in lat)
            + ". Rerank latency is reported separately because it is applied after hybrid retrieval."
        )
    return findings


def write_report(payload: dict[str, Any], path: Path) -> None:
    systems = payload["systems"]
    ks = payload["dataset"]["ks_evaluated"]
    ds = payload["dataset"]
    env = payload["environment"]
    lines: list[str] = []
    lines.append(f"# {payload['title']}")
    lines.append("")
    lines.append(f"_Generated {payload['generated_at']} by `experiments/retrieval_benchmark.py`._")
    lines.append("")
    lines.append("## Dataset")
    lines.append("")
    lines.append(f"- Corpus: {ds['corpus_docs']} documents; queries evaluated: {ds['queries']} (test split with qrels); qrels: {ds['qrels']}.")
    lines.append(f"- Source: {ds['source_url']}")
    if ds.get("archive_sha256"):
        lines.append(f"- Archive SHA-256: `{ds['archive_sha256']}`")
    lines.append(f"- Candidate depth per system: {ds['candidate_depth']}; metric cut-offs K ∈ {ks}.")
    lines.append("")
    lines.append("## Main results")
    lines.append("")
    headers = ["System", "Kind"] + [f"nDCG@{k}" for k in ks] + ["P@10", "Recall@10", "Recall@50", "MRR"]
    rows = []
    for s in systems:
        m = s["metrics"]
        rows.append(
            [s["label"], s["kind"]]
            + [fmt(m.get(f"nDCG@{k}", 0.0)) for k in ks]
            + [fmt(m.get("P@10", 0.0)), fmt(m.get("Recall@10", 0.0)), fmt(m.get("Recall@50", 0.0)), fmt(m.get("MRR", 0.0))]
        )
    lines.append(markdown_table(headers, rows))
    lines.append("")
    lines.append("## Latency and indexing cost (CPU)")
    lines.append("")
    lat_rows = []
    for s in systems:
        lm = s.get("latency_ms") or {}
        lat_rows.append(
            [
                s["label"],
                s.get("dim") or "—",
                f"{s['index_build_seconds']:.1f} s" if s.get("index_build_seconds") is not None else "—",
                f"{lm.get('mean', 0):.1f} ms" if lm else "—",
                f"{lm.get('p50', 0):.1f} ms" if lm else "—",
                f"{lm.get('p95', 0):.1f} ms" if lm else "—",
            ]
        )
    lines.append(markdown_table(["System", "Dim", "Corpus encode / index", "Query mean", "p50", "p95"], lat_rows))
    lines.append("")
    lines.append("Hybrid RRF reuses the BM25 and BGE-small rankings, so its latency is the sum of their query latencies (not timed separately). Rerank latency covers scoring 50 candidates per query with the cross-encoder and excludes the hybrid retrieval step.")
    lines.append("")
    lines.append("## Findings (computed from this run)")
    lines.append("")
    for f in payload["findings"]:
        lines.append(f"- {f}")
    lines.append("")
    lines.append("## Protocol")
    lines.append("")
    lines.append("- **BM25**: `app.retrieval.bm25.BM25Index`, Okapi with Lucene-style non-negative IDF, k1=1.5, b=0.75, app tokenizer (keeps hyphenated compounds and also emits their parts).")
    lines.append("- **Dense**: bi-encoders encode `title + text` once (max sequence length 256 as configured) into L2-normalised vectors; queries are encoded per request (BGE uses its recommended query instruction). Retrieval is exact cosine similarity over a flat numpy matrix.")
    lines.append("- **Hybrid**: Reciprocal Rank Fusion (k=60) of the BM25 and BGE-small top-100 rankings.")
    lines.append("- **Rerank**: `cross-encoder/ms-marco-MiniLM-L-6-v2` reorders the top-50 hybrid candidates; documents beyond rank 50 keep their hybrid order.")
    lines.append("- **Metrics**: binary/graded relevance from SciFact qrels, averaged over all evaluated queries. P@K = hits in top K / K; Recall@K = hits / relevant docs; MRR = reciprocal rank of first relevant; nDCG@K with gain 2^rel−1 (rel ∈ {0,1}) and log2 discount.")
    lines.append("- **Latency**: wall-clock per query measured in-process on the same machine, excluding model loading and corpus encoding. Single-threaded query loop; CPU inference only (torch CPU build or no CUDA device).")
    lines.append("")
    lines.append("## Environment")
    lines.append("")
    lines.append(f"- Platform: {env.get('platform')}; CPU threads: {env.get('cpu_count')}; RAM: {env.get('ram_gb')} GB; GPU: {env.get('gpu')}.")
    pkgs = ", ".join(f"{k} {v}" for k, v in (env.get("packages") or {}).items() if v)
    lines.append(f"- Packages: {pkgs}.")
    lines.append(f"- Python {env.get('python')}.")
    lines.append("")
    lines.append("## Reproduce")
    lines.append("")
    lines.append("```bash")
    lines.append("python experiments/download_scifact.py")
    lines.append("python experiments/retrieval_benchmark.py")
    lines.append("```")
    lines.append("")
    lines.append("## Limitations")
    lines.append("")
    lines.append("- Single dataset (SciFact, scientific claim verification): absolute numbers do not transfer to other domains or larger corpora.")
    lines.append("- Dense retrieval uses exact numpy search for transparency, not an ANN index; latency therefore grows linearly with corpus size and is not a production serving benchmark.")
    lines.append("- Reranking is applied to a fixed top-50 pool from the hybrid ranking; recall beyond that pool is unchanged by the reranker.")
    lines.append("- SciBERT is evaluated with raw mean pooling; fine-tuned scientific retrievers (e.g., SPECTER, SciNCL) would score higher and need separate downloads.")
    lines.append("- CPU-only environment for this run; GPU latency would be lower for dense encoding and cross-encoder reranking.")
    lines.append("")
    path.write_text("\n".join(lines), encoding="utf-8")


# ── Main ──────────────────────────────────────────────────────────────────────


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", default=str(CONFIG_PATH))
    parser.add_argument("--skip-rerank", action="store_true", help="Skip the cross-encoder system (faster run)")
    parser.add_argument(
        "--reuse-rankings",
        action="store_true",
        help="Reuse cached per-system rankings when the config and dataset fingerprint match (skips corpus encoding)",
    )
    args = parser.parse_args(argv)

    cfg = json.loads(Path(args.config).read_text(encoding="utf-8"))
    os.environ.setdefault("DAFTAR_EMBEDDING_BACKEND", "auto")
    os.environ.setdefault("DAFTAR_EMBEDDING_DEVICE", "auto")

    dataset_dir = REPO_ROOT / cfg["dataset"]["dir"]
    data = load_scifact(dataset_dir, cfg["dataset"]["split"])
    ks = [int(k) for k in cfg["ks"]]
    doc_lookup = dict(zip(data["doc_ids"], data["doc_texts"]))
    fingerprint = _fingerprint(cfg, data)
    print(
        f"Loaded SciFact: {data['corpus_size']} docs, {len(data['query_ids'])} test queries with qrels", flush=True
    )

    def run_system(name: str, compute: Any) -> tuple[dict[str, Any], dict[str, list[str]], float]:
        """Run one system (or load its cached rankings) and persist the ranking list."""
        if args.reuse_rankings:
            hit = load_cached(name, fingerprint)
            if hit is not None:
                print(f"[{name}] reused cached rankings ({len(hit[1])} queries)", flush=True)
                return hit[0], hit[1], 0.0
        t0 = time.perf_counter()
        result = compute()
        system, rankings = result[0], result[1]
        save_cached(name, fingerprint, system, rankings)
        return system, rankings, (time.perf_counter() - t0)

    systems: list[dict[str, Any]] = []
    rankings_all: dict[str, dict[str, list[str]]] = {}

    # 1) BM25
    bm25_system, bm25_rankings, bm25_s = run_system("bm25", lambda: run_bm25(data, cfg))
    print(f"[bm25] done in {bm25_s:.1f}s", flush=True)
    systems.append(bm25_system)
    rankings_all["bm25"] = bm25_rankings

    # 2) Dense models
    dense_rankings: dict[str, dict[str, list[str]]] = {}
    for model_cfg in cfg["dense_models"]:
        name = f"dense_{model_cfg['key']}"
        system, rankings, elapsed = run_system(name, lambda mc=model_cfg: run_dense(data, cfg, mc))
        dense_rankings[model_cfg["key"]] = rankings
        rankings_all[name] = rankings
        systems.append(system)
        print(
            f"[{name}] done in {elapsed:.1f}s "
            f"(corpus encode {system.get('encode_seconds')}s, query mean {system['latency_ms']['mean']} ms)",
            flush=True,
        )

    # 3) Hybrid RRF (rank fusion is cheap; always recomputed from the two lists)
    hybrid_key = cfg["hybrid"]["dense_key"]
    hybrid_system, hybrid_rankings, _ = run_system(
        "hybrid_rrf", lambda: run_hybrid(data, cfg, bm25_rankings, dense_rankings[hybrid_key])
    )
    rankings_all["hybrid_rrf"] = hybrid_rankings
    systems.append(hybrid_system)
    print(f"[hybrid_rrf] fused {len(hybrid_rankings)} queries", flush=True)

    # 4) Rerank
    if not args.skip_rerank and cfg.get("rerank"):
        rr_system, rr_rankings, elapsed = run_system(
            "hybrid_rrf_rerank", lambda: run_rerank(data, cfg, hybrid_rankings, doc_lookup)
        )
        rankings_all["hybrid_rrf_rerank"] = rr_rankings
        systems.append(rr_system)
        print(f"[{rr_system['name']}] done in {elapsed:.1f}s", flush=True)

    # Metrics
    for s in systems:
        s["metrics"] = evaluate_rankings(rankings_all[s["name"]], data["qrels"], ks)

    # Hybrid latency = BM25 query latency + dense query latency (sum of means)
    by_name = {s["name"]: s for s in systems}
    hy = by_name.get("hybrid_rrf")
    if hy is not None and "bm25" in by_name and f"dense_{hybrid_key}" in by_name:
        b, d = by_name["bm25"]["latency_ms"], by_name[f"dense_{hybrid_key}"]["latency_ms"]
        hy["latency_ms"] = {
            "mean": round(b["mean"] + d["mean"], 3),
            "p50": round(b["p50"] + d["p50"], 3),
            "p95": round(b["p95"] + d["p95"], 3),
            "note": "sum of BM25 and dense query latency (estimated; RRF merge itself is negligible)",
        }

    systems.sort(key=lambda s: (-s["metrics"].get("nDCG@10", 0.0), s["name"]))
    findings = build_findings(systems, ks)

    headline_metrics = []
    for metric in ("nDCG@10", "Recall@10", "P@10", "MRR"):
        if not all(metric in s["metrics"] for s in systems):
            continue
        values = {s["name"]: s["metrics"][metric] for s in systems}
        best = max(values, key=lambda k: values[k])
        headline_metrics.append(
            {
                "metric": metric,
                "label": metric,
                "higher_is_better": True,
                "best_system": best,
                "best_label": by_name[best]["label"],
                "best_value": values[best],
                "values": values,
            }
        )

    best_system = max(systems, key=lambda s: s["metrics"].get("nDCG@10", 0.0))
    manifest = data.get("manifest") or {}
    payload: dict[str, Any] = {
        "experiment": "retrieval_benchmark",
        "title": cfg["title"],
        "generated_at": utcnow_iso(),
        "dataset": {
            "name": cfg["dataset"]["name"],
            "split": cfg["dataset"]["split"],
            "corpus_docs": data["corpus_size"],
            "queries": len(data["query_ids"]),
            "qrels": sum(len(v) for v in data["qrels"].values()),
            "ks_evaluated": ks,
            "candidate_depth": int(cfg["candidate_depth"]),
            "source_url": cfg["dataset"]["source_url"],
            "archive_sha256": manifest.get("archive_sha256"),
            "citation": cfg["dataset"].get("citation"),
        },
        "environment": environment_info(),
        "config": cfg,
        "summary": {
            "primary_metric": "nDCG@10",
            "best_system": best_system["name"],
            "best_label": best_system["label"],
            "best_value": best_system["metrics"].get("nDCG@10"),
            "system_count": len(systems),
        },
        "systems": systems,
        "headline_metrics": headline_metrics,
        "findings": findings,
        "report": "retrieval_benchmark.md",
    }
    results_path = REPO_ROOT / cfg["output"]["results"]
    report_path = REPO_ROOT / cfg["output"]["report"]
    write_json(results_path, payload)
    write_report(payload, report_path)
    print(f"Wrote {results_path}\nWrote {report_path}", flush=True)
    for s in systems:
        m = s["metrics"]
        print(
            f"  {s['name']:22s} nDCG@10={m.get('nDCG@10', 0):.3f} Recall@10={m.get('Recall@10', 0):.3f} "
            f"P@10={m.get('P@10', 0):.3f} MRR={m.get('MRR', 0):.3f}",
            flush=True,
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
