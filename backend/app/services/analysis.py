"""Paper analysis, structured briefs and the comparative research engine."""

from __future__ import annotations

import re
from itertools import combinations
from typing import Any

from sqlalchemy.orm import Session

from app.core.logging import get_logger
from app.db.models import Extraction, GraphEdge, Paper
from app.extraction.llm import LLMClient, check_citation_markers, llm_enabled
from app.extraction.paper_analysis import FIELDS
from app.services.papers import get_paper_or_404, topics_for_papers

logger = get_logger(__name__)

FIELD_LABELS: dict[str, str] = {
    "problem_statement": "Problem statement",
    "hypothesis": "Research hypothesis",
    "contribution": "Proposed contribution",
    "methodology": "Technical methodology",
    "datasets": "Datasets",
    "metrics": "Evaluation metrics",
    "findings": "Main findings",
    "limitations": "Limitations",
    "future_work": "Future research directions",
}

_POS_WORDS = [
    "outperform", "improve", "achiev", "surpass", "better than", "significantly", "state-of-the-art",
    "gain", "reduc", "higher", "increase", "effective", "robust", "stronger", "superior",
]
_NEG_WORDS = [
    "fail", "underperform", "worse", "degrad", "no improvement", "not improve", "does not improve",
    "cannot", "unable", "lower", "inferior", "limited to", "struggl", "no gain", "less effective",
]


def _polarity(text: str) -> int:
    low = (text or "").lower()
    pos = sum(1 for w in _POS_WORDS if w in low)
    neg = sum(1 for w in _NEG_WORDS if w in low)
    if pos > neg:
        return 1
    if neg > pos:
        return -1
    return 0


def paper_entities(db: Session, paper_id: int) -> dict[str, list[dict[str, Any]]]:
    """Methods and datasets for a paper, read from its evidence-backed graph edges."""
    methods: list[dict[str, Any]] = []
    datasets: list[dict[str, Any]] = []
    seen_m: set[str] = set()
    seen_d: set[str] = set()
    rows = db.query(GraphEdge).filter(GraphEdge.paper_id == paper_id, GraphEdge.relation.in_(["USES_METHOD", "USES_DATASET"])).all()
    for e in rows:
        item = {
            "name": e.target_label,
            "evidence_quote": e.evidence_quote,
            "section_title": e.section_title,
            "page": e.page,
            "confidence": e.confidence,
        }
        if e.relation == "USES_METHOD" and e.target_label not in seen_m:
            seen_m.add(e.target_label)
            methods.append(item)
        elif e.relation == "USES_DATASET" and e.target_label not in seen_d:
            seen_d.add(e.target_label)
            datasets.append(item)
    return {"methods": methods, "datasets": datasets}


def metrics_for_paper(extractions: list[Extraction]) -> list[str]:
    seen: list[str] = []
    for e in extractions:
        if e.field != "metrics":
            continue
        for name in e.value.split(","):
            name = name.strip()
            if name and name not in seen:
                seen.append(name)
    return seen


def get_analysis(db: Session, paper_id: int) -> dict[str, Any]:
    paper = get_paper_or_404(db, paper_id)
    extractions = db.query(Extraction).filter(Extraction.paper_id == paper_id).order_by(Extraction.field, Extraction.ordinal).all()
    fields: dict[str, list[dict[str, Any]]] = {f: [] for f in FIELDS}
    for e in extractions:
        if e.field in fields:
            fields[e.field].append(
                {
                    "value": e.value,
                    "evidence_quote": e.evidence_quote,
                    "section_title": e.section_title,
                    "page": e.page,
                    "char_start": e.char_start,
                    "char_end": e.char_end,
                    "confidence": e.confidence,
                    "method": e.method,
                }
            )
    entities = paper_entities(db, paper_id)
    methods_used = sorted({e.method for e in extractions})
    return {
        "paper_id": paper.id,
        "title": paper.title,
        "fields": fields,
        "missing_fields": [f for f in FIELDS if not fields[f]],
        "methods": entities["methods"],
        "datasets": entities["datasets"],
        "metrics": metrics_for_paper(extractions),
        "extraction_mode": "llm-assisted" if "llm" in methods_used else "rule",
        "llm_used": "llm" in methods_used,
    }


def _short(text: str, limit: int = 320) -> str:
    text = " ".join((text or "").split())
    text = text.replace("|", "\\|")
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


def _location(item: dict[str, Any]) -> str:
    bits = []
    if item.get("section_title"):
        bits.append(str(item["section_title"]))
    if item.get("page"):
        bits.append(f"p. {item['page']}")
    bits.append(f"confidence {float(item.get('confidence', 0.0)):.2f}")
    return ", ".join(bits)


def generate_brief(db: Session, paper_id: int, *, use_llm: bool = False) -> dict[str, Any]:
    analysis = get_analysis(db, paper_id)
    paper = get_paper_or_404(db, paper_id)
    authors = [pa.author.name for pa in paper.paper_authors]
    lines: list[str] = [f"# Research Brief — {paper.title}", ""]
    meta_bits = []
    if authors:
        meta_bits.append("**Authors:** " + ", ".join(authors[:12]) + (" et al." if len(authors) > 12 else ""))
    if paper.year:
        meta_bits.append(f"**Year:** {paper.year}")
    if paper.venue:
        meta_bits.append(f"**Venue:** {paper.venue}")
    if paper.doi:
        meta_bits.append(f"**DOI:** [{paper.doi}](https://doi.org/{paper.doi})")
    meta_bits.append(f"**Parsed full text:** {'yes' if paper.has_fulltext else 'no (abstract/metadata only)'}")
    lines.append(" · ".join(meta_bits))
    lines.append("")

    citations: list[dict[str, Any]] = []
    llm_summary: str | None = None
    if use_llm and llm_enabled():
        llm_summary = _llm_brief_summary(paper, analysis)
        if llm_summary:
            lines.extend(["## Synthesis (LLM, evidence-restricted)", "", llm_summary, ""])

    for i, fld in enumerate(FIELDS, start=1):
        lines.append(f"## {i}. {FIELD_LABELS[fld]}")
        items = analysis["fields"].get(fld, [])
        if not items:
            lines.append("_No explicit evidence for this field was located in the parsed text. DAFTAR does not guess._")
            lines.append("")
            continue
        for item in items:
            lines.append(f"- {item['value']}")
            lines.append(f"  - Evidence: “{_short(item['evidence_quote'], 300)}” — *{_location(item)}*")
            citations.append(
                {
                    "field": fld,
                    "quote": item["evidence_quote"],
                    "section_title": item.get("section_title"),
                    "page": item.get("page"),
                    "confidence": item.get("confidence"),
                }
            )
        lines.append("")

    if analysis["methods"]:
        lines.append("## Detected methods")
        for m in analysis["methods"]:
            lines.append(f"- **{m['name']}** — *{_location(m)}* — “{_short(m.get('evidence_quote') or '', 220)}”")
        lines.append("")
    if analysis["datasets"]:
        lines.append("## Datasets mentioned")
        for d in analysis["datasets"]:
            lines.append(f"- **{d['name']}** — *{_location(d)}* — “{_short(d.get('evidence_quote') or '', 220)}”")
        lines.append("")
    if analysis["metrics"]:
        lines.append("## Evaluation metrics mentioned")
        lines.append(", ".join(analysis["metrics"]))
        lines.append("")

    missing = analysis["missing_fields"]
    lines.append("## Evidence coverage")
    lines.append(f"- Fields with evidence: {len(FIELDS) - len(missing)} / {len(FIELDS)}")
    if missing:
        lines.append("- Not found in parsed text: " + ", ".join(FIELD_LABELS[f].lower() for f in missing))
    lines.append("- Every bullet above is a verbatim sentence or entity occurrence from the paper; no external knowledge was added.")
    return {
        "paper_id": paper.id,
        "title": paper.title,
        "markdown": "\n".join(lines).strip() + "\n",
        "citations": citations,
        "missing_fields": missing,
        "llm_summary": llm_summary,
    }


def _llm_brief_summary(paper: Paper, analysis: dict[str, Any]) -> str | None:
    evidence_lines: list[str] = []
    idx = 1
    marker_map: dict[int, str] = {}
    for fld in FIELDS:
        for item in analysis["fields"].get(fld, []):
            evidence_lines.append(f"[E{idx}] ({FIELD_LABELS[fld]}) {item['evidence_quote']}")
            marker_map[idx] = fld
            idx += 1
    if not evidence_lines:
        return None
    system = (
        "You are a meticulous research assistant. Write a 4-6 sentence synthesis of the paper using ONLY the numbered "
        "evidence items provided. Cite every claim with its [E#] marker. Do not add facts, numbers or references that "
        "are not in the evidence. If something is unknown, say so."
    )
    user = f"Title: {paper.title}\n\nEvidence:\n" + "\n".join(evidence_lines[:40])
    text = LLMClient().chat(system, user, max_tokens=450)
    if not text:
        return None
    markers = [int(m) for m in re.findall(r"\[E(\d+)\]", text)]
    if not markers or any(m not in marker_map for m in markers):
        logger.info("Discarded LLM brief summary with missing or invalid evidence markers")
        return None
    return text.strip()


# ── Comparative engine ───────────────────────────────────────────────────────


def _cell_for(analysis: dict[str, Any], fld: str, paper_id: int) -> dict[str, Any]:
    items = analysis["fields"].get(fld, [])
    return {"paper_id": paper_id, "present": bool(items), "count": len(items), "items": items}


def _matrix(sets_by_paper: dict[int, set[str]], paper_ids: list[int]) -> list[dict[str, Any]]:
    names: set[str] = set()
    for s in sets_by_paper.values():
        names |= s
    rows = []
    for name in sorted(names, key=lambda n: (-sum(1 for pid in paper_ids if n in sets_by_paper.get(pid, set())), n.lower())):
        presence = {str(pid): (name in sets_by_paper.get(pid, set())) for pid in paper_ids}
        rows.append({"name": name, "by_paper": presence, "paper_count": sum(presence.values())})
    return rows


def compare_papers(db: Session, paper_ids: list[int], *, include_llm: bool = False) -> dict[str, Any]:
    unique_ids = list(dict.fromkeys(paper_ids))
    if len(unique_ids) < 2:
        raise ValueError("Select at least two distinct papers to compare.")
    papers = [get_paper_or_404(db, pid) for pid in unique_ids]
    analyses = {p.id: get_analysis(db, p.id) for p in papers}
    topics_map = topics_for_papers(db, unique_ids)

    methods_by: dict[int, set[str]] = {pid: {m["name"] for m in a["methods"]} for pid, a in analyses.items()}
    datasets_by: dict[int, set[str]] = {pid: {d["name"] for d in a["datasets"]} for pid, a in analyses.items()}
    metrics_by: dict[int, set[str]] = {pid: set(a["metrics"]) for pid, a in analyses.items()}
    topics_by: dict[int, set[str]] = {pid: {t["display_name"] for t in topics_map.get(pid, [])} for pid in unique_ids}

    def shared(sets: dict[int, set[str]]) -> list[str]:
        if not sets:
            return []
        common = set.intersection(*sets.values())
        return sorted(common, key=str.lower)

    matrix_rows = []
    for fld in FIELDS:
        matrix_rows.append(
            {
                "key": fld,
                "label": FIELD_LABELS[fld],
                "cells": [_cell_for(analyses[p.id], fld, p.id) for p in papers],
            }
        )

    # Pairwise comparability + conflict analysis
    conflicts: list[dict[str, Any]] = []
    comparability: list[dict[str, Any]] = []
    for a, b in combinations(papers, 2):
        an_a, an_b = analyses[a.id], analyses[b.id]
        shared_d = sorted(datasets_by[a.id] & datasets_by[b.id], key=str.lower)
        shared_m = sorted(metrics_by[a.id] & metrics_by[b.id], key=str.lower)
        reasons: list[str] = []
        evidence: list[dict[str, Any]] = []
        verdict = "comparable"
        if not shared_d and not shared_m:
            verdict = "not_comparable"
            reasons.append("No shared dataset or evaluation metric was detected in the extracted evidence.")
        elif not shared_d:
            verdict = "partially_comparable"
            reasons.append(
                "Shared metric(s) but different datasets ("
                + f"Paper {a.id}: {', '.join(sorted(datasets_by[a.id])) or 'none detected'}; "
                + f"Paper {b.id}: {', '.join(sorted(datasets_by[b.id])) or 'none detected'})."
            )
        elif not shared_m:
            verdict = "partially_comparable"
            reasons.append(
                "Shared dataset(s) but different evaluation metrics ("
                + f"Paper {a.id}: {', '.join(sorted(metrics_by[a.id])) or 'none detected'}; "
                + f"Paper {b.id}: {', '.join(sorted(metrics_by[b.id])) or 'none detected'})."
            )
        else:
            reasons.append(f"Shared dataset(s): {', '.join(shared_d)}; shared metric(s): {', '.join(shared_m)}.")

        # Only look for direct result conflicts when the setup is comparable
        if verdict == "comparable":
            scopes = set(shared_d) | set(shared_m)
            pair_evidence: list[dict[str, Any]] = []
            polarities: dict[int, int] = {}
            for p, an in ((a, an_a), (b, an_b)):
                relevant = [
                    it for it in an["fields"].get("findings", []) if any(s.lower() in f"{it['value']} {it['evidence_quote']}".lower() for s in scopes)
                ]
                if not relevant:
                    relevant = an["fields"].get("findings", [])[:2]
                pol = sum(_polarity(it["evidence_quote"]) for it in relevant)
                polarities[p.id] = (pol > 0) - (pol < 0)
                for it in relevant[:2]:
                    pair_evidence.append(
                        {"paper_id": p.id, "paper_title": p.title, "quote": it["evidence_quote"], "section_title": it.get("section_title"), "page": it.get("page")}
                    )
            if polarities.get(a.id, 0) * polarities.get(b.id, 0) < 0:
                conflicts.append(
                    {
                        "type": "possible_conflict",
                        "paper_ids": [a.id, b.id],
                        "paper_titles": [a.title, b.title],
                        "scope": {"datasets": shared_d, "metrics": shared_m},
                        "description": (
                            f"Paper {a.id} and Paper {b.id} report oppositely directed findings on shared benchmark conditions "
                            f"({', '.join(shared_d)} / {', '.join(shared_m)}). This is a possible conflict flagged by a heuristic from directional wording — "
                            "check the quoted evidence and the full experimental setups before treating it as a contradiction."
                        ),
                        "evidence": pair_evidence,
                    }
                )
                reasons.append("Findings appear to point in opposite directions on the shared benchmark; flagged as a possible conflict for manual inspection.")
            else:
                reasons.append("No opposing result direction was detected on the shared benchmark conditions.")
                evidence = pair_evidence
        notes = []
        if not a.has_fulltext or not b.has_fulltext:
            notes.append("Evidence for at least one paper is limited to abstract/metadata (no full text parsed).")
        comparability.append(
            {
                "paper_ids": [a.id, b.id],
                "paper_titles": [a.title, b.title],
                "verdict": verdict,
                "shared_datasets": shared_d,
                "shared_metrics": shared_m,
                "reasons": reasons + notes,
                "evidence": evidence,
            }
        )

    # Trends / method evolution
    all_methods: set[str] = set().union(*methods_by.values()) if methods_by else set()
    method_evolution = []
    for m in all_methods:
        pids = [p.id for p in papers if m in methods_by[p.id]]
        years = [p.year for p in papers if m in methods_by[p.id] and p.year]
        method_evolution.append({"method": m, "paper_ids": pids, "first_year": min(years) if years else None, "paper_count": len(pids)})
    method_evolution.sort(key=lambda r: (r["first_year"] is None, r["first_year"] or 0, -r["paper_count"], r["method"].lower()))
    timeline = [
        {"year": y, "paper_ids": [p.id for p in papers if p.year == y], "paper_titles": [p.title for p in papers if p.year == y]}
        for y in sorted({p.year for p in papers if p.year})
    ]

    narrative: str | None = None
    if include_llm and llm_enabled():
        narrative = _llm_comparison_narrative(papers, analyses, comparability, conflicts)

    return {
        "papers": [
            {
                "id": p.id,
                "title": p.title,
                "year": p.year,
                "venue": p.venue,
                "doi": p.doi,
                "authors": [pa.author.name for pa in p.paper_authors][:8],
                "has_fulltext": bool(p.has_fulltext),
                "topics": [t["display_name"] for t in topics_map.get(p.id, [])],
            }
            for p in papers
        ],
        "dimensions": matrix_rows,
        "matrices": {
            "methods": _matrix(methods_by, unique_ids),
            "datasets": _matrix(datasets_by, unique_ids),
            "metrics": _matrix(metrics_by, unique_ids),
            "topics": _matrix(topics_by, unique_ids),
        },
        "shared": {
            "methods": shared(methods_by),
            "datasets": shared(datasets_by),
            "metrics": shared(metrics_by),
            "topics": shared(topics_by),
        },
        "conflicts": conflicts,
        "comparability": comparability,
        "trends": {"timeline": timeline, "method_evolution": method_evolution},
        "narrative": narrative,
        "llm_used": bool(narrative),
    }


def _llm_comparison_narrative(papers: list[Paper], analyses: dict[int, dict[str, Any]], comparability: list[dict[str, Any]], conflicts: list[dict[str, Any]]) -> str | None:
    compact = {
        "papers": [{"id": p.id, "title": p.title, "year": p.year} for p in papers],
        "extracted_fields": {
            str(pid): {fld: [i["value"] for i in items[:2]] for fld, items in a["fields"].items() if items} for pid, a in analyses.items()
        },
        "comparability": [{"paper_ids": c["paper_ids"], "verdict": c["verdict"], "reasons": c["reasons"]} for c in comparability],
        "possible_conflicts": [{"paper_ids": c["paper_ids"], "description": c["description"]} for c in conflicts],
    }
    system = (
        "You are a careful research methodologist. Using ONLY the structured JSON supplied, write a 5-7 sentence comparative "
        "synthesis. Refer to papers as Paper <id>. Never claim a contradiction unless it is listed under possible_conflicts, "
        "and when listed, describe it as a possible conflict requiring verification. Do not add outside facts."
    )
    import json

    return LLMClient().chat(system, json.dumps(compact, ensure_ascii=False)[:12000], max_tokens=500)
