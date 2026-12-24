"""Evidence-backed research gap discovery.

IMPORTANT: outputs are candidate opportunities derived from the user's library,
not verified novelty claims. Every candidate lists its supporting papers and
verbatim evidence, and the response carries an explicit disclaimer.
"""

from __future__ import annotations

import hashlib
import math
from collections import Counter, defaultdict
from typing import Any

from sqlalchemy.orm import Session

from app.db.models import CollectionPaper, Extraction, GraphEdge, Paper, Section
from app.extraction.lexicon import classify_limitation
from app.graph.builder import slugify
from app.pipelines.sections import split_sentences

DISCLAIMER = (
    "These are candidate research opportunities derived only from the papers in this library. "
    "A limitation or combination that looks unexplored here may be well studied elsewhere. "
    "Absence of evidence in this library is not evidence of absence in the literature. "
    "Verify every candidate with a systematic external literature search before treating it as a gap."
)

_THEME_QUESTIONS: dict[str, list[str]] = {
    "Computational cost & scalability": [
        "Which architectural or algorithmic changes reduce {k} without sacrificing task performance?",
        "How does the cost–performance trade-off change across model scales and hardware budgets?",
        "Can adaptive computation or distillation preserve accuracy while lowering inference cost?",
    ],
    "Data & annotation dependence": [
        "How much labelled data is actually required, and can weak, synthetic or active supervision close the gap?",
        "Which semi-supervised or self-supervised objectives reduce annotation cost on the reported tasks?",
        "How sensitive are reported gains to label noise and annotation protocol?",
    ],
    "Generalization & domain shift": [
        "How do the reported methods behave under explicit out-of-domain and distribution-shift evaluation?",
        "Which training interventions improve cross-domain transfer without in-domain degradation?",
    ],
    "Interpretability & transparency": [
        "Can the approach expose faithful explanations without changing its predictions?",
        "How can interpretability be evaluated quantitatively rather than by anecdote?",
    ],
    "Robustness, safety & adversarial": [
        "How robust are the reported results under adversarial perturbation and distribution shift?",
        "Which failure modes appear under stress tests, and can they be detected at inference time?",
    ],
    "Evaluation & benchmarks": [
        "Which additional benchmarks and metrics would test the claims beyond the reported setup?",
        "How do leakage, metric choice and evaluation protocol affect the reported conclusions?",
    ],
    "Real-world deployment": [
        "What changes when the method is evaluated in a real deployment setting with latency and reliability constraints?",
        "Which assumptions fail under noisy, non-stationary production data?",
    ],
    "Long-tail & multilingual coverage": [
        "How does performance vary across long-tail, low-resource or multilingual subsets?",
        "Which data or modelling interventions improve worst-group performance?",
    ],
    "Privacy, fairness & ethics": [
        "How can privacy and fairness constraints be measured and enforced for this approach?",
        "Which demographic or group-level disparities emerge in evaluation?",
    ],
    "Temporal dynamics": [
        "How does the method degrade over time under distribution drift, and how should it be updated?",
    ],
    "Reasoning & long-context limitations": [
        "How does the approach scale to longer inputs and multi-step reasoning tasks?",
        "Which decomposition or memory mechanisms extend its effective reasoning depth?",
    ],
}


def _candidate_id(kind: str, key: str) -> str:
    digest = hashlib.sha1(f"{kind}:{key}".encode()).hexdigest()[:8]
    return f"{kind}-{slugify(key, 40)}-{digest}"


def _confidence_label(strength: float) -> str:
    if strength >= 0.7:
        return "strong_evidence"
    if strength >= 0.45:
        return "moderate"
    return "exploratory"


def _scope_papers(db: Session, *, collection_id: int | None = None, paper_ids: list[int] | None = None) -> list[Paper]:
    q = db.query(Paper)
    if paper_ids:
        q = q.filter(Paper.id.in_(paper_ids))
    elif collection_id is not None:
        q = q.filter(Paper.id.in_(db.query(CollectionPaper.paper_id).filter(CollectionPaper.collection_id == collection_id)))
    return q.order_by(Paper.year.asc().nullslast(), Paper.id.asc()).all()


def _papers_with_evidence(papers: list[Paper], extractions: list[Extraction]) -> set[int]:
    ids = {e.paper_id for e in extractions}
    for p in papers:
        if p.parse_status == "parsed" or (p.abstract and len(p.abstract) > 80):
            ids.add(p.id)
    return ids


def _find_quote(db: Session, paper_id: int, phrase: str) -> dict[str, Any] | None:
    low = phrase.lower()
    for sec in db.query(Section).filter(Section.paper_id == paper_id).order_by(Section.ordinal.asc()).all():
        if sec.kind in {"references", "acknowledgements"}:
            continue
        for sent in split_sentences(sec.text):
            if low in sent.text.lower() and 30 <= len(sent.text) <= 500:
                return {"quote": sent.text.strip(), "section_title": sec.title, "page": sec.page_start}
    return None


def discover_gaps(
    db: Session,
    *,
    collection_id: int | None = None,
    paper_ids: list[int] | None = None,
) -> dict[str, Any]:
    papers = _scope_papers(db, collection_id=collection_id, paper_ids=paper_ids)
    paper_by_id = {p.id: p for p in papers}
    paper_ids_scope = [p.id for p in papers]
    if len(papers) == 0:
        return {"scope": {"paper_count": 0}, "disclaimer": DISCLAIMER, "limitation_clusters": [], "candidates": [], "stats": {}}

    limitations = (
        db.query(Extraction)
        .filter(Extraction.paper_id.in_(paper_ids_scope), Extraction.field == "limitations")
        .all()
    )
    future_work = (
        db.query(Extraction)
        .filter(Extraction.paper_id.in_(paper_ids_scope), Extraction.field == "future_work")
        .all()
    )
    eligible_ids = _papers_with_evidence(papers, limitations)
    n_eligible = max(1, len(eligible_ids))
    max_year = max((p.year for p in papers if p.year), default=None)

    # ── A. Limitation clusters ──────────────────────────────────────────────
    theme_evidence: dict[str, list[dict[str, Any]]] = defaultdict(list)
    theme_papers: dict[str, set[int]] = defaultdict(set)
    theme_future: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for ex in limitations:
        p = paper_by_id[ex.paper_id]
        for theme in classify_limitation(f"{ex.evidence_quote} {ex.value}")[:2]:
            theme_evidence[theme].append(
                {"paper_id": p.id, "paper_title": p.title, "year": p.year, "quote": ex.evidence_quote, "section_title": ex.section_title, "page": ex.page, "source_field": "limitations", "confidence": ex.confidence}
            )
            theme_papers[theme].add(p.id)
    for ex in future_work:
        p = paper_by_id[ex.paper_id]
        for theme in classify_limitation(f"{ex.evidence_quote} {ex.value}")[:1]:
            theme_future[theme].append(
                {"paper_id": p.id, "paper_title": p.title, "year": p.year, "quote": ex.evidence_quote, "section_title": ex.section_title, "page": ex.page, "source_field": "future_work", "confidence": ex.confidence}
            )

    candidates: list[dict[str, Any]] = []
    clusters: list[dict[str, Any]] = []
    for theme, evs in theme_evidence.items():
        pids = sorted(theme_papers[theme])
        n = len(pids)
        years = [e["year"] for e in evs if e.get("year") is not None]
        recent = bool(max_year and years and max(years) >= max_year - 2)
        fw = theme_future.get(theme, [])
        fw_papers = {e["paper_id"] for e in fw}
        share = n / n_eligible
        strength = min(0.95, 0.2 + 0.15 * n + (0.05 if recent else 0.0) + min(0.15, 0.05 * len(fw_papers)) + (0.05 if share >= 0.4 else 0.0))
        evidence = sorted(evs, key=lambda e: -(e.get("confidence") or 0))[:5]
        # include one future-work quote if it corroborates
        if fw and all(e["source_field"] != "future_work" for e in evidence):
            evidence.append(sorted(fw, key=lambda e: -(e.get("confidence") or 0))[0])
        kind = "recurring_limitation" if n >= 2 else "single_paper_observation"
        template = _THEME_QUESTIONS.get(theme, ["How can this limitation be addressed on the reported tasks and datasets?"])
        rqs = [q.format(k=theme.lower()) for q in template[:3]]
        if n >= 2:
            summary = (
                f"{n} of {n_eligible} scoped papers with parsed text ({share:.0%}) report limitations related to {theme.lower()}. "
                "This recurring theme is a candidate opportunity for follow-up work."
            )
        else:
            summary = (
                f"One of {n_eligible} scoped papers with parsed text reports a limitation related to {theme.lower()}. "
                "This single-paper signal is an exploratory candidate that may reflect this library's composition rather than a field-wide gap."
            )
        if years:
            span = f"{min(years)}–{max(years)}" if min(years) != max(years) else f"{min(years)}"
            year_note = f" Evidence spans {span}."
        else:
            year_note = " Publication years are not available for all evidence."
        candidates.append(
            {
                "id": _candidate_id(kind, theme),
                "kind": kind,
                "title": f"Recurring limitation — {theme}" if n >= 2 else f"Single-paper limitation signal — {theme}",
                "rationale": (
                    summary
                    + (f" Explicit future-work statements also point to this theme in {len(fw_papers)} paper(s)." if fw_papers else "")
                    + year_note
                ),
                "related_concepts": [theme],
                "supporting_paper_ids": pids,
                "supporting_papers": [{"id": pid, "title": paper_by_id[pid].title, "year": paper_by_id[pid].year} for pid in pids],
                "evidence": evidence,
                "evidence_strength": round(strength, 2),
                "confidence_label": _confidence_label(strength),
                "suggested_research_questions": rqs,
            }
        )
        clusters.append(
            {
                "theme": theme,
                "paper_count": n,
                "share": round(share, 3),
                "evidence_count": len(evs),
                "future_work_mentions": len(fw),
                "paper_ids": pids,
                "sample_quotes": [{"paper_id": e["paper_id"], "paper_title": e["paper_title"], "quote": e["quote"], "section_title": e["section_title"], "page": e["page"]} for e in evidence[:3]],
            }
        )
    clusters.sort(key=lambda c: (-c["paper_count"], c["theme"]))

    # ── Concept graph from evidence-backed edges ────────────────────────────
    edges = (
        db.query(GraphEdge)
        .filter(GraphEdge.paper_id.in_(paper_ids_scope), GraphEdge.relation.in_(["USES_METHOD", "USES_DATASET", "HAS_TOPIC", "STUDIES"]))
        .all()
    )
    concept_papers: dict[str, set[int]] = defaultdict(set)
    concept_type: dict[str, str] = {}
    concept_evidence: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for e in edges:
        key = e.target_id
        concept_papers[key].add(e.paper_id)
        concept_type[key] = e.target_type
        if len(concept_evidence[key]) < 3:
            p = paper_by_id.get(e.paper_id)
            quote = e.evidence_quote
            if not quote and p is not None:
                quote = f"Title: {p.title}"
            concept_evidence[key].append({"paper_id": e.paper_id, "paper_title": p.title if p else "", "quote": quote, "section_title": e.section_title, "page": e.page, "source_field": e.relation.lower()})

    label = {e.target_id: e.target_label for e in edges}
    eligible_concepts = {k: v & eligible_ids for k, v in concept_papers.items()}
    min_freq = 2 if n_eligible >= 4 else 1
    frequent = {k: v for k, v in eligible_concepts.items() if len(v) >= min_freq}

    # ── B. Under-explored combinations ──────────────────────────────────────
    allowed_pairs = {("method", "method"), ("method", "dataset"), ("method", "topic"), ("dataset", "topic")}
    keys = sorted(frequent.keys(), key=lambda k: (-len(frequent[k]), k))
    combo_candidates: list[dict[str, Any]] = []
    seen_pairs: set[tuple[str, str]] = set()
    usage: Counter[str] = Counter()
    for i, k1 in enumerate(keys):
        for k2 in keys[i + 1 :]:
            t1, t2 = concept_type.get(k1), concept_type.get(k2)
            if (t1, t2) not in allowed_pairs and (t2, t1) not in allowed_pairs:
                continue
            if usage[k1] >= 2 or usage[k2] >= 2:
                continue
            both = frequent[k1] & frequent[k2]
            if len(both) > 0:
                continue
            f1, f2 = len(frequent[k1]), len(frequent[k2])
            if t1 == "topic" or t2 == "topic":
                # keep topic-driven suggestions conservative: both sides must be recurrent
                if min(f1, f2) < 3:
                    continue
            strength = min(0.6, 0.2 + 0.07 * (f1 + f2) + (0.05 if min(f1, f2) >= 3 else 0.0))
            pair_key = (k1, k2)
            if pair_key in seen_pairs:
                continue
            seen_pairs.add(pair_key)
            labels = (label.get(k1, k1), label.get(k2, k2))
            evidence = concept_evidence[k1][:2] + concept_evidence[k2][:2]
            combo_candidates.append(
                {
                    "id": _candidate_id("unexplored_combination", f"{k1}+{k2}"),
                    "kind": "unexplored_combination",
                    "title": f"Combine {labels[0]} with {labels[1]}",
                    "rationale": (
                        f"{labels[0]} appears in {f1} scoped paper(s) and {labels[1]} in {f2}, but no paper in this library uses both together. "
                        "This co-absence may indicate an unexplored combination — or simply a combination studied outside this library."
                    ),
                    "related_concepts": [labels[0], labels[1]],
                    "supporting_paper_ids": sorted(frequent[k1] | frequent[k2]),
                    "supporting_papers": [{"id": pid, "title": paper_by_id[pid].title, "year": paper_by_id[pid].year} for pid in sorted(frequent[k1] | frequent[k2])],
                    "evidence": evidence,
                    "evidence_strength": round(strength, 2),
                    "confidence_label": _confidence_label(strength),
                    "suggested_research_questions": [
                        f"What does {labels[1]} contribute when integrated with {labels[0]}, and on which tasks?",
                        f"Which failure modes emerge when {labels[0]} and {labels[1]} are combined that neither exhibits alone?",
                        f"Is there a published system combining {labels[0]} and {labels[1]}? (external search required before claiming novelty)",
                    ],
                }
            )
            usage[k1] += 1
            usage[k2] += 1
            if len(combo_candidates) >= 24:
                break
        if len(combo_candidates) >= 24:
            break
    combo_candidates.sort(key=lambda c: (-c["evidence_strength"], c["title"]))
    candidates.extend(combo_candidates[:5])

    # ── C. Under-explored datasets ──────────────────────────────────────────
    if n_eligible >= 4:
        dataset_keys = [k for k, t in concept_type.items() if t == "dataset" and len(eligible_concepts.get(k, set())) == 1]
        for k in dataset_keys[:3]:
            pids = sorted(eligible_concepts[k])
            p = paper_by_id.get(pids[0])
            if p is None:
                continue
            freq_counts = sorted((len(v) for kk, v in eligible_concepts.items() if concept_type.get(kk) == "dataset"), reverse=True)
            top = freq_counts[0] if freq_counts else 0
            strength = 0.32
            candidates.append(
                {
                    "id": _candidate_id("underexplored_dataset", k),
                    "kind": "underexplored_dataset",
                    "title": f"Evaluation coverage — {label.get(k, k)} is used by only one paper in this library",
                    "rationale": (
                        f"{label.get(k, k)} appears in 1 of {n_eligible} eligible papers, while the most-used dataset in scope appears in {top}. "
                        "Low usage inside this library may reflect a genuine evaluation gap or simply the library's composition."
                    ),
                    "related_concepts": [label.get(k, k)],
                    "supporting_paper_ids": pids,
                    "supporting_papers": [{"id": p.id, "title": p.title, "year": p.year}],
                    "evidence": concept_evidence[k][:2],
                    "evidence_strength": strength,
                    "confidence_label": _confidence_label(strength),
                    "suggested_research_questions": [
                        f"How do the library's main methods perform on {label.get(k, k)} compared with the datasets they are usually evaluated on?",
                        f"Does {label.get(k, k)} stress-test assumptions that the commonly used benchmarks do not?",
                    ],
                }
            )

    # ── D. Emerging concepts (recent, small cluster) ────────────────────────
    if max_year is not None and n_eligible >= 4:
        emerging: list[dict[str, Any]] = []
        for k, pids in eligible_concepts.items():
            t = concept_type.get(k)
            if t not in {"method", "topic", "dataset"}:
                continue
            if not (2 <= len(pids) <= max(4, int(math.ceil(0.3 * n_eligible)))):
                continue
            years = [paper_by_id[pid].year for pid in pids if paper_by_id[pid].year]
            if len(years) != len(pids) or min(years) < max_year - 2:
                continue
            strength = min(0.6, 0.3 + 0.07 * len(pids) + (0.05 if t == "method" else 0.0))
            ev = []
            for pid in sorted(pids):
                found = _find_quote(db, pid, label.get(k, k).split("(")[0].strip())
                if found:
                    ev.append({"paper_id": pid, "paper_title": paper_by_id[pid].title, "quote": found["quote"], "section_title": found["section_title"], "page": found["page"], "source_field": "text_match"})
            if not ev:
                ev = concept_evidence[k][:2]
            emerging.append(
                {
                    "id": _candidate_id("emerging_concept", k),
                    "kind": "emerging_concept",
                    "title": f"Emerging {'method' if t == 'method' else 'topic'} — {label.get(k, k)} ({min(years)}–{max(years)})",
                    "rationale": (
                        f"All {len(pids)} papers in scope mentioning {label.get(k, k)} were published in {min(years)}–{max(years)}, "
                        f"the most recent window of this library (latest year {max_year}). Recent but thinly covered: monitor or probe this direction."
                    ),
                    "related_concepts": [label.get(k, k)],
                    "supporting_paper_ids": sorted(pids),
                    "supporting_papers": [{"id": pid, "title": paper_by_id[pid].title, "year": paper_by_id[pid].year} for pid in sorted(pids)],
                    "evidence": ev[:3],
                    "evidence_strength": round(strength, 2),
                    "confidence_label": _confidence_label(strength),
                    "suggested_research_questions": [
                        f"What established baselines has {label.get(k, k)} been compared against?",
                        f"Which datasets and metrics beyond those in the {len(pids)} recent paper(s) should be used to evaluate {label.get(k, k)}?",
                    ],
                }
            )
            if len(emerging) >= 12:
                break
        emerging.sort(key=lambda c: (-c["evidence_strength"], c["title"]))
        candidates.extend(emerging[:3])

    candidates.sort(key=lambda c: (-c["evidence_strength"], c["kind"], c["title"]))
    # keep top 12 overall with deterministic ordering
    candidates = candidates[:12]

    stats = {
        "eligible_papers": n_eligible,
        "papers_with_limitations": len({e.paper_id for e in limitations}),
        "limitation_items": len(limitations),
        "future_work_items": len(future_work),
        "concepts": len(concept_papers),
        "frequent_concepts": len(frequent),
        "candidates": len(candidates),
        "latest_year": max_year,
    }
    return {
        "scope": {"paper_count": len(papers), "paper_ids": paper_ids_scope, "collection_id": collection_id},
        "disclaimer": DISCLAIMER,
        "limitation_clusters": clusters,
        "candidates": candidates,
        "stats": stats,
    }
