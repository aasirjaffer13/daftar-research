"""Shared helpers for DAFTAR's reproducible experiments.

Scripts in this folder are intentionally standalone (``python experiments/<name>.py``)
and add ``backend/`` to sys.path so they measure the exact same retrieval,
embedding and extraction code that the application uses.
"""

from __future__ import annotations

import datetime as dt
import importlib.metadata as importlib_metadata
import json
import os
import platform
import sys
import time
from pathlib import Path
from typing import Any, Callable, Iterable

REPO_ROOT = Path(__file__).resolve().parents[1]
BACKEND_DIR = REPO_ROOT / "backend"
DATASETS_DIR = REPO_ROOT / "experiments" / "datasets"
RESULTS_DIR = REPO_ROOT / "experiments" / "results"
REPORTS_DIR = REPO_ROOT / "experiments" / "reports"
CONFIGS_DIR = REPO_ROOT / "experiments" / "configs"

if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

for _d in (DATASETS_DIR, RESULTS_DIR, REPORTS_DIR):
    _d.mkdir(parents=True, exist_ok=True)


def utcnow_iso() -> str:
    return dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat()


def package_version(name: str) -> str | None:
    try:
        return importlib_metadata.version(name)
    except Exception:
        return None


def total_ram_gb() -> float | None:
    try:
        import psutil  # optional

        return round(psutil.virtual_memory().total / (1024**3), 1)
    except Exception:
        pass
    try:
        if os.name == "nt":
            import ctypes

            class MEMORYSTATUSEX(ctypes.Structure):
                _fields_ = [
                    ("dwLength", ctypes.c_ulong),
                    ("dwMemoryLoad", ctypes.c_ulong),
                    ("ullTotalPhys", ctypes.c_ulonglong),
                    ("ullAvailPhys", ctypes.c_ulonglong),
                    ("ullTotalPageFile", ctypes.c_ulonglong),
                    ("ullAvailPageFile", ctypes.c_ulonglong),
                    ("ullTotalVirtual", ctypes.c_ulonglong),
                    ("ullAvailVirtual", ctypes.c_ulonglong),
                    ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
                ]

            stat = MEMORYSTATUSEX()
            stat.dwLength = ctypes.sizeof(MEMORYSTATUSEX)
            if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(stat)):
                return round(stat.ullTotalPhys / (1024**3), 1)
    except Exception:
        pass
    return None


def environment_info() -> dict[str, Any]:
    """Hardware + software metadata recorded with every experiment result."""
    gpu: dict[str, Any] | None = None
    torch_version = package_version("torch")
    try:
        import torch

        cuda = bool(torch.cuda.is_available())
        if cuda:
            props = torch.cuda.get_device_properties(0)
            gpu = {"name": props.name, "vram_gb": round(props.total_memory / (1024**3), 1), "cuda": torch.version.cuda}
        else:
            gpu = {"name": None, "vram_gb": 0.0, "cuda": None, "note": "torch build has no usable CUDA device"}
    except Exception:
        cuda = False
    return {
        "platform": platform.platform(),
        "processor": platform.processor() or platform.machine(),
        "cpu_count": os.cpu_count(),
        "ram_gb": total_ram_gb(),
        "gpu": gpu,
        "python": sys.version.split()[0],
        "packages": {
            "torch": torch_version,
            "transformers": package_version("transformers"),
            "sentence-transformers": package_version("sentence-transformers"),
            "numpy": package_version("numpy"),
            "rank-bm25": package_version("rank-bm25"),
            "PyMuPDF": package_version("PyMuPDF"),
            "scikit-learn": package_version("scikit-learn"),
            "networkx": package_version("networkx"),
        },
        "device_used": "cpu" if not cuda else "cuda",
    }


def write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def percentile(values: Iterable[float], pct: float) -> float:
    vals = sorted(float(v) for v in values)
    if not vals:
        return 0.0
    if len(vals) == 1:
        return vals[0]
    rank = (len(vals) - 1) * pct
    low = int(rank)
    high = min(low + 1, len(vals) - 1)
    frac = rank - low
    return vals[low] * (1 - frac) + vals[high] * frac


def timed(fn: Callable[[], Any]) -> tuple[Any, float]:
    t0 = time.perf_counter()
    out = fn()
    return out, (time.perf_counter() - t0) * 1000.0


# ── IR metrics (binary or graded relevance) ───────────────────────────────────

import math


def precision_at_k(ranked_ids: list[str], rel: dict[str, int], k: int) -> float:
    hits = sum(1 for d in ranked_ids[:k] if rel.get(d, 0) > 0)
    return hits / k if k > 0 else 0.0


def recall_at_k(ranked_ids: list[str], rel: dict[str, int], k: int) -> float:
    total_rel = sum(1 for v in rel.values() if v > 0)
    if total_rel == 0:
        return 0.0
    hits = sum(1 for d in ranked_ids[:k] if rel.get(d, 0) > 0)
    return hits / total_rel


def mrr_at_k(ranked_ids: list[str], rel: dict[str, int], k: int) -> float:
    for rank, doc_id in enumerate(ranked_ids[:k], start=1):
        if rel.get(doc_id, 0) > 0:
            return 1.0 / rank
    return 0.0


def ndcg_at_k(ranked_ids: list[str], rel: dict[str, int], k: int) -> float:
    dcg = 0.0
    for rank, doc_id in enumerate(ranked_ids[:k], start=1):
        gain = rel.get(doc_id, 0)
        if gain > 0:
            dcg += gain / math.log2(rank + 1)
    ideal = sorted((v for v in rel.values() if v > 0), reverse=True)[:k]
    idcg = sum(g / math.log2(rank + 1) for rank, g in enumerate(ideal, start=1))
    return dcg / idcg if idcg > 0 else 0.0


def evaluate_rankings(
    rankings: dict[str, list[str]],
    qrels: dict[str, dict[str, int]],
    ks: list[int],
) -> dict[str, float]:
    """Mean metrics across the queries that have at least one relevant document."""
    query_ids = [q for q in rankings if q in qrels and any(v > 0 for v in qrels[q].values())]
    metrics: dict[str, float] = {}
    if not query_ids:
        return metrics
    for k in ks:
        metrics[f"P@{k}"] = round(sum(precision_at_k(rankings[q], qrels[q], k) for q in query_ids) / len(query_ids), 4)
        metrics[f"Recall@{k}"] = round(sum(recall_at_k(rankings[q], qrels[q], k) for q in query_ids) / len(query_ids), 4)
        metrics[f"nDCG@{k}"] = round(sum(ndcg_at_k(rankings[q], qrels[q], k) for q in query_ids) / len(query_ids), 4)
    metrics["MRR"] = round(sum(mrr_at_k(rankings[q], qrels[q], 1000) for q in query_ids) / len(query_ids), 4)
    return metrics


def markdown_table(headers: list[str], rows: list[list[Any]]) -> str:
    out = ["| " + " | ".join(str(h) for h in headers) + " |", "| " + " | ".join("---" for _ in headers) + " |"]
    for row in rows:
        out.append("| " + " | ".join(str(c) for c in row) + " |")
    return "\n".join(out)


def fmt(value: Any, digits: int = 3) -> str:
    if isinstance(value, float):
        return f"{value:.{digits}f}"
    return str(value)
