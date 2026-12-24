"""Nine-slot structured paper analysis with sentence-level provenance.

The extractor is deterministic (cue phrases + section priors + lexicons) so it
can be evaluated reproducibly. Every item is a verbatim sentence (or a set of
named entities found in a verbatim sentence); nothing is paraphrased or invented.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from app.extraction.lexicon import (
    DATASET_PATTERNS,
    FIELD_CUES,
    NON_CONTENT_SECTIONS,
    SECTION_PRIORS,
    STOPWORDS,
    find_datasets,
    find_methods,
    find_metrics,
)
from app.pipelines.pdf_parser import ParsedPage
from app.pipelines.sections import split_sentences

FIELDS: list[str] = [
    "problem_statement",
    "hypothesis",
    "contribution",
    "methodology",
    "datasets",
    "metrics",
    "findings",
    "limitations",
    "future_work",
]

TOP_K: dict[str, int] = {
    "problem_statement": 2,
    "hypothesis": 2,
    "contribution": 4,
    "methodology": 4,
    "datasets": 4,
    "metrics": 3,
    "findings": 5,
    "limitations": 4,
    "future_work": 3,
}

MIN_SCORE = 0.5
MIN_SCORE_BY_FIELD = {"hypothesis": 0.55, "problem_statement": 0.5, "contribution": 0.5}


@dataclass
class TextSection:
    title: str
    kind: str
    text: str
    char_start: int = 0
    char_end: int | None = None
    page_start: int | None = None
    ordinal: int = 0


@dataclass
class AnalysisOutput:
    fields: dict[str, list[dict[str, Any]]] = field(default_factory=lambda: {f: [] for f in FIELDS})
    methods: list[dict[str, Any]] = field(default_factory=list)
    datasets: list[dict[str, Any]] = field(default_factory=list)
    metrics: list[str] = field(default_factory=list)
    keyphrases: list[dict[str, Any]] = field(default_factory=list)

    def missing_fields(self) -> list[str]:
        return [f for f in FIELDS if not self.fields.get(f)]


def _page_for(pages: list[ParsedPage] | None, offset: int, fallback: int | None) -> int | None:
    if not pages:
        return fallback
    for page in pages:
        if page.start <= offset <= page.end + 1:
            return page.number
    if offset < pages[0].start:
        return pages[0].number
    return pages[-1].number


_TOKEN_RE = re.compile(r"[a-z0-9]+")


def _tokens(text: str) -> set[str]:
    return set(_TOKEN_RE.findall(text.lower()))


def _jaccard(a: set[str], b: set[str]) -> float:
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


def _best_cue(sentence_lower: str, cues: list[tuple[str, float]]) -> tuple[float, str | None]:
    best = 0.0
    best_phrase: str | None = None
    for phrase, weight in cues:
        if weight > best and phrase in sentence_lower:
            best = weight
            best_phrase = phrase
    return best, best_phrase


_DIGIT_RE = re.compile(r"\d")
_TABLE_START_RE = re.compile(r"^(?:table|figure|fig\.|algorithm)\s+\d+", re.IGNORECASE)


def _entity_sentences(content_sections: list[TextSection], pages: list[ParsedPage] | None) -> list[dict[str, Any]]:
    """All sentences in content sections (no length floor beyond usability) for entity mentions.

    Named entities (methods, datasets, metrics) are often introduced in short
    sentences such as "We evaluate with nDCG on SciFact." which are too terse for
    the field-level evidence pool; scanning a wider sentence set keeps entity
    recall high without lowering the bar for evidence quotes.
    """
    out: list[dict[str, Any]] = []
    for sec in content_sections:
        for sent in split_sentences(sec.text, base_offset=sec.char_start):
            text = sent.text.strip()
            if len(text) < 12 or len(text) > 900:
                continue
            if _TABLE_START_RE.match(text):
                continue
            if sum(c.isalpha() for c in text) < 8:
                continue
            out.append(
                {
                    "text": text,
                    "start": sent.start,
                    "end": sent.end,
                    "section_title": sec.title,
                    "section_kind": sec.kind,
                    "page": _page_for(pages, sent.start, sec.page_start),
                }
            )
    return out


def _usable_sentence(text: str) -> bool:
    s = text.strip()
    if len(s) < 35 or len(s) > 900:
        return False
    if _TABLE_START_RE.match(s):
        return False
    letters = sum(c.isalpha() for c in s)
    if letters < 20:
        return False
    if _DIGIT_RE.search(s) and sum(c.isdigit() for c in s) / max(1, len(s)) > 0.35:
        return False
    return True


def _capitalize_sentence(text: str) -> str:
    text = " ".join(text.split())
    if not text:
        return text
    return text[0].upper() + text[1:] if text[0].islower() else text


def analyze_paper(
    title: str,
    abstract: str | None,
    sections: list[TextSection],
    pages: list[ParsedPage] | None = None,
) -> AnalysisOutput:
    out = AnalysisOutput()
    content_sections = [s for s in sections if s.kind not in NON_CONTENT_SECTIONS and s.text.strip()]

    # Build sentence pool
    pool: list[dict[str, Any]] = []
    for sec in content_sections:
        for sent in split_sentences(sec.text, base_offset=sec.char_start):
            if not _usable_sentence(sent.text):
                continue
            pool.append(
                {
                    "text": sent.text.strip(),
                    "start": sent.start,
                    "end": sent.end,
                    "section_title": sec.title,
                    "section_kind": sec.kind,
                    "page": _page_for(pages, sent.start, sec.page_start),
                }
            )

    # Fallback when there are no sections but an abstract exists
    if not pool and abstract:
        for sent in split_sentences(abstract, base_offset=0):
            if _usable_sentence(sent.text):
                pool.append(
                    {
                        "text": sent.text.strip(),
                        "start": sent.start,
                        "end": sent.end,
                        "section_title": "Abstract",
                        "section_kind": "abstract",
                        "page": None,
                    }
                )

    # Candidates per field
    for fld in FIELDS:
        cues = FIELD_CUES[fld]
        priors = SECTION_PRIORS.get(fld, {})
        scored: list[dict[str, Any]] = []
        for sent in pool:
            low = sent["text"].lower()
            cue_score, phrase = _best_cue(low, cues)
            prior = priors.get(sent["section_kind"], 0.0)
            extra = 0.0
            if fld == "datasets":
                if find_datasets(sent["text"]):
                    extra = 0.3
            elif fld == "metrics":
                if find_metrics(sent["text"]):
                    extra = 0.3
            elif fld == "methodology":
                if find_methods(sent["text"]):
                    extra = 0.15
            score = min(0.98, cue_score + prior + extra)
            threshold = MIN_SCORE_BY_FIELD.get(fld, MIN_SCORE)
            if extra > 0 and fld in {"datasets", "metrics"}:
                score = max(score, 0.55 + prior)
            if score < threshold or (cue_score == 0 and extra == 0):
                continue
            # "future work" mentions must not become limitation claims in a future-work section
            if fld == "limitations" and sent["section_kind"] == "future_work":
                continue
            if fld in {"problem_statement", "contribution"} and sent["section_kind"] == "references":
                continue
            scored.append({**sent, "score": round(score, 2), "matched_cue": phrase})
        scored.sort(key=lambda s: (-s["score"], s["start"]))
        selected: list[dict[str, Any]] = []
        selected_tokens: list[set[str]] = []
        for cand in scored:
            toks = _tokens(cand["text"])
            if any(_jaccard(toks, prev) > 0.55 for prev in selected_tokens):
                continue
            selected.append(cand)
            selected_tokens.append(toks)
            if len(selected) >= TOP_K[fld]:
                break
        for idx, cand in enumerate(selected):
            out.fields[fld].append(_to_item(fld, cand, idx))

    # Entity extraction with provenance (first occurrence per entity)
    seen_methods: set[str] = set()
    seen_datasets: set[str] = set()
    metric_names: list[str] = []
    lexicon_dataset_names = {name for name, _ in DATASET_PATTERNS}

    for sent in (_entity_sentences(content_sections, pages) or pool):
        text = sent["text"]
        for name in find_methods(text):
            if name in seen_methods:
                continue
            seen_methods.add(name)
            out.methods.append(
                {
                    "name": name,
                    "evidence_quote": text,
                    "section_title": sent["section_title"],
                    "page": sent["page"],
                    "confidence": 0.75,
                }
            )
        lex_hits = [name for name, pat in DATASET_PATTERNS if pat.search(text)]
        for name in find_datasets(text):
            if name in seen_datasets:
                continue
            seen_datasets.add(name)
            out.datasets.append(
                {
                    "name": name,
                    "evidence_quote": text,
                    "section_title": sent["section_title"],
                    "page": sent["page"],
                    "confidence": 0.8 if name in lexicon_dataset_names else 0.55,
                }
            )
        for name in find_metrics(text):
            if name not in metric_names:
                metric_names.append(name)

    out.metrics = metric_names
    out.keyphrases = extract_keyphrases(title, abstract)
    return out


def _to_item(fld: str, cand: dict[str, Any], ordinal: int) -> dict[str, Any]:
    text = _capitalize_sentence(cand["text"])
    value = text
    if fld == "datasets":
        names = find_datasets(cand["text"])
        if names:
            value = ", ".join(names)
    elif fld == "metrics":
        names = find_metrics(cand["text"])
        if names:
            value = ", ".join(names)
    return {
        "value": value,
        "evidence_quote": cand["text"],
        "section_title": cand["section_title"],
        "page": cand["page"],
        "char_start": cand["start"],
        "char_end": cand["end"],
        "confidence": float(cand["score"]),
        "method": "rule",
        "ordinal": ordinal,
    }


# ── Keyphrase extraction (RAKE-inspired, corpus-free) ────────────────────────

_PHRASE_RE = re.compile(r"[A-Za-z][A-Za-z0-9\-]{1,}")


def extract_keyphrases(title: str | None, abstract: str | None, *, top_k: int = 8) -> list[dict[str, Any]]:
    """Frequency/position-scored keyphrases from title + abstract."""
    title = title or ""
    abstract = abstract or ""
    full = f"{title}. {abstract}".strip()
    if len(full) < 20:
        return []
    title_low = title.lower()

    uni: dict[str, int] = {}
    bi: dict[str, int] = {}
    surfaces: dict[str, str] = {}
    for match in _PHRASE_RE.finditer(full):
        raw = match.group(0)
        low = raw.lower().strip("-")
        if len(low) < 3 or low in STOPWORDS or low.isdigit():
            continue
        surfaces.setdefault(low, raw if raw[0].isupper() or raw.isupper() else low)
        uni[low] = uni.get(low, 0) + 1

    words = [(m.group(0).lower(), m.start()) for m in _PHRASE_RE.finditer(full)]
    for i in range(len(words) - 1):
        w1, pos1 = words[i]
        w2, pos2 = words[i + 1]
        if pos2 != pos1 + len(w1):  # must be adjacent tokens
            if full[pos1 + len(w1) : pos2].strip() not in {" ", "-"}:
                continue
        if w1 in STOPWORDS or w2 in STOPWORDS or len(w1) < 3 or len(w2) < 3:
            continue
        bigram = f"{w1} {w2}"
        bi[bigram] = bi.get(bigram, 0) + 1
        surfaces.setdefault(bigram, f"{surfaces.get(w1, w1)} {surfaces.get(w2, w2)}")

    scored: list[tuple[float, str]] = []
    for phrase, count in bi.items():
        if count < 2 and phrase not in title_low:
            continue
        score = count * 1.6 + (2.0 if phrase in title_low else 0.0)
        scored.append((score, phrase))
    for phrase, count in uni.items():
        if count >= 2 or phrase in title_low:
            score = count * 1.0 + (1.5 if phrase in title_low else 0.0)
            scored.append((score, phrase))
    scored.sort(key=lambda t: (-t[0], t[1]))

    chosen: list[dict[str, Any]] = []
    chosen_phrases: list[str] = []
    for score, phrase in scored:
        if any(phrase == c or (phrase in c) or (c in phrase) for c in chosen_phrases):
            continue
        if phrase in STOPWORDS:
            continue
        pg = _tokens(phrase)
        if any(_jaccard(pg, _tokens(c)) > 0.6 for c in chosen_phrases):
            continue
        display = surfaces.get(phrase, phrase)
        # Title-case phrases that are not acronyms
        if display.islower():
            display = " ".join(w.capitalize() for w in display.split())
        chosen.append({"name": phrase, "display_name": display, "score": round(float(score), 3)})
        chosen_phrases.append(phrase)
        if len(chosen) >= top_k:
            break
    return chosen
