"""Build experiments/gold/limitations.jsonl from the candidate files.

Labels were assigned by the DAFTAR author reading each sentence:

  limitation        - the sentence's main assertion is a shortcoming, restriction,
                      failure, bias or risk of the approach/system/data discussed
                      (the authors' own or someone else's)
  not_limitation    - results, design choices, task descriptions, future-work
                      aspirations, summaries, background
  excluded_artifact - not a real sentence: reference-list fragment, figure
                      caption, interleaved two-column text, author names

Usage: python experiments/build_gold.py
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
GOLD_DIR = REPO_ROOT / "experiments" / "gold"

# cid -> (label, note)
LABELS: dict[str, tuple[str, str]] = {
    # ── batch 1 (stratified: discussion/conclusion + cue + future work + random)
    "s000": ("excluded_artifact", "reference title fragment"),
    "s001": ("limitation", "RAG discussion: external knowledge source will never be fully factual / unbiased"),
    "s002": ("not_limitation", "BEIR future-work section, positive statement about pooling"),
    "s003": ("not_limitation", "neutral observation about objective/speed trade-offs"),
    "s004": ("excluded_artifact", "interleaved reference text"),
    "s005": ("excluded_artifact", "interleaved reference text"),
    "s006": ("not_limitation", "figure-caption note about plotting"),
    "s007": ("excluded_artifact", "reference fragment with author name"),
    "s008": ("excluded_artifact", "reference fragment with author names"),
    "s009": ("not_limitation", "describes the multi-task training goal"),
    "s010": ("not_limitation", "ablation result"),
    "s011": ("not_limitation", "intro sentence for a future-direction list"),
    "s012": ("excluded_artifact", "reference venue line"),
    "s013": ("not_limitation", "abstract scope summary"),
    "s014": ("not_limitation", "section intro sentence"),
    "s015": ("limitation", "T5: scope restriction - architectural changes not ablated (left to future work)"),
    "s016": ("excluded_artifact", "reference fragment with author names"),
    "s017": ("excluded_artifact", "reference title fragment"),
    "s018": ("not_limitation", "result sentence in a future-work section"),
    "s019": ("not_limitation", "design choice: no additional regressors applied"),
    "s020": ("excluded_artifact", "reference fragment"),
    "s021": ("not_limitation", "positive summary of the investigation"),
    "s022": ("not_limitation", "future direction suggestion"),
    "s023": ("excluded_artifact", "interleaved reference text"),
    "s024": ("not_limitation", "C4 filtering ablation result"),
    "s025": ("excluded_artifact", "reference venue line"),
    "s026": ("excluded_artifact", "interleaved reference text"),
    "s027": ("excluded_artifact", "interleaved figure caption and funding note"),
    "s028": ("not_limitation", "result: pre-training gains"),
    "s029": ("not_limitation", "result: ensembling helps"),
    "s030": ("excluded_artifact", "interleaved reference text"),
    "s031": ("not_limitation", "result: architecture comparison"),
    "s032": ("not_limitation", "ablation finding about cropping"),
    "s033": ("excluded_artifact", "interleaved author names"),
    "s034": ("not_limitation", "description of data augmentations"),
    "s035": ("not_limitation", "guidance on choosing objectives by cost"),
    "s036": ("not_limitation", "background statement about architectures"),
    "s037": ("excluded_artifact", "reference title fragment"),
    "s038": ("not_limitation", "future-work aspiration"),
    "s039": ("not_limitation", "result: generalization of training loss"),
    "s040": ("excluded_artifact", "reference title fragment"),
    "s041": ("excluded_artifact", "reference title fragment"),
    "s042": ("not_limitation", "method description (FEVER analysis)"),
    "s043": ("excluded_artifact", "reference title fragment"),
    "s044": ("excluded_artifact", "interleaved reference text"),
    "s045": ("excluded_artifact", "interleaved reference text"),
    "s046": ("not_limitation", "benchmark task-selection rationale"),
    "s047": ("limitation", "T5: caveat that smaller pre-training data suggests possible memorization"),
    "s048": ("excluded_artifact", "author name list"),
    "s049": ("not_limitation", "future-work summary of contribution"),
    "s050": ("excluded_artifact", "interleaved reference fragment"),
    "s051": ("not_limitation", "finding: no remarkable difference between variants"),
    "s052": ("excluded_artifact", "reference title fragment"),
    "s053": ("excluded_artifact", "reference venue line"),
    "s054": ("not_limitation", "interleaved but interpretable related-work statement"),
    "s055": ("excluded_artifact", "reference fragment"),
    "s056": ("excluded_artifact", "interleaved figure caption"),
    # ── batch 2 (broad limitation-lexicon mining)
    "t000": ("not_limitation", "ablation result: dropping vs replacing tokens"),
    "t001": ("limitation", "T5: server resources insufficient to evaluate the largest models"),
    "t002": ("not_limitation", "positive finding: RAG hallucinates less"),
    "t003": ("not_limitation", "task difficulty description"),
    "t004": ("limitation", "RAG: some MSMARCO questions cannot be answered with Wikipedia alone"),
    "t005": ("limitation", "BEIR abstract: dense/sparse retrievers often underperform, generalization gap"),
    "t006": ("not_limitation", "ensembling ablation result"),
    "t007": ("excluded_artifact", "interleaved related-work sentence"),
    "t008": ("not_limitation", "FEVER task description"),
    "t009": ("not_limitation", "terse results note about term weighting"),
    "t010": ("not_limitation", "task-selection rationale"),
    "t011": ("not_limitation", "finding with a subordinate cost note"),
    "t012": ("limitation", "T5 outlook: low-resource applications have limited compute access"),
    "t013": ("limitation", "T5: scale and English-only pre-training may be insufficient vs sophisticated methods"),
}


def main() -> int:
    rows: list[dict] = []
    seen: set[str] = set()
    for name in ("_candidates.jsonl", "_candidates2.jsonl"):
        path = GOLD_DIR / name
        if not path.exists():
            print(f"missing {path}")
            return 1
        for line in path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            row = json.loads(line)
            cid = row["cid"]
            if cid in seen:
                continue
            seen.add(cid)
            if cid not in LABELS:
                raise KeyError(f"No label for {cid}")
            label, note = LABELS[cid]
            rows.append(
                {
                    "cid": cid,
                    "paper": row["paper"],
                    "section": row["section"],
                    "kind": row["kind"],
                    "text": row["text"],
                    "label": label,
                    "note": note,
                }
            )

    missing = set(LABELS) - seen
    if missing:
        raise KeyError(f"Labels without candidates: {sorted(missing)}")

    rows.sort(key=lambda r: r["cid"])
    out = GOLD_DIR / "limitations.jsonl"
    with out.open("w", encoding="utf-8") as fh:
        for row in rows:
            fh.write(json.dumps(row, ensure_ascii=False) + "\n")

    from collections import Counter

    counts = Counter(r["label"] for r in rows)
    print(f"wrote {len(rows)} rows -> {out}")
    print("labels:", dict(counts))
    return 0


if __name__ == "__main__":
    sys.exit(main())
