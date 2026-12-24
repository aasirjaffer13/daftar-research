"""Grounded research assistant over the user's library.

Default mode is *extractive*: answers are composed from verbatim retrieved
sentences with numbered citations. If an LLM endpoint is configured, the
assistant can synthesize an answer, but only with citation markers that map to
the retrieved evidence; otherwise it falls back to the extractive answer.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import NotFoundError
from app.core.logging import get_logger
from app.db.models import Conversation, Message, Paper
from app.extraction.llm import LLMClient, check_citation_markers, llm_enabled
from app.pipelines.sections import split_sentences
from app.retrieval.bm25 import tokenize
from app.schemas.intelligence import AskRequest
from app.schemas.search import SearchFilters, SearchRequest
from app.retrieval.service import search_library

logger = get_logger(__name__)

NO_EVIDENCE_ANSWER = (
    "I could not find indexed passages in your library that address this question. "
    "This does not mean the topic is unstudied — it means the current library does not contain evidence for it. "
    "Try importing relevant papers, rephrasing the question, or widening the paper selection."
)

# Dense cosine similarity on the best passage above which semantic evidence alone
# counts as sufficient. Calibrated per embedding family: the offline hashed-ngram
# vectors live on a lower cosine scale than BGE-family encoders.
DENSE_SUFFICIENCY_THRESHOLD = 0.62  # BGE / modern sentence encoders
DENSE_SUFFICIENCY_THRESHOLD_HASH = 0.38
DENSE_SUFFICIENCY_THRESHOLD_OTHER = 0.55
# Minimum fraction of the question's content words the best passage must contain
# (with at least two distinct hits; single-term questions need their one term).
LEXICAL_COVERAGE_THRESHOLD = 0.4

# Question words that carry no topical signal; excluded from content-term coverage.
_GENERIC_QUERY_TERMS = {
    "best", "top", "good", "better", "great", "explain", "tell", "give", "find", "show", "describe",
    "list", "summarize", "summary", "overview", "paper", "papers", "study", "studies", "article",
    "research", "work", "works", "used", "use", "using", "compare", "compared", "comparison",
    "difference", "differences", "between", "main", "key", "report", "reported", "reports",
    "according", "mention", "mentioned", "discuss", "discussed", "discusses", "propose", "proposed",
    "method", "methods", "approach", "approaches", "result", "results", "author", "authors",
    "say", "says", "said", "about", "regarding", "provide", "provides", "known", "possible",
    "stand", "stands", "mean", "means", "meaning", "define", "definition", "called", "term",
    "abbreviation", "abbreviated", "acronym", "full", "form",
}


def _content_terms(question: str) -> list[str]:
    terms = list(dict.fromkeys(tokenize(question)))
    content = [t for t in terms if t not in _GENERIC_QUERY_TERMS and len(t) > 2]
    return content or terms


def _dense_threshold(embedding_model: str | None) -> float:
    name = (embedding_model or "").lower()
    if name.startswith("hash-"):
        return DENSE_SUFFICIENCY_THRESHOLD_HASH
    if "bge" in name:
        return DENSE_SUFFICIENCY_THRESHOLD
    return DENSE_SUFFICIENCY_THRESHOLD_OTHER


def _assess_sufficiency(question: str, retrieved: dict[str, Any], evidence: list[dict[str, Any]]) -> dict[str, Any]:
    """Judge whether the best retrieved passage actually addresses the question.

    Bulk retrieval always returns top_k chunks, so the number of results or the
    number of distinct papers is never read as evidence. A question is
    answerable when the best passage either (a) covers a calibrated minimum share
    of the question's content terms (at least two distinct hits, or the single
    term for one-term questions) or (b) is a very strong semantic match under a
    calibrated dense-similarity threshold for the active embedding model.
    """
    if not evidence:
        return {"sufficient": False, "coverage": 0.0, "dense": 0.0, "hits": [], "needed": LEXICAL_COVERAGE_THRESHOLD, "threshold": 0.0}
    top = evidence[0]
    content = _content_terms(question)
    passage_terms = set(tokenize(top.get("text", "")))
    hits = [t for t in content if t in passage_terms]
    coverage = len(hits) / max(1, len(content))
    dense = float(top.get("scores", {}).get("dense", 0.0) or 0.0)
    threshold = _dense_threshold(retrieved.get("embedding_model"))
    lexical_ok = (len(hits) >= 1 and len(content) == 1) or (len(hits) >= 2 and coverage >= LEXICAL_COVERAGE_THRESHOLD)
    dense_ok = dense >= threshold
    return {
        "sufficient": bool(lexical_ok or dense_ok),
        "coverage": round(coverage, 3),
        "dense": round(dense, 4),
        "hits": hits,
        "needed": LEXICAL_COVERAGE_THRESHOLD,
        "threshold": threshold,
        "basis": "lexical+dense" if (lexical_ok and dense_ok) else ("lexical" if lexical_ok else ("dense" if dense_ok else "none")),
    }


def _short_title(title: str, limit: int = 70) -> str:
    t = " ".join((title or "").split())
    return t if len(t) <= limit else t[: limit - 1].rstrip() + "…"


def _best_sentence(text: str, query_terms: list[str]) -> str:
    sentences = [s.text.strip() for s in split_sentences(text) if len(s.text.strip()) >= 30]
    if not sentences:
        return " ".join((text or "").split())[:420]
    terms = set(query_terms)

    def score(i: int) -> float:
        low = sentences[i].lower()
        overlap = sum(1 for t in terms if t in low)
        pos = 0.4 if i == 0 else 0.0
        return overlap + pos

    best_idx = max(range(len(sentences)), key=score)
    return sentences[best_idx]


def _truncate(text: str, limit: int = 420) -> str:
    text = " ".join((text or "").split())
    if len(text) <= limit:
        return text
    cut = text[: limit - 1]
    last = cut.rfind(" ")
    return (cut[:last] if last > limit * 0.6 else cut).rstrip() + "…"


def _ensure_conversation(db: Session, conversation_id: int | None, question: str) -> Conversation:
    if conversation_id is not None:
        conv = db.get(Conversation, conversation_id)
        if conv is None:
            raise NotFoundError(f"Conversation {conversation_id} not found.")
        return conv
    title = " ".join(question.split())[:80]
    conv = Conversation(title=title or "New conversation")
    db.add(conv)
    db.flush()
    return conv


def list_conversations(db: Session) -> list[dict[str, Any]]:
    convs = db.query(Conversation).order_by(Conversation.created_at.desc(), Conversation.id.desc()).all()
    out = []
    for c in convs:
        count = db.query(Message).filter(Message.conversation_id == c.id).count()
        out.append({"id": c.id, "title": c.title, "created_at": c.created_at, "message_count": count})
    return out


def get_conversation(db: Session, conversation_id: int) -> dict[str, Any]:
    conv = db.get(Conversation, conversation_id)
    if conv is None:
        raise NotFoundError(f"Conversation {conversation_id} not found.")
    return {
        "id": conv.id,
        "title": conv.title,
        "created_at": conv.created_at,
        "messages": [
            {
                "id": m.id,
                "role": m.role,
                "content": m.content,
                "citations": m.citations or [],
                "meta": m.meta or {},
                "created_at": m.created_at,
            }
            for m in conv.messages
        ],
    }


def delete_conversation(db: Session, conversation_id: int) -> None:
    conv = db.get(Conversation, conversation_id)
    if conv is None:
        raise NotFoundError(f"Conversation {conversation_id} not found.")
    db.delete(conv)
    db.commit()


def _retrieve(db: Session, question: str, paper_ids: list[int] | None, top_k: int) -> dict[str, Any]:
    filters = SearchFilters(paper_ids=paper_ids) if paper_ids else SearchFilters()
    request = SearchRequest(query=question, mode="hybrid", top_k=max(top_k, 6), filters=filters)
    return search_library(db, request)


def _extractive_answer(evidence: list[dict[str, Any]], query_terms: list[str], sufficient: bool) -> tuple[str, list[int]]:
    selected: list[tuple[dict[str, Any], str]] = []
    per_paper: dict[int, int] = {}
    for ev in evidence:
        if len(selected) >= 4:
            break
        if per_paper.get(ev["paper_id"], 0) >= 2:
            continue
        sentence = _best_sentence(ev["text"], query_terms)
        selected.append((ev, sentence))
        per_paper[ev["paper_id"]] = per_paper.get(ev["paper_id"], 0) + 1
    if not selected:
        return NO_EVIDENCE_ANSWER, []

    lines: list[str] = []
    if not sufficient:
        lines.append(
            "**Limited evidence:** the retrieved passages are only weakly related to this question, so treat the following as partial evidence."
        )
        lines.append("")
    lines.append("Verbatim evidence from your library:")
    lines.append("")
    used: list[int] = []
    for ev, sentence in selected:
        loc_bits = []
        if ev.get("section_title"):
            loc_bits.append(str(ev["section_title"]))
        if ev.get("page"):
            loc_bits.append(f"p. {ev['page']}")
        loc = f" ({', '.join(loc_bits)})" if loc_bits else ""
        lines.append(f"- “{_truncate(sentence, 460)}” [{ev['index']}] — *{_short_title(ev['paper_title'])}*{loc}")
        used.append(ev["index"])
    lines.append("")
    lines.append(
        "_Extractive answer: every sentence is quoted verbatim from the indexed papers; no language model paraphrased or added content. "
        "Scores and full passages are listed under Sources._"
    )
    return "\n".join(lines), used


def _llm_answer(question: str, evidence: list[dict[str, Any]]) -> tuple[str, list[int]] | None:
    if not evidence:
        return None
    context_blocks = []
    for ev in evidence:
        context_blocks.append(
            f"[{ev['index']}] Paper: {ev['paper_title']} ({ev.get('year') or 'n.d.'}) | Section: {ev.get('section_title') or 'n/a'} | Page: {ev.get('page') or 'n/a'}\n{ev['text'][:1000]}"
        )
    system = (
        "You are DAFTAR's research assistant. Answer the user's question using ONLY the numbered evidence passages provided. "
        "Every factual claim must end with its citation marker like [1] or [2][3]. Do not use outside knowledge. "
        "If the passages are insufficient to answer, say so explicitly. Never invent citations, papers, numbers or results."
    )
    user = f"Question: {question}\n\nEvidence passages:\n\n" + "\n\n".join(context_blocks[:12])
    text = LLMClient().chat(system, user, temperature=0.05, max_tokens=700)
    if not text:
        return None
    valid, markers = check_citation_markers(text, len(evidence))
    if not valid:
        logger.info("Discarded LLM assistant answer with missing or out-of-range citation markers")
        return None
    used = sorted(set(markers))
    return text.strip(), used


def ask(db: Session, payload: AskRequest) -> dict[str, Any]:
    settings = get_settings()
    conv = _ensure_conversation(db, payload.conversation_id, payload.question)
    db.add(Message(conversation_id=conv.id, role="user", content=payload.question))
    db.flush()

    retrieved = _retrieve(db, payload.question, payload.paper_ids, payload.top_k)
    hits = retrieved.get("results", [])
    query_terms = list(dict.fromkeys(tokenize(payload.question)))

    evidence: list[dict[str, Any]] = []
    for i, hit in enumerate(hits[: max(payload.top_k, 6)], start=1):
        evidence.append(
            {
                "index": i,
                "chunk_id": hit["chunk_id"],
                "paper_id": hit["paper_id"],
                "paper_title": hit["paper_title"],
                "year": hit.get("year"),
                "section_title": hit.get("section_title"),
                "page": hit.get("page"),
                "text": hit["text"],
                "score": hit["score"],
                "scores": hit.get("scores", {}),
                "matched_terms": hit.get("matched_terms", []),
            }
        )

    notes: list[str] = list(retrieved.get("notes", []))
    gate = _assess_sufficiency(payload.question, retrieved, evidence)
    sufficient = gate["sufficient"]
    # With an LLM configured we still only synthesize when the evidence gate
    # passes; with a single strong passage we gather a few more candidates so
    # the synthesised answer can cite more than one source.
    evidence_for_answer = evidence
    mode = "extractive"
    raw_answer: str | None = None
    used_indices: list[int] = []
    llm_used = False

    if not evidence or not sufficient:
        answer = NO_EVIDENCE_ANSWER
        notes.append(
            f"Relevance gate not met (key-term coverage {gate['coverage']:.0%}, dense similarity {gate['dense']:.2f}); "
            "the assistant declined to answer instead of guessing from weakly related passages."
        )
    else:
        if payload.mode == "auto" and llm_enabled():
            attempt = _llm_answer(payload.question, evidence_for_answer)
            if attempt is not None:
                raw_answer, used_indices = attempt
                mode = "llm"
                llm_used = True
            else:
                notes.append("LLM answer failed citation validation; using the extractive grounded answer instead.")
        if raw_answer is None:
            raw_answer, used_indices = _extractive_answer(evidence, query_terms, sufficient=True)
        answer = raw_answer

    used_set = set(used_indices)
    citations: list[dict[str, Any]] = []
    for ev in evidence:
        citations.append(
            {
                "index": ev["index"],
                "chunk_id": ev["chunk_id"],
                "paper_id": ev["paper_id"],
                "title": ev["paper_title"],
                "paper_title": ev["paper_title"],
                "year": ev["year"],
                "section_title": ev.get("section_title"),
                "page": ev.get("page"),
                "quote": _best_sentence(ev["text"], query_terms) if mode == "extractive" else _truncate(ev["text"], 320),
                "score": ev["score"],
                "used": ev["index"] in used_set,
            }
        )

    meta = {
        "mode": mode,
        "llm_used": llm_used,
        "evidence_sufficient": sufficient,
        "relevance_check": gate,
        "retrieved": len(evidence),
        "embedded_with": retrieved.get("embedding_model"),
        "rerank_applied": retrieved.get("rerank_applied"),
    }
    assistant_msg = Message(
        conversation_id=conv.id,
        role="assistant",
        content=answer,
        citations=citations,
        meta=meta,
    )
    db.add(assistant_msg)
    if conv.title == "New conversation":
        conv.title = " ".join(payload.question.split())[:80]
    db.commit()
    db.refresh(assistant_msg)

    return {
        "conversation_id": conv.id,
        "message_id": assistant_msg.id,
        "answer": answer,
        "mode": mode,
        "llm_used": llm_used,
        "citations": citations,
        "evidence_sufficient": sufficient,
        "relevance_check": gate,
        "notes": notes,
        "evidence": evidence,
    }
