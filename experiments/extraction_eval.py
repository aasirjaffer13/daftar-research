"""Reproducible extraction evaluation for DAFTAR's lexicon-based extractors.

Two evaluations, both measured at run time against public/hand-labelled gold:

A. **Entity extraction vs SciERC test NER** (Luan et al., NAACL 2019).
   DAFTAR's `find_methods` / `find_datasets` / `find_metrics` are run on all 551
   SciERC test sentences and matched against gold Method / Material / Metric
   mentions (character-overlap matching after normalisation). Micro P/R/F1 per
   field.

B. **Limitation-sentence detection vs a hand-labelled gold set** built from real
   arXiv papers imported into a DAFTAR library (`experiments/gold/limitations.jsonl`).
   The detector under test is exactly the app's limitation selector from
   `app.extraction.paper_analysis` (cue score + section prior + threshold,
   future-work sections excluded by design).

Usage:
    python experiments/download_scierc.py
    python experiments/extraction_eval.py
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import time
from collections import Counter
from pathlib import Path
from typing import Any

from common import (
    CONFIGS_DIR,
    DATASETS_DIR,
    REPO_ROOT,
    environment_info,
    fmt,
    markdown_table,
    percentile,
    utcnow_iso,
    write_json,
)

CONFIG_PATH = CONFIGS_DIR / "extraction_eval.json"
SCIERC_DIR = REPO_ROOT / "datasets" / "raw" / "scierc"
GOLD_PATH = REPO_ROOT / "experiments" / "gold" / "limitations.jsonl"
RESULTS_PATH = REPO_ROOT / "experiments" / "results" / "extraction_eval.json"
REPORT_PATH = REPO_ROOT / "experiments" / "reports" / "extraction_eval.md"


# ── Text normalisation + mention matching ─────────────────────────────────────


def normalise(text: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9]+", " ", text.lower())).strip()


def _mention_match(pred: str, gold: str) -> bool:
    """Exact or containment match on normalised strings (min length guard 4)."""
    if pred == gold:
        return True
    if len(pred) >= 4 and pred in gold:
        return True
    if len(gold) >= 4 and gold in pred:
        return True
    return False


def score_predictions(
    predictions: list[str], gold: list[str]
) -> tuple[int, int, int, list[str], list[str]]:
    """Greedy one-to-one matching. Returns (tp, fp, fn, missed_gold, spurious)."""
    pred_norm = list(dict.fromkeys(normalise(p) for p in predictions if normalise(p)))
    gold_norm = list(dict.fromkeys(normalise(g) for g in gold if normalise(g)))
    matched_gold: set[int] = set()
    tp = 0
    spurious: list[str] = []
    for p in pred_norm:
        hit = None
        for i, g in enumerate(gold_norm):
            if i in matched_gold:
                continue
            if _mention_match(p, g):
                hit = i
                break
        if hit is None:
            spurious.append(p)
        else:
            matched_gold.add(hit)
            tp += 1
    missed = [g for i, g in enumerate(gold_norm) if i not in matched_gold]
    fp = len(pred_norm) - tp
    fn = len(gold_norm) - tp
    return tp, fp, fn, missed, spurious


def prf(tp: int, fp: int, fn: int) -> dict[str, float]:
    precision = tp / (tp + fp) if (tp + fp) else 0.0
    recall = tp / (tp + fn) if (tp + fn) else 0.0
    f1 = 2 * precision * recall / (precision + recall) if (precision + recall) else 0.0
    return {
        "precision": round(precision, 4),
        "recall": round(recall, 4),
        "f1": round(f1, 4),
        "tp": tp,
        "fp": fp,
        "fn": fn,
    }


def wilson_interval(successes: int, total: int, z: float = 1.96) -> list[float]:
    """95% Wilson score interval for a binomial proportion."""
    if total == 0:
        return [0.0, 0.0]
    p = successes / total
    denom = 1 + z * z / total
    centre = (p + z * z / (2 * total)) / denom
    half = z * ((p * (1 - p) / total + z * z / (4 * total * total)) ** 0.5) / denom
    return [round(max(0.0, centre - half), 4), round(min(1.0, centre + half), 4)]


# ── Part A: SciERC ────────────────────────────────────────────────────────────


def _doc_year(doc_key: str) -> int | None:
    """Heuristic ACL-Anthology year from keys like P16-1063 / W15-0101 / X96-1059."""
    m = re.match(r"^[A-Z](\d{2})-", doc_key)
    if not m:
        return None
    yy = int(m.group(1))
    return 2000 + yy if yy <= 26 else 1900 + yy


def run_scierc(cfg: dict[str, Any]) -> dict[str, Any]:
    from app.extraction.lexicon import (
        DATASET_PATTERNS,
        METHOD_PATTERNS,
        METRIC_PATTERNS,
        find_datasets,
        find_methods,
        find_metrics,
    )

    path = SCIERC_DIR / "test.jsonl"
    if not path.exists():
        raise FileNotFoundError(f"Missing {path}. Run `python experiments/download_scierc.py` first.")
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]

    field_specs = [
        ("methods", "Method", find_methods, len(METHOD_PATTERNS)),
        ("datasets", "Material", find_datasets, len(DATASET_PATTERNS)),
        ("metrics", "Metric", find_metrics, len(METRIC_PATTERNS)),
    ]
    totals = {name: {"tp": 0, "fp": 0, "fn": 0} for name, _, _, _ in field_specs}
    latencies: list[float] = []
    missed_by_field: dict[str, Counter[str]] = {name: Counter() for name, _, _, _ in field_specs}
    spurious_by_field: dict[str, Counter[str]] = {name: Counter() for name, _, _, _ in field_specs}
    sentences_with_pred = Counter()
    years: list[int] = []
    era_buckets = {"pre_2017": 0, "2017_or_later": 0, "unknown": 0}

    for row in rows:
        text = row["text"]
        gold_by_type: dict[str, list[str]] = {}
        for m in row["mentions"]:
            gold_by_type.setdefault(m["type"], []).append(m["text"])
        year = _doc_year(row["doc_key"])
        if year is None:
            era_buckets["unknown"] += 1
        else:
            years.append(year)
            era_buckets["pre_2017" if year < 2017 else "2017_or_later"] += 1

        t0 = time.perf_counter()
        preds = {name: finder(text) for name, _, finder, _ in field_specs}
        latencies.append((time.perf_counter() - t0) * 1000.0)

        for name, gold_type, _, _ in field_specs:
            tp, fp, fn, missed, spurious = score_predictions(preds[name], gold_by_type.get(gold_type, []))
            totals[name]["tp"] += tp
            totals[name]["fp"] += fp
            totals[name]["fn"] += fn
            missed_by_field[name].update(missed)
            spurious_by_field[name].update(spurious)
            if preds[name]:
                sentences_with_pred[name] += 1

    systems = []
    for name, gold_type, _, catalog_size in field_specs:
        t = totals[name]
        metrics = prf(t["tp"], t["fp"], t["fn"])
        metrics["sentences_with_prediction"] = sentences_with_pred[name]
        metrics["sentences_total"] = len(rows)
        systems.append(
            {
                "name": f"ner_{name}",
                "label": f"Extract {name} (lexicon) vs SciERC {gold_type}",
                "kind": "extraction",
                "model": f"app.extraction.lexicon.{name if name != 'datasets' else 'datasets'} (catalog size {catalog_size})",
                "dim": None,
                "metrics": metrics,
                "notes": (
                    f"Closed catalog + cue patterns matched against {gold_type} gold mentions on all "
                    f"{len(rows)} SciERC test sentences. Matching is normalised string containment "
                    "(min 4 chars), one-to-one greedy. Recall is bounded by catalog coverage."
                ),
            }
        )

    overall = prf(
        sum(t["tp"] for t in totals.values()),
        sum(t["fp"] for t in totals.values()),
        sum(t["fn"] for t in totals.values()),
    )
    overall["sentences_total"] = len(rows)
    systems.append(
        {
            "name": "ner_all",
            "label": "All three fields combined",
            "kind": "extraction",
            "model": "methods + datasets + metrics lexicons",
            "dim": None,
            "metrics": overall,
            "notes": "Micro-aggregated over the three evaluated fields.",
        }
    )

    lat_ms = {
        "mean": round(float(sum(latencies) / max(1, len(latencies))), 4),
        "p50": round(percentile(latencies, 0.5), 4),
        "p95": round(percentile(latencies, 0.95), 4),
    }
    detail = {
        "missed_gold": {k: dict(v.most_common(12)) for k, v in missed_by_field.items()},
        "spurious_predictions": {k: dict(v.most_common(12)) for k, v in spurious_by_field.items()},
        "doc_year_estimates": {
            "evaluated_sentences": len(rows),
            "with_year_hint": len(years),
            "min": min(years) if years else None,
            "max": max(years) if years else None,
            "median": sorted(years)[len(years) // 2] if years else None,
            "share_pre_2017": round(era_buckets["pre_2017"] / max(1, len(rows)), 3),
            "buckets": era_buckets,
        },
        "latency_ms_per_sentence": lat_ms,
        "catalog_sizes": {name: catalog for name, _, _, catalog in field_specs},
    }
    return {"systems": systems, "detail": detail, "sentences": len(rows)}


# ── Part B: limitation gold set ───────────────────────────────────────────────


def run_limitations(cfg: dict[str, Any]) -> dict[str, Any]:
    """Evaluate two detectors on the same gold set.

    * ``baseline``: the limitation cue list exactly as shipped before this
      evaluation (frozen in the config file so the comparison stays reproducible).
    * ``improved``: the app's current cue list (extended after error analysis on
      this same gold set - in-sample, therefore an optimistic estimate).
    """
    from app.extraction.lexicon import FIELD_CUES, SECTION_PRIORS
    from app.extraction.paper_analysis import MIN_SCORE, MIN_SCORE_BY_FIELD, _best_cue

    if not GOLD_PATH.exists():
        raise FileNotFoundError(f"Missing {GOLD_PATH}.")
    rows = [json.loads(line) for line in GOLD_PATH.read_text(encoding="utf-8").splitlines() if line.strip()]

    threshold = MIN_SCORE_BY_FIELD.get("limitations", MIN_SCORE)
    priors = SECTION_PRIORS.get("limitations", {})
    baseline_cues = [(c, float(w)) for c, w in cfg["baseline_limitation_cues"]]

    def make_detector(cues: list[tuple[str, float]]):
        def detect(text: str, section_kind: str) -> tuple[bool, float, str | None]:
            """Replicates the app's limitations-field selection rule exactly."""
            if section_kind == "future_work":
                return False, 0.0, None
            cue_score, phrase = _best_cue(text.lower(), cues)
            prior = priors.get(section_kind, 0.0)
            score = min(0.98, cue_score + prior)
            return bool(cue_score > 0 and score >= threshold), score, phrase

        return detect

    def evaluate(detect: Any) -> dict[str, Any]:
        tp = fp = fn = tn = 0
        fn_rows: list[dict[str, Any]] = []
        fp_rows: list[dict[str, Any]] = []
        artifacts = 0
        artifacts_flagged = 0
        gold_in_future_work = 0
        detected_in_future_work = 0
        cue_counts: Counter[str] = Counter()

        for row in rows:
            predicted, score, phrase = detect(row["text"], row["kind"])
            if row["label"] == "excluded_artifact":
                # Parser artifacts are not sentences; they are excluded from scoring
                # but tracked so the report can show how often they would be flagged.
                artifacts += 1
                if predicted:
                    artifacts_flagged += 1
                continue
            gold = row["label"] == "limitation"
            if gold and row["kind"] == "future_work":
                gold_in_future_work += 1
                if predicted:
                    detected_in_future_work += 1
            if gold and predicted:
                tp += 1
                if phrase:
                    cue_counts[phrase] += 1
            elif gold and not predicted:
                fn += 1
                fn_rows.append({"cid": row["cid"], "kind": row["kind"], "text": row["text"][:170]})
            elif not gold and predicted:
                fp += 1
                fp_rows.append({"cid": row["cid"], "kind": row["kind"], "cue": phrase, "text": row["text"][:170]})
            else:
                tn += 1

        metrics = prf(tp, fp, fn)
        metrics["true_negatives"] = tn
        metrics["threshold"] = threshold
        metrics["gold_limitations_total"] = sum(1 for r in rows if r["label"] == "limitation")
        metrics["gold_limitations_in_future_work_sections"] = gold_in_future_work
        metrics["sampled_sentences"] = len(rows)
        metrics["artifacts_excluded"] = artifacts
        metrics["artifacts_flagged_by_detector"] = artifacts_flagged
        metrics["scorable_sentences"] = tp + fp + fn + tn
        metrics["future_work_by_design_note"] = (
            "Sentences in future-work sections are excluded from the limitations field by design "
            "(they are classified as future work); gold limitations there cannot be detected."
        )
        metrics["precision_ci95"] = wilson_interval(tp, tp + fp)
        metrics["recall_ci95"] = wilson_interval(tp, tp + fn)
        return {
            "metrics": metrics,
            "fn_rows": fn_rows,
            "fp_rows": fp_rows,
            "cue_counts": dict(cue_counts.most_common()),
        }

    return {
        "baseline": evaluate(make_detector(baseline_cues)),
        "improved": evaluate(make_detector(list(FIELD_CUES["limitations"]))),
        "rows": len(rows),
        "baseline_cue_count": len(baseline_cues),
        "improved_cue_count": len(FIELD_CUES["limitations"]),
    }


# ── Report ────────────────────────────────────────────────────────────────────


def build_findings(scierc: dict[str, Any], limits: dict[str, Any]) -> list[str]:
    findings: list[str] = []
    by_name = {s["name"]: s for s in scierc["systems"]}
    for name in ("ner_methods", "ner_datasets", "ner_metrics"):
        m = by_name[name]["metrics"]
        findings.append(
            f"{by_name[name]['label']}: precision {m['precision']:.3f}, recall {m['recall']:.3f}, "
            f"F1 {m['f1']:.3f} (TP {m['tp']}, FP {m['fp']}, FN {m['fn']})."
        )
    overall = by_name["ner_all"]["metrics"]
    findings.append(
        f"Combined micro F1 across the three fields: {overall['f1']:.3f} "
        f"(precision {overall['precision']:.3f}, recall {overall['recall']:.3f})."
    )
    era = scierc["detail"]["doc_year_estimates"]
    findings.append(
        f"SciERC test corpus era (estimated from ACL Anthology keys): median year {era['median']}, "
        f"{era['share_pre_2017']:.0%} of sentences from pre-2017 papers — most predate the "
        "modern pretrained-model catalog, which caps recall for methods/metrics."
    )
    lm = scierc["detail"]["latency_ms_per_sentence"]
    findings.append(
        f"Lexicon extraction latency: {lm['mean']:.2f} ms/sentence mean, {lm['p95']:.2f} ms p95 (CPU, single thread)."
    )
    lm_b = limits["baseline"]["metrics"]
    lm_i = limits["improved"]["metrics"]
    findings.append(
        f"Limitation-sentence detector (baseline cue list, {limits['baseline_cue_count']} cues): "
        f"precision {lm_b['precision']:.3f}, recall {lm_b['recall']:.3f}, F1 {lm_b['f1']:.3f} "
        f"(TP {lm_b['tp']}, FP {lm_b['fp']}, FN {lm_b['fn']}, TN {lm_b['true_negatives']})."
    )
    findings.append(
        f"Limitation-sentence detector (expanded cue list, {limits['improved_cue_count']} cues, tuned on this "
        f"gold set): precision {lm_i['precision']:.3f}, recall {lm_i['recall']:.3f}, F1 {lm_i['f1']:.3f} "
        f"(TP {lm_i['tp']}, FP {lm_i['fp']}, FN {lm_i['fn']}, TN {lm_i['true_negatives']}). "
        "These improved numbers are in-sample (the cues were added after reading the misses on this "
        "same gold set) and are therefore optimistic; a fresh gold set is needed for an unbiased estimate."
    )
    if lm_i["fn"]:
        findings.append(
            f"{lm_i['fn']} gold limitation sentences are still missed by the expanded list — see the report "
            "for the exact sentences."
        )
    if lm_i["fp"]:
        findings.append(
            f"{lm_i['fp']} non-limitation sentences are flagged by the expanded list — typically sentences "
            "that use limitation vocabulary while describing a design choice or an unrelated result."
        )
    return findings


def write_report(payload: dict[str, Any], path: Path) -> None:
    scierc = payload["_scierc"]
    limits = payload["_limits"]
    ds = payload["dataset"]
    env = payload["environment"]
    lines: list[str] = []
    lines.append(f"# {payload['title']}")
    lines.append("")
    lines.append(f"_Generated {payload['generated_at']} by `experiments/extraction_eval.py`._")
    lines.append("")
    lines.append("## Datasets")
    lines.append("")
    lines.append(
        f"- **SciERC test** (Luan et al., NAACL 2019): {scierc['sentences']} sentences with gold entity "
        f"mentions; archive SHA-256 `{ds['scierc_sha256'][:16]}…` from {ds['scierc_source']}."
    )
    lines.append(
        f"- **Limitation gold set**: {limits['rows']} sentences sampled from "
        f"{ds['gold_papers']} real arXiv papers imported into a DAFTAR library, hand-labelled "
        "`limitation` / `not_limitation` by the DAFTAR author (see `experiments/gold/limitations.jsonl`)."
    )
    lines.append(
        f"- Sampling for the gold set is stratified: {ds['gold_sampling']}."
    )
    lines.append("")
    lines.append("## A. Entity extraction vs SciERC gold NER")
    lines.append("")
    headers = ["Field", "Gold type", "P", "R", "F1", "TP", "FP", "FN", "Sentences w/ prediction"]
    rows_tbl = []
    for s in scierc["systems"]:
        m = s["metrics"]
        gold_type = s["model"].split("vs SciERC ")[-1] if "vs SciERC " in s["model"] else "—"
        rows_tbl.append(
            [
                s["label"].split(" (lexicon)")[0] if "(lexicon)" in s["label"] else s["label"],
                gold_type,
                fmt(m["precision"]),
                fmt(m["recall"]),
                fmt(m["f1"]),
                m["tp"],
                m["fp"],
                m["fn"],
                f"{m.get('sentences_with_prediction', '—')}/{m.get('sentences_total', '—')}",
            ]
        )
    lines.append(markdown_table(headers, rows_tbl))
    lines.append("")
    cat = scierc["detail"]["catalog_sizes"]
    lines.append(
        f"Catalog sizes: {cat['methods']} method patterns, {cat['datasets']} dataset patterns "
        f"(plus open capitalized-candidate extraction), {cat['metrics']} metric patterns."
    )
    lines.append("")
    era = scierc["detail"]["doc_year_estimates"]
    lines.append(
        f"Corpus era (heuristic from ACL Anthology doc keys): {era['with_year_hint']} of "
        f"{era['evaluated_sentences']} sentences carry a year hint; range {era['min']}–{era['max']}, "
        f"median {era['median']}, {era['share_pre_2017']:.0%} pre-2017."
    )
    lines.append("")
    lines.append("Most frequent gold mentions the extractors missed:")
    lines.append("")
    for field, top in scierc["detail"]["missed_gold"].items():
        if top:
            shown = ", ".join(f"`{k}` (×{v})" for k, v in list(top.items())[:8])
            lines.append(f"- **{field}**: {shown}")
    lines.append("")
    lines.append("Most frequent spurious predictions (predicted but not gold):")
    lines.append("")
    for field, top in scierc["detail"]["spurious_predictions"].items():
        if top:
            shown = ", ".join(f"`{k}` (×{v})" for k, v in list(top.items())[:8])
            lines.append(f"- **{field}**: {shown}")
    lines.append("")
    lines.append("## B. Limitation-sentence detection vs hand-labelled gold")
    lines.append("")
    mb = limits["baseline"]["metrics"]
    mi = limits["improved"]["metrics"]
    lines.append(
        markdown_table(
            ["Detector", "Cues", "Precision", "Recall", "F1", "TP", "FP", "FN", "TN", "95% CI (recall)"],
            [
                [
                    "Baseline (cue list before this evaluation)",
                    limits["baseline_cue_count"],
                    fmt(mb["precision"]),
                    fmt(mb["recall"]),
                    fmt(mb["f1"]),
                    mb["tp"],
                    mb["fp"],
                    mb["fn"],
                    mb["true_negatives"],
                    f"{mb['recall_ci95'][0]:.2f}–{mb['recall_ci95'][1]:.2f}",
                ],
                [
                    "Expanded (current app cue list, tuned on this gold set)",
                    limits["improved_cue_count"],
                    fmt(mi["precision"]),
                    fmt(mi["recall"]),
                    fmt(mi["f1"]),
                    mi["tp"],
                    mi["fp"],
                    mi["fn"],
                    mi["true_negatives"],
                    f"{mi['recall_ci95'][0]:.2f}–{mi['recall_ci95'][1]:.2f}",
                ],
            ],
        )
    )
    lines.append("")
    lines.append(
        "Detector under test = the app's own limitations selector: best cue-phrase score from the cue list "
        f"plus section prior, threshold {fmt(mi['threshold'], 2)}, future-work sections excluded by design. "
        "The baseline row uses the frozen cue list recorded in `configs/extraction_eval.json`; the expanded "
        "row uses the current `FIELD_CUES['limitations']`."
    )
    lines.append("")
    lines.append(
        "**Disclosure:** the expanded cue list was written after reading the baseline detector's misses on "
        "this very gold set, so the expanded row is an in-sample measurement and over-estimates how well the "
        "detector would do on new papers. The baseline row is the unbiased number for the shipped-then code."
    )
    lines.append("")
    lines.append(
        f"Gold composition: {limits['rows']} sampled sentences, of which {mi['scorable_sentences']} are "
        f"scorable ({mi['gold_limitations_total']} labelled limitations) and {mi['artifacts_excluded']} are "
        "parser artifacts (reference fragments / interleaved two-column text) excluded from scoring "
        f"(the detector would flag {mi['artifacts_flagged_by_detector']} of them — tracked as a parser-quality "
        "diagnostic, not as false positives)."
    )
    lines.append("")
    if limits["baseline"]["fn_rows"] or limits["improved"]["fn_rows"]:
        lines.append("### False negatives (gold limitations missed)")
        lines.append("")
        base_fn = {r["cid"] for r in limits["baseline"]["fn_rows"]}
        for r in limits["improved"]["fn_rows"]:
            still = "still missed after expansion" if r["cid"] in base_fn else "missed by baseline only"
            lines.append(f"- `{r['cid']}` ({r['kind']}, {still}): {r['text']}")
        for r in limits["baseline"]["fn_rows"]:
            if r["cid"] not in {x["cid"] for x in limits["improved"]["fn_rows"]}:
                lines.append(f"- `{r['cid']}` ({r['kind']}, caught by the expanded list): {r['text']}")
        lines.append("")
    if limits["improved"]["fp_rows"]:
        lines.append("### False positives (flagged but not a limitation)")
        lines.append("")
        for r in limits["improved"]["fp_rows"]:
            cue = r.get("cue") or "?"
            lines.append(f"- `{r['cid']}` ({r['kind']}, cue `{cue}`): {r['text']}")
        lines.append("")
    if limits["improved"]["cue_counts"]:
        lines.append("Cues that fired on true positives (expanded detector):")
        lines.append("")
        for cue, n in limits["improved"]["cue_counts"].items():
            lines.append(f"- `{cue}` ×{n}")
        lines.append("")
    lines.append("## Findings (computed from this run)")
    lines.append("")
    for f in payload["findings"]:
        lines.append(f"- {f}")
    lines.append("")
    lines.append("## Protocol")
    lines.append("")
    lines.append(
        "- **Matching**: predicted mention strings and gold spans are normalised (lowercase, "
        "non-alphanumerics → space) and matched one-to-one by exact string or containment "
        "(min 4 normalised characters). This is a mention-string evaluation, not token-level NER."
    )
    lines.append(
        "- **What is being measured**: DAFTAR's extractors are *closed catalogues* (curated pattern "
        "lists) plus cue-driven open extraction for datasets. They are designed for high-precision, "
        "evidence-backed extraction inside DAFTAR's 9-slot analysis — not as an open NER system. "
        "Recall against an exhaustive NER gold set is therefore expected to be low and is reported "
        "honestly as such."
    )
    lines.append(
        "- **Limitation gold**: sentences were sampled from three (originally) to several real papers "
        "and labelled by the DAFTAR author by reading each sentence; labels are the annotator's "
        "judgement, not a crowd-sourced benchmark. The sampling is stratified (cue-heavy sections "
        "over-represented), so precision reflects that sample, not deployment traffic."
    )
    lines.append(
        "- **Determinism**: no model inference is involved in either evaluation; both run on CPU in "
        "milliseconds and are fully deterministic."
    )
    lines.append("")
    lines.append("## Environment")
    lines.append("")
    lines.append(
        f"- Platform: {env.get('platform')}; CPU threads: {env.get('cpu_count')}; RAM: {env.get('ram_gb')} GB; "
        f"device: {env.get('device_used')}."
    )
    pkgs = ", ".join(f"{k} {v}" for k, v in (env.get("packages") or {}).items() if v)
    lines.append(f"- Packages: {pkgs}.")
    lines.append(f"- Python {env.get('python')}.")
    lines.append("")
    lines.append("## Reproduce")
    lines.append("")
    lines.append("```bash")
    lines.append("python experiments/download_scierc.py")
    lines.append("python experiments/extraction_eval.py")
    lines.append("```")
    lines.append("")
    lines.append("## Limitations")
    lines.append("")
    lines.append(
        "- SciERC is a 2017-era scientific IE corpus; method/metric vocabularies have moved on, so "
        "absolute recall numbers would differ on a modern corpus."
    )
    lines.append(
        "- The limitation gold set is small (dozens of sentences, a handful of papers) and "
        "author-labelled; it measures behaviour on this library, not a field-wide standard."
    )
    lines.append(
        "- Mention-string containment matching can credit a prediction that overlaps a gold span "
        "without aligning exactly at the token level."
    )
    lines.append("")
    path.write_text("\n".join(lines), encoding="utf-8")


# ── Main ──────────────────────────────────────────────────────────────────────


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", default=str(CONFIG_PATH))
    args = parser.parse_args(argv)
    cfg = json.loads(Path(args.config).read_text(encoding="utf-8"))

    t0 = time.perf_counter()
    scierc = run_scierc(cfg)
    print(f"[scierc] {scierc['sentences']} sentences in {time.perf_counter() - t0:.1f}s", flush=True)
    for s in scierc["systems"]:
        m = s["metrics"]
        print(
            f"  {s['name']:14s} P={m['precision']:.3f} R={m['recall']:.3f} F1={m['f1']:.3f} "
            f"(tp={m['tp']} fp={m['fp']} fn={m['fn']})",
            flush=True,
        )

    t0 = time.perf_counter()
    limits = run_limitations(cfg)
    mb = limits["baseline"]["metrics"]
    mi = limits["improved"]["metrics"]
    print(
        f"[limitations] {limits['rows']} labelled sentences in {time.perf_counter() - t0:.1f}s | "
        f"baseline P={mb['precision']:.3f} R={mb['recall']:.3f} F1={mb['f1']:.3f} "
        f"(tp={mb['tp']} fp={mb['fp']} fn={mb['fn']}) | expanded P={mi['precision']:.3f} "
        f"R={mi['recall']:.3f} F1={mi['f1']:.3f} (tp={mi['tp']} fp={mi['fp']} fn={mi['fn']})",
        flush=True,
    )

    scierc_manifest = {}
    manifest_path = SCIERC_DIR / "manifest.json"
    if manifest_path.exists():
        scierc_manifest = json.loads(manifest_path.read_text(encoding="utf-8"))

    payload: dict[str, Any] = {
        "experiment": "extraction_eval",
        "title": cfg["title"],
        "generated_at": utcnow_iso(),
        "dataset": {
            "name": "SciERC test (NER) + hand-labelled limitation gold set",
            "scierc_source": scierc_manifest.get("source_url"),
            "scierc_sha256": scierc_manifest.get("archive_sha256"),
            "scierc_sentences": scierc["sentences"],
            "gold_sentences": limits["rows"],
            "gold_papers": cfg["gold"]["papers"],
            "gold_sampling": cfg["gold"]["sampling"],
            "gold_file": "experiments/gold/limitations.jsonl",
        },
        "environment": environment_info(),
        "config": cfg,
        "systems": scierc["systems"]
        + [
            {
                "name": "limitation_detector_baseline",
                "label": "Limitation detector — baseline cue list (frozen)",
                "kind": "extraction",
                "model": f"baseline_limitation_cues ({limits['baseline_cue_count']} cues, configs/extraction_eval.json)",
                "dim": None,
                "metrics": limits["baseline"]["metrics"],
                "notes": (
                    "The app's limitations selector (cue score + section prior ≥ threshold, future-work "
                    "sections excluded) with the cue list as shipped before this evaluation."
                ),
            },
            {
                "name": "limitation_detector",
                "label": "Limitation detector — expanded cue list (in-sample)",
                "kind": "extraction",
                "model": f"FIELD_CUES['limitations'] ({limits['improved_cue_count']} cues, app.lexicon)",
                "dim": None,
                "metrics": limits["improved"]["metrics"],
                "notes": (
                    "Same selector with cues added after error analysis on this gold set; in-sample and "
                    "therefore optimistic. See the report's disclosure note."
                ),
            },
        ],
        "headline_metrics": [],
        "findings": [],
        "report": "extraction_eval.md",
        # extra detail kept out of the dashboard schema
        "_scierc": scierc,
        "_limits": limits,
    }

    # Headline: per-system F1 (higher is better)
    values = {s["name"]: s["metrics"]["f1"] for s in payload["systems"]}
    best = max(values, key=lambda k: values[k])
    payload["headline_metrics"] = [
        {
            "metric": "F1",
            "label": "F1",
            "higher_is_better": True,
            "best_system": best,
            "best_label": next(s["label"] for s in payload["systems"] if s["name"] == best),
            "best_value": values[best],
            "values": values,
        }
    ]
    payload["findings"] = build_findings(scierc, limits)
    payload["summary"] = {
        "primary_metric": "F1",
        "best_system": best,
        "best_label": payload["headline_metrics"][0]["best_label"],
        "best_value": values[best],
        "system_count": len(payload["systems"]),
    }

    # Strip the private detail blocks before writing the artefact the dashboard reads.
    artefact = {k: v for k, v in payload.items() if not k.startswith("_")}
    write_json(RESULTS_PATH, artefact)
    write_report(payload, REPORT_PATH)
    print(f"Wrote {RESULTS_PATH}\nWrote {REPORT_PATH}", flush=True)
    for f in payload["findings"]:
        print(f"  - {f}", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
