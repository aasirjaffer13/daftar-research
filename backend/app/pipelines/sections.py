"""Scientific section segmentation and sentence-aware chunking.

All offsets are character offsets into the paper's ``full_text`` so that every
chunk and every later extraction can be mapped back to a page.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from app.pipelines.pdf_parser import ParsedPage

# ── Heading classification ────────────────────────────────────────────────────

_EXACT_KIND: dict[str, str] = {
    "abstract": "abstract",
    "summary": "abstract",
    "introduction": "introduction",
    "related work": "related_work",
    "related works": "related_work",
    "literature review": "related_work",
    "background": "related_work",
    "prior work": "related_work",
    "preliminaries": "related_work",
    "method": "method",
    "methods": "method",
    "methodology": "method",
    "approach": "method",
    "our approach": "method",
    "proposed method": "method",
    "proposed approach": "method",
    "proposed model": "method",
    "model": "method",
    "architecture": "method",
    "framework": "method",
    "dataset": "data",
    "datasets": "data",
    "data": "data",
    "experimental setup": "experiments",
    "experiment setup": "experiments",
    "experiments": "experiments",
    "experiment": "experiments",
    "results": "results",
    "experimental results": "results",
    "evaluation": "results",
    "evaluations": "results",
    "results and discussion": "results",
    "experiments and results": "results",
    "results and analysis": "results",
    "ablation study": "results",
    "analysis": "results",
    "discussion": "discussion",
    "limitations": "limitations",
    "limitation": "limitations",
    "threats to validity": "limitations",
    "conclusion": "conclusion",
    "conclusions": "conclusion",
    "concluding remarks": "conclusion",
    "conclusion and future work": "conclusion",
    "future work": "future_work",
    "references": "references",
    "reference": "references",
    "bibliography": "references",
    "acknowledgments": "acknowledgements",
    "acknowledgements": "acknowledgements",
    "appendix": "appendix",
}

# Ordered: more specific phrases first.
_SUBSTRING_KIND: list[tuple[str, str]] = [
    ("related work", "related_work"),
    ("literature review", "related_work"),
    ("limitation", "limitations"),
    ("threats to validity", "limitations"),
    # "Limitations and Future Work" must map to limitations so limitation claims
    # are not discarded by the future-work exclusion in the extractor.
    ("future work", "future_work"),
    ("future direction", "future_work"),
    ("experimental setup", "experiments"),
    ("experiment", "experiments"),
    ("result", "results"),
    ("evaluation", "results"),
    ("ablation", "results"),
    ("dataset", "data"),
    ("method", "method"),
    ("approach", "method"),
    ("architecture", "method"),
    ("model", "method"),
    ("discussion", "discussion"),
    ("conclusion", "conclusion"),
    ("introduction", "introduction"),
    ("background", "related_work"),
    ("reference", "references"),
    ("bibliography", "references"),
    ("appendix", "appendix"),
    ("acknowledg", "acknowledgements"),
    ("abstract", "abstract"),
]

_NUMBERED = re.compile(r"^(?P<num>(?:\d{1,2}|[IVXLC]{1,5})(?:\.\d{1,2}){0,3})\.?\s+(?P<rest>.+)$")
_NOT_HEADING_START = re.compile(r"^[\[\(\d]+\s*[\]\)]?\s*[A-Z][a-z]+,\s")  # citation-like "[1] Smith, J."


def classify_title(title: str) -> str | None:
    """Return a section kind if the line looks like a scientific heading, else None."""
    raw = " ".join(title.strip().split())
    if not raw or len(raw) > 90 or len(raw) < 3:
        return None
    core = raw.rstrip(": ").strip()
    if not core or core.endswith((".", ",", ";")) and not re.match(r"^\d+(\.\d+)*\.?$", core):
        return None
    if _NOT_HEADING_START.match(core):
        return None
    low = core.lower()
    # Strip leading numbering for keyword matching
    m = _NUMBERED.match(core)
    rest = m.group("rest").strip() if m else core
    rest_low = rest.lower().rstrip(": ").strip()
    words = rest_low.split()
    if len(words) > 9 or sum(len(w) for w in words) > 70:
        return None

    if rest_low in _EXACT_KIND:
        return _EXACT_KIND[rest_low]

    has_number = bool(m)
    letters = [c for c in rest if c.isalpha()]
    all_caps = bool(letters) and all(c.isupper() for c in letters)

    if has_number and re.search(r"[.!?]\s+\S", rest):
        # "6.2 Results pass through the span. The best span is ..." is body prose,
        # not a short heading, even though it starts with a section number.
        return None
    all_caps_ok = all_caps and sum(c.isalpha() for c in core) / max(1, len(core)) >= 0.7 and len(words) <= 7

    # keyword substring match — stricter for non-numbered lines
    for needle, kind in _SUBSTRING_KIND:
        if needle in rest_low:
            if has_number:
                return kind
            # Unnumbered lines: only accept if the line is short and title-cased/all-caps,
            # e.g. "Experimental Setup" or "EXPERIMENTAL SETUP".
            if all_caps_ok or (len(words) <= 5 and rest[0].isupper() and not re.search(r"[.!?]", rest)):
                return kind
            return None

    if all_caps_ok and len(core) <= 60:
        return "other"
    if has_number and rest[0].isupper() and not re.search(r"[.!?]", rest) and len(words) <= 8:
        # Numbered short title-case line: "3.2 Our Framework Design"
        if sum(1 for w in rest.split() if w[:1].isupper()) >= max(1, len(words) - 2):
            return "other"
    return None


# ── Section segmentation ─────────────────────────────────────────────────────


@dataclass
class SectionSpan:
    title: str
    kind: str
    ordinal: int
    char_start: int
    char_end: int
    page_start: int | None
    page_end: int | None
    text: str


@dataclass
class _Heading:
    line_start: int
    content_start: int
    title: str
    kind: str
    end_override: int | None = None


_ABSTRACT_RE = re.compile(r"(?im)^\s*(?:abstract|ABSTRACT)\b[\s:.\-\u2014]*")
_ABSTRACT_BOUNDARY_RE = re.compile(
    r"(?im)^\s*(?:index terms|keywords?|key words|(?:1|I)\.?\s+introduction|introduction)\b"
)


def _page_for_offset(pages: list[ParsedPage], offset: int) -> int | None:
    if not pages:
        return None
    for page in pages:
        if page.start <= offset <= page.end + 1:
            return page.number
    if offset < pages[0].start:
        return pages[0].number
    return pages[-1].number


def _iter_lines(text: str):
    offset = 0
    for line in text.splitlines(keepends=True):
        yield offset, offset + len(line), line.rstrip("\n")
        offset += len(line)


def detect_headings(text: str) -> list[_Heading]:
    headings: list[_Heading] = []
    in_references = False
    for start, end, line in _iter_lines(text):
        stripped = line.strip()
        if not stripped:
            continue
        kind = classify_title(stripped)
        if kind is None:
            continue
        if in_references and kind not in {"references", "appendix"}:
            # After the reference list, numbered lines / all-caps are usually not sections
            continue
        content_start = end + 1 if end < len(text) and text[end] == "\n" else end
        headings.append(_Heading(line_start=start, content_start=content_start, title=stripped, kind=kind))
        if kind == "references":
            in_references = True
        elif kind == "appendix":
            in_references = False

    # De-duplicate consecutive duplicate abstract headings
    deduped: list[_Heading] = []
    for h in headings:
        if deduped and h.kind == deduped[-1].kind == "abstract":
            continue
        deduped.append(h)
    return deduped


def _ensure_abstract(text: str, headings: list[_Heading]) -> list[_Heading]:
    if any(h.kind == "abstract" for h in headings):
        return headings
    m = _ABSTRACT_RE.search(text[:3500])
    if not m:
        return headings
    content_start = m.end()
    if content_start >= len(text):
        return headings
    next_heading_start = min((h.line_start for h in headings if h.line_start > m.start()), default=None)
    end_override = None
    if next_heading_start is None:
        b = _ABSTRACT_BOUNDARY_RE.search(text, content_start)
        if b and (b.start() - content_start) >= 120:
            end_override = b.start()
        else:
            end_override = min(content_start + 2200, len(text))
    else:
        if next_heading_start - content_start > 3200:
            b = _ABSTRACT_BOUNDARY_RE.search(text, content_start)
            if b and b.start() < next_heading_start and b.start() - content_start >= 120:
                end_override = b.start()
            else:
                end_override = min(content_start + 2600, next_heading_start)
    virtual = _Heading(
        line_start=m.start(), content_start=content_start, title="Abstract", kind="abstract", end_override=end_override
    )
    return [virtual, *headings]


def segment_sections(full_text: str, pages: list[ParsedPage] | None = None) -> list[SectionSpan]:
    """Split ``full_text`` into sections using heading detection with graceful fallbacks."""
    pages = pages or []
    text = full_text or ""
    if not text.strip():
        return []

    headings = detect_headings(text)
    headings = _ensure_abstract(text, headings)
    headings.sort(key=lambda h: h.line_start)

    # Remove headings that fall inside an explicitly bounded abstract region
    filtered: list[_Heading] = []
    abstract_end: int | None = None
    for h in headings:
        if abstract_end is not None and h.line_start < abstract_end:
            continue
        filtered.append(h)
        abstract_end = h.end_override if h.kind == "abstract" else None
    headings = filtered

    if not headings:
        trimmed = text.strip()
        start = text.find(trimmed)
        return [
            SectionSpan(
                title="Body",
                kind="body",
                ordinal=0,
                char_start=start,
                char_end=start + len(trimmed),
                page_start=_page_for_offset(pages, start),
                page_end=_page_for_offset(pages, start + len(trimmed) - 1),
                text=trimmed,
            )
        ]

    spans: list[SectionSpan] = []

    def add_span(title: str, kind: str, c_start: int, c_end: int) -> None:
        raw = text[c_start:c_end]
        stripped = raw.strip()
        if len(stripped) < 15:
            return
        lead = len(raw) - len(raw.lstrip())
        start = c_start + lead
        end = start + len(stripped)
        spans.append(
            SectionSpan(
                title=title,
                kind=kind,
                ordinal=len(spans),
                char_start=start,
                char_end=end,
                page_start=_page_for_offset(pages, start),
                page_end=_page_for_offset(pages, end - 1),
                text=stripped,
            )
        )

    # Front matter before the first heading
    first = headings[0]
    if first.line_start > 0:
        front = text[: first.line_start].strip()
        if len(front) > 300 and first.kind != "abstract":
            add_span("Front Matter", "front_matter", 0, first.line_start)

    for i, h in enumerate(headings):
        c_start = h.content_start
        next_start = headings[i + 1].line_start if i + 1 < len(headings) else len(text)
        c_end = next_start
        if h.end_override is not None:
            c_end = min(c_end, max(h.end_override, c_start))
        add_span(h.title, h.kind, c_start, c_end)
        if c_end < next_start:
            # Gap left after a bounded abstract: treat as body
            gap = text[c_end:next_start].strip()
            if len(gap) > 300:
                add_span("Body", "body", c_end, next_start)

    # Renumber ordinals
    for idx, span in enumerate(spans):
        span.ordinal = idx
    return spans


# ── Sentence splitting & chunking ───────────────────────────────────────────

_ABBREV = {
    "al", "e.g", "i.e", "fig", "figs", "eq", "eqs", "vs", "etc", "no", "nos", "dr", "prof", "cf",
    "resp", "sec", "secs", "tab", "approx", "min", "max", "ref", "refs", "vol", "pp", "ed", "eds",
    "st", "mr", "ms", "inc", "ltd", "co", "dept", "univ",
}
_BOUNDARY_RE = re.compile(r"[.!?][\"')\]]*\s+")


@dataclass
class Sentence:
    text: str
    start: int
    end: int


def split_sentences(text: str, base_offset: int = 0) -> list[Sentence]:
    """Abbreviation-aware sentence splitter returning offsets into the source text."""
    sentences: list[Sentence] = []
    if not text:
        return sentences
    start = 0
    n = len(text)

    def emit(s: int, e: int) -> None:
        seg = text[s:e]
        if not seg.strip():
            return
        lead = len(seg) - len(seg.lstrip())
        trail = len(seg) - len(seg.rstrip())
        s2, e2 = s + lead, e - trail
        if e2 - s2 >= 2:
            sentences.append(Sentence(text=text[s2:e2], start=base_offset + s2, end=base_offset + e2))

    for m in _BOUNDARY_RE.finditer(text):
        punct = m.start()
        before = text[start:punct]
        token_match = re.search(r"([A-Za-z][A-Za-z.]*)$", before)
        if token_match:
            tok = token_match.group(1).lower().rstrip(".")
            prev_word = token_match.group(1)
            if tok in _ABBREV:
                continue
            if len(prev_word.rstrip(".")) == 1 and prev_word[0].isupper():
                continue  # initials "J. Smith"
            if re.fullmatch(r"(?:[A-Za-z]\.){2,}", prev_word):
                continue
        nxt = text[m.end() : m.end() + 1]
        if nxt and nxt.islower():
            continue
        emit(start, m.end())
        start = m.end()
        if start >= n:
            break
    if start < n:
        emit(start, n)
    # Very long "sentences" (e.g. no punctuation, tables) — split on newlines/semicolons
    result: list[Sentence] = []
    for s in sentences:
        if len(s.text) <= 1200:
            result.append(s)
            continue
        sub_start = 0
        for sub in re.finditer(r"(?:\n+|; )", s.text):
            piece_end = sub.end()
            piece = s.text[sub_start:piece_end].strip()
            if len(piece) >= 2:
                off = s.text.find(piece, sub_start)
                result.append(Sentence(text=piece, start=s.start + off, end=s.start + off + len(piece)))
            sub_start = piece_end
        tail = s.text[sub_start:].strip()
        if len(tail) >= 2:
            off = s.text.find(tail, sub_start)
            result.append(Sentence(text=tail, start=s.start + off, end=s.start + off + len(tail)))
    return result


@dataclass
class ChunkSpan:
    text: str
    char_start: int
    char_end: int
    page: int | None
    ordinal: int


EXCLUDED_KINDS = {"references", "acknowledgements", "front_matter"}


def chunk_section(
    section_text: str,
    section_start: int,
    pages: list[ParsedPage],
    *,
    max_chars: int = 900,
    sentences_per_chunk: int = 3,
    overlap: int = 1,
) -> list[ChunkSpan]:
    """Sentence-window chunking inside one section (never crosses section boundaries)."""
    sents = split_sentences(section_text, base_offset=section_start)
    if not sents:
        return []
    chunks: list[ChunkSpan] = []
    i = 0
    n = len(sents)
    ordinal = 0
    while i < n:
        group: list[Sentence] = []
        length = 0
        j = i
        while j < n and len(group) < sentences_per_chunk:
            candidate = sents[j].text
            if group and length + len(candidate) > max_chars:
                break
            group.append(sents[j])
            length += len(candidate) + 1
            j += 1
        if not group:
            group = [sents[i]]
            j = i + 1
        c_start = group[0].start
        c_end = group[-1].end
        chunks.append(
            ChunkSpan(
                text=section_text[c_start - section_start : c_end - section_start],
                char_start=c_start,
                char_end=c_end,
                page=_page_for_offset(pages, c_start),
                ordinal=ordinal,
            )
        )
        ordinal += 1
        if j >= n:
            break
        next_i = max(i + 1, j - overlap)
        i = next_i
    return chunks
