"""Heuristic reference-list parsing for PDFs without API-provided references."""

from __future__ import annotations

import re
from typing import Any

DOI_RE = re.compile(r"\b10\.\d{4,9}/[^\s\"'<>,;)\]]+", re.IGNORECASE)
ARXIV_RE = re.compile(r"arXiv[:\s]+(\d{4}\.\d{4,5}|[a-z\-]+(?:\.[A-Z]{2})?/\d{7})", re.IGNORECASE)
YEAR_RE = re.compile(r"\b(19[5-9]\d|20[0-4]\d)\b")
_ENTRY_NUM_RE = re.compile(r"(?m)^\s*(?:\[(\d{1,3})\]|(\d{1,3})\.)\s+")
_QUOTED_TITLE_RE = re.compile(r"[\"“]([^\"”]{12,250})[\"”]")
_INITIALS_RE = re.compile(r"(?:^|[\s,])[A-Z]\.(?:\s*[A-Z]\.)?")
_VENUE_START = ("in proceedings", "in proc", "proceedings of", "arxiv", "http", "doi", "pp.", "vol.", "vol ", "no.", "press", "preprint")


def _looks_like_authors(segment: str) -> bool:
    if len(_INITIALS_RE.findall(segment)) >= 2:
        return True
    commas = segment.count(",")
    words = segment.split()
    if commas >= 2 and len(words) <= 30:
        return True
    return False


def parse_reference_entry(raw: str) -> dict[str, Any]:
    raw = " ".join(raw.split())
    year_match = None
    for m in YEAR_RE.finditer(raw):
        year_match = m
    year = int(year_match.group(1)) if year_match else None

    doi_match = DOI_RE.search(raw)
    doi = doi_match.group(0).rstrip(".").lower() if doi_match else None
    arxiv_match = ARXIV_RE.search(raw)
    arxiv_id = arxiv_match.group(1) if arxiv_match else None

    title: str | None = None
    q = _QUOTED_TITLE_RE.search(raw)
    if q:
        title = q.group(1).strip(" .")
    else:
        cleaned = raw
        if doi:
            cleaned = cleaned.replace(doi, " ")
        cleaned = ARXIV_RE.sub(" ", cleaned)
        cleaned = re.sub(r"https?://\S+", " ", cleaned)
        # Author block usually ends at the year or the first period after initials
        segments = re.split(r"(?<=[.!?])\s+", cleaned)
        for seg in segments:
            seg_clean = seg.strip(" .,;:")
            if len(seg_clean) < 18 or len(seg_clean) > 240:
                continue
            low = seg_clean.lower()
            if any(low.startswith(v) for v in _VENUE_START):
                continue
            if _looks_like_authors(seg_clean):
                continue
            # Skip segments that are just author names followed by year
            if YEAR_RE.fullmatch(seg_clean.strip()):
                continue
            title = seg_clean
            break

    authors_text = None
    first_period = raw.find(". ")
    if 5 < first_period <= 220:
        candidate = raw[:first_period].strip()
        if _looks_like_authors(candidate) or "," in candidate:
            authors_text = candidate

    return {
        "raw_reference": raw[:2000],
        "title": title,
        "authors_text": authors_text,
        "year": year,
        "venue": None,
        "doi": doi,
        "arxiv_id": arxiv_id,
    }


def parse_reference_list(text: str) -> list[dict[str, Any]]:
    """Split a references block into entries (numbered, bracketed or blank-line separated)."""
    text = (text or "").strip()
    if len(text) < 40:
        return []
    matches = list(_ENTRY_NUM_RE.finditer(text))
    entries: list[str] = []
    if len(matches) >= 3:
        nums = [int(m.group(1) or m.group(2)) for m in matches]
        # Must look like a real numbered sequence
        if len(set(nums)) >= max(3, int(0.7 * len(nums))):
            for i, m in enumerate(matches):
                end = matches[i + 1].start() if i + 1 < len(matches) else len(text)
                entry = text[m.end() : end].strip()
                if len(entry) >= 30:
                    entries.append(entry)
    if not entries:
        # Blank-line separated blocks, else split on lines starting with an author-like pattern
        blocks = [b.strip() for b in re.split(r"\n\s*\n", text) if b.strip()]
        blocks = [b for b in blocks if len(b) >= 40]
        if len(blocks) >= 2:
            entries = blocks
        else:
            lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
            current: list[str] = []
            for ln in lines:
                starts_new = bool(re.match(r"^[A-Z][A-Za-z\-']+,\s*(?:[A-Z]\.|[A-Z][a-z]+)", ln)) or bool(
                    re.match(r"^\[\d+\]", ln)
                )
                if starts_new and len(" ".join(current)) > 60:
                    entries.append(" ".join(current))
                    current = [ln]
                else:
                    current.append(ln)
            if current:
                entries.append(" ".join(current))

    parsed: list[dict[str, Any]] = []
    for entry in entries[:150]:
        item = parse_reference_entry(entry)
        if len(item["raw_reference"]) >= 25:
            parsed.append(item)
    return parsed
