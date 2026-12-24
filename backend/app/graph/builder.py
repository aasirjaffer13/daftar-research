"""Knowledge-graph construction with stored evidence for every edge.

Edge rules (all deterministic, all provenance-bearing):
* AUTHORED_BY      paper → author        metadata
* STUDIES          paper → topic         title keyphrases (primary topics)
* HAS_TOPIC        paper → topic         other extracted/external topics
* USES_METHOD      paper → method        lexicon match in a body sentence
* USES_DATASET     paper → dataset       lexicon / pattern match in a body sentence
* HAS_LIMITATION   paper → limitation    extracted limitation → theme classification
* CITES            paper → paper         resolved reference (DOI or normalized title match)
* EXTENDS          paper → paper         extension cue + reference marker to a library paper
* IMPROVES         paper → paper         improvement cue + reference marker to a library paper
* CONTRADICTS      paper → paper         contradiction cue + reference marker to a library paper
"""

from __future__ import annotations

import re
from typing import Any

from sqlalchemy import delete
from sqlalchemy.orm import Session

from app.db.models import Citation, GraphEdge, Paper
from app.extraction.lexicon import classify_limitation
from app.extraction.paper_analysis import TextSection
from app.pipelines.pdf_parser import ParsedPage
from app.pipelines.sections import split_sentences

SLUG_RE = re.compile(r"[^a-z0-9]+")

EXTENDS_CUES = [
    "extends ", "extend ", "extended ", "extending ", "builds on", "build on", "builds upon", "build upon",
    "follows the work", "following ", "based on the work", "inspired by",
]
IMPROVES_CUES = [
    "improves upon", "improve upon", "improves over", "improve over", "improved upon", "outperforms",
    "outperform", "surpasses", "surpass", "better than", "advances over", "advance over",
]
CONTRADICTS_CUES = [
    "contradict", "conflicts with", "conflict with", "in contrast to", "contrary to", "disagree with",
    "challenges the finding", "challenge the finding", "challenges the claim", "refutes", "opposite of",
]
SKIP_GRAPH_SECTIONS = {"references", "acknowledgements", "front_matter"}


def slugify(text: str, max_len: int = 80) -> str:
    return SLUG_RE.sub("-", text.lower()).strip("-")[:max_len] or "unknown"


def norm_title(title: str) -> str:
    return " ".join(re.findall(r"[a-z0-9]+", (title or "").lower()))


def _node(kind: str, label: str) -> tuple[str, str]:
    return f"{kind}:{slugify(label)}", label


def _edge(
    paper_id: int,
    source_type: str,
    source_id: str,
    source_label: str,
    target_type: str,
    target_id: str,
    target_label: str,
    relation: str,
    *,
    evidence_quote: str | None = None,
    section_title: str | None = None,
    page: int | None = None,
    confidence: float = 0.5,
    method: str = "cue",
) -> dict[str, Any]:
    return {
        "paper_id": paper_id,
        "source_type": source_type,
        "source_id": source_id,
        "source_label": source_label[:250],
        "target_type": target_type,
        "target_id": target_id,
        "target_label": target_label[:250],
        "relation": relation,
        "evidence_quote": evidence_quote,
        "section_title": section_title,
        "page": page,
        "confidence": float(confidence),
        "method": method,
    }


_REF_NUM_RE = re.compile(r"\[(\d{1,3}(?:\s*[,\-–]\s*\d{1,3})*)\]")
_AUTHOR_YEAR_RE = re.compile(r"([A-Z][a-zA-Z\-]{2,})(?:\s+et\s+al\.?)?[,\s]+\(?((?:19|20)\d{2})\)?")
_RANGE_RE = re.compile(r"(\d+)\s*[-–]\s*(\d+)")


class ReferenceResolver:
    """Maps in-text citation markers to reference entries and library papers."""

    def __init__(self, citations: list[Citation], library: dict[str, Any]) -> None:
        self.citations = sorted(citations, key=lambda c: c.ordinal)
        self.by_ordinal = {c.ordinal: c for c in self.citations}
        self.paper_ids = {c.resolved_paper_id for c in self.citations if c.resolved_paper_id}
        self.library_doi: dict[str, int] = library.get("doi", {})
        self.library_title: dict[str, int] = library.get("title", {})
        self.library_titles_long: list[tuple[str, int]] = library.get("titles_long", [])
        # author surname + year index for author-year markers
        self.author_year: dict[tuple[str, int], list[Citation]] = {}
        for c in self.citations:
            year = c.year
            if year is None and c.raw_reference:
                m = re.search(r"((?:19|20)\d{2})", c.raw_reference)
                year = int(m.group(1)) if m else None
            if year and c.authors_text:
                surname = _first_surname(c.authors_text)
                if surname:
                    self.author_year.setdefault((surname.lower(), year), []).append(c)
            elif year and c.raw_reference:
                m = re.match(r"\s*([A-Z][a-zA-Z\-]{2,})", c.raw_reference)
                if m:
                    self.author_year.setdefault((m.group(1).lower(), year), []).append(c)

    def resolve_target(self, citation: Citation) -> int | None:
        if citation.resolved_paper_id:
            return citation.resolved_paper_id
        if citation.doi and citation.doi.lower() in self.library_doi:
            return self.library_doi[citation.doi.lower()]
        nt = norm_title(citation.title or "")
        if nt and nt in self.library_title:
            return self.library_title[nt]
        if len(nt) > 25:
            for long_title, pid in self.library_titles_long:
                if nt in long_title or long_title in nt:
                    return pid
        return None

    def markers_to_targets(self, sentence: str) -> list[int]:
        targets: list[int] = []
        citations: list[Citation] = []
        for m in _REF_NUM_RE.finditer(sentence):
            inner = m.group(1)
            nums: list[int] = []
            for part in re.split(r"\s*,\s*", inner):
                rng = _RANGE_RE.fullmatch(part.strip())
                if rng:
                    a, b = int(rng.group(1)), int(rng.group(2))
                    if 0 < a <= b <= a + 15:
                        nums.extend(range(a, b + 1))
                elif part.strip().isdigit():
                    nums.append(int(part.strip()))
            for n in nums:
                cit = self.by_ordinal.get(n - 1)
                if cit is not None:
                    citations.append(cit)
        for m in _AUTHOR_YEAR_RE.finditer(sentence):
            surname, year = m.group(1).lower(), int(m.group(2))
            citations.extend(self.author_year.get((surname, year), [])[:2])
        for cit in citations:
            pid = self.resolve_target(cit)
            if pid is not None and pid not in targets:
                targets.append(pid)
        return targets


def _first_surname(authors_text: str) -> str | None:
    text = authors_text.strip()
    if not text:
        return None
    first = re.split(r",|;| and |&", text)[0].strip()
    if not first:
        return None
    if "," in authors_text and " " in first:  # "Smith, J." style
        return first.split()[0]
    token = first.split()[0] if first.split() else None
    if token and len(token) > 2 and token[0].isupper():
        return token
    return None


def build_library_lookup(papers: list[Paper]) -> dict[str, Any]:
    doi_map: dict[str, int] = {}
    arxiv_map: dict[str, int] = {}
    title_map: dict[str, int] = {}
    titles_long: list[tuple[str, int]] = []
    for p in papers:
        if p.doi:
            doi_map[p.doi.lower()] = p.id
        if p.arxiv_id:
            arxiv_map[p.arxiv_id] = p.id
        nt = norm_title(p.title)
        if nt:
            title_map.setdefault(nt, p.id)
            if len(nt) > 25:
                titles_long.append((nt, p.id))
    return {"doi": doi_map, "arxiv": arxiv_map, "title": title_map, "titles_long": titles_long}


def build_edges_for_paper(
    paper: Paper,
    *,
    sections: list[TextSection],
    pages: list[ParsedPage] | None,
    topics: list[dict[str, Any]],
    keyphrases: list[dict[str, Any]],
    methods: list[dict[str, Any]],
    datasets: list[dict[str, Any]],
    limitations: list[dict[str, Any]],
    citations: list[Citation],
    library: dict[str, Any],
    primary_keyphrases: list[str] | None = None,
) -> list[dict[str, Any]]:
    """Pure function returning edge dicts for one paper (no DB writes)."""
    edges: list[dict[str, Any]] = []
    pid = paper.id
    paper_node = f"paper:{pid}"
    paper_label = paper.title or f"Paper {pid}"

    # Authors
    for pa in paper.paper_authors:
        name = pa.author.name
        nid, label = _node("author", name)
        edges.append(_edge(pid, "paper", paper_node, paper_label, "author", nid, label, "AUTHORED_BY", method="metadata", confidence=1.0))

    # Topics: primary keyphrases → STUDIES; rest → HAS_TOPIC
    primary_set = set(primary_keyphrases or [])
    seen_topic_ids: set[str] = set()
    for t in topics:
        name = t.get("display_name") or t.get("name")
        if not name:
            continue
        nid, label = _node("topic", name)
        if nid in seen_topic_ids:
            continue
        seen_topic_ids.add(nid)
        rel = "STUDIES" if (t.get("name") in primary_set or name.lower() in primary_set) else "HAS_TOPIC"
        edges.append(
            _edge(pid, "paper", paper_node, paper_label, "topic", nid, label, rel, method=t.get("source", "keyphrase"), confidence=float(t.get("score", 0.5) or 0.5))
        )
    # Ensure every primary keyphrase has an edge even if not in topics list
    for kp in keyphrases:
        if kp.get("name") in primary_set:
            nid, label = _node("topic", kp.get("display_name") or kp["name"])
            if nid not in seen_topic_ids:
                seen_topic_ids.add(nid)
                edges.append(_edge(pid, "paper", paper_node, paper_label, "topic", nid, label, "STUDIES", method="keyphrase", confidence=float(kp.get("score", 1.0))))

    # Methods
    for m in methods:
        nid, label = _node("method", m["name"])
        edges.append(
            _edge(pid, "paper", paper_node, paper_label, "method", nid, label, "USES_METHOD",
                  evidence_quote=m.get("evidence_quote"), section_title=m.get("section_title"), page=m.get("page"),
                  confidence=float(m.get("confidence", 0.7)), method="lexicon")
        )

    # Datasets
    for d in datasets:
        nid, label = _node("dataset", d["name"])
        edges.append(
            _edge(pid, "paper", paper_node, paper_label, "dataset", nid, label, "USES_DATASET",
                  evidence_quote=d.get("evidence_quote"), section_title=d.get("section_title"), page=d.get("page"),
                  confidence=float(d.get("confidence", 0.7)), method="lexicon")
        )

    # Limitations → themes
    for lim in limitations:
        quote = lim.get("evidence_quote") or lim.get("value") or ""
        themes = classify_limitation(quote)
        for theme in themes[:2]:
            nid, label = _node("limitation", theme)
            edges.append(
                _edge(pid, "paper", paper_node, paper_label, "limitation", nid, label, "HAS_LIMITATION",
                      evidence_quote=quote, section_title=lim.get("section_title"), page=lim.get("page"),
                      confidence=float(lim.get("confidence", 0.5)), method="theme")
            )

    # Citations
    resolver = ReferenceResolver(citations, library)
    for cit in citations:
        target = resolver.resolve_target(cit)
        if target is not None:
            edges.append(
                _edge(pid, "paper", paper_node, paper_label, "paper", f"paper:{target}", f"Paper {target}", "CITES",
                      evidence_quote=cit.raw_reference[:600], section_title="References", confidence=0.9 if cit.doi else 0.78, method="reference_match")
            )

    # Citation-context relations (EXTENDS / IMPROVES / CONTRADICTS)
    for sec in sections:
        if sec.kind in SKIP_GRAPH_SECTIONS:
            continue
        for sent in split_sentences(sec.text, base_offset=sec.char_start):
            text = sent.text.strip()
            if len(text) < 25:
                continue
            if not (_REF_NUM_RE.search(text) or _AUTHOR_YEAR_RE.search(text)):
                continue
            low = text.lower()
            relation: str | None = None
            if any(c in low for c in CONTRADICTS_CUES):
                relation = "CONTRADICTS"
            elif any(c in low for c in EXTENDS_CUES):
                relation = "EXTENDS"
            elif any(c in low for c in IMPROVES_CUES):
                relation = "IMPROVES"
            if relation is None:
                continue
            targets = [t for t in resolver.markers_to_targets(text) if t != pid]
            for target in targets:
                edges.append(
                    _edge(pid, "paper", paper_node, paper_label, "paper", f"paper:{target}", f"Paper {target}", relation,
                          evidence_quote=text[:800], section_title=sec.title, page=sec.page_start,
                          confidence=0.7 if relation != "CONTRADICTS" else 0.6, method="cue")
                )

    # Deduplicate by (source_id, target_id, relation), keeping highest confidence
    dedup: dict[tuple[str, str, str], dict[str, Any]] = {}
    for e in edges:
        key = (e["source_id"], e["target_id"], e["relation"])
        if key not in dedup or e["confidence"] > dedup[key]["confidence"]:
            dedup[key] = e
    return list(dedup.values())


def persist_edges(db: Session, paper_id: int, edges: list[dict[str, Any]]) -> int:
    db.execute(delete(GraphEdge).where(GraphEdge.paper_id == paper_id))
    for e in edges:
        db.add(GraphEdge(**e))
    db.flush()
    return len(edges)


def refresh_paper_labels(db: Session, labels: dict[int, str]) -> None:
    """Keep paper-node labels in sync after renames/imports."""
    for pid, title in labels.items():
        node_id = f"paper:{pid}"
        rows = db.query(GraphEdge).filter(
            ((GraphEdge.source_id == node_id) | (GraphEdge.target_id == node_id))
        ).all()
        for row in rows:
            if row.source_id == node_id:
                row.source_label = title[:250]
            if row.target_id == node_id:
                row.target_label = title[:250]
    db.flush()
