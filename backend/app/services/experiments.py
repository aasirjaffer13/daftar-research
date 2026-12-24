"""Read experiment result artefacts produced by ``experiments/`` scripts."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from app.core.config import get_settings
from app.core.errors import NotFoundError
from app.core.logging import get_logger

logger = get_logger(__name__)

_SAFE_NAME = set("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-_")


def _results_dir() -> Path:
    return Path(get_settings().experiments_dir) / "results"


def _reports_dir() -> Path:
    return Path(get_settings().experiments_dir) / "reports"


def _safe_stem(name: str) -> str:
    if not name or any(c not in _SAFE_NAME for c in name):
        raise NotFoundError(f"Experiment '{name}' was not found.")
    return name


def _load(path: Path) -> dict[str, Any] | None:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:  # pragma: no cover - corrupt artefact
        logger.warning("Could not read experiment artefact %s: %s", path, exc)
        return None
    return data if isinstance(data, dict) else None


def _summarize(data: dict[str, Any], stem: str) -> dict[str, Any]:
    systems = data.get("systems") or data.get("models") or []
    system_summaries = []
    if isinstance(systems, list):
        for s in systems:
            if not isinstance(s, dict):
                continue
            metrics = s.get("metrics") or {}
            system_summaries.append(
                {
                    "name": s.get("name") or s.get("model") or "system",
                    "label": s.get("label") or s.get("name") or s.get("model") or "system",
                    "kind": s.get("kind") or data.get("experiment", "experiment"),
                    "metrics": metrics if isinstance(metrics, dict) else {},
                    "notes": s.get("notes"),
                    "dim": s.get("dim"),
                }
            )
    return {
        "name": data.get("experiment") or stem,
        "stem": stem,
        "title": data.get("title") or data.get("experiment") or stem,
        "generated_at": data.get("generated_at"),
        "dataset": data.get("dataset") or {},
        "environment": data.get("environment") or {},
        "summary": data.get("summary") or {},
        "system_count": len(system_summaries),
        "systems": system_summaries,
        "headline_metrics": data.get("headline_metrics") or [],
        "findings": data.get("findings") or [],
        "report_available": bool(data.get("report") and (_reports_dir() / str(data["report"])).exists()),
    }


def list_experiments() -> dict[str, Any]:
    directory = _results_dir()
    if not directory.exists():
        return {"experiments": [], "notes": ["No experiment results yet. Run the scripts in experiments/ to populate this dashboard."]}
    items: list[dict[str, Any]] = []
    for path in sorted(directory.glob("*.json")):
        data = _load(path)
        if data is None:
            continue
        items.append(_summarize(data, path.stem))
    items.sort(key=lambda r: (str(r.get("generated_at") or ""), r["stem"]), reverse=True)
    return {
        "experiments": items,
        "notes": [] if items else ["No experiment results yet. Run the scripts in experiments/ to populate this dashboard."],
    }


def get_experiment(name: str) -> dict[str, Any]:
    stem = _safe_stem(name)
    path = _results_dir() / f"{stem}.json"
    data = _load(path) if path.exists() else None
    if data is None:
        # also allow lookup by experiment identifier
        for candidate in _results_dir().glob("*.json") if _results_dir().exists() else []:
            loaded = _load(candidate)
            if loaded and loaded.get("experiment") == name:
                data, path = loaded, candidate
                break
    if data is None:
        raise NotFoundError(f"Experiment '{name}' was not found.")
    summary = _summarize(data, path.stem)
    report_path = None
    report_name = data.get("report")
    if report_name:
        candidate = (_reports_dir() / str(report_name)).resolve()
        try:
            candidate.relative_to(_reports_dir().resolve())
            if candidate.exists():
                report_path = candidate
        except ValueError:
            report_path = None
    report_md = report_path.read_text(encoding="utf-8") if report_path else None
    return {"summary": summary, "data": data, "report_markdown": report_md}
