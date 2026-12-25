"""Unit tests for pure components: parsing, sections, extraction, BM25, graph analytics."""

from __future__ import annotations

import numpy as np
import pytest

from app.core.errors import ValidationError
from app.extraction.lexicon import classify_limitation, find_datasets, find_methods, find_metrics
from app.extraction.llm import check_citation_markers, quote_in_source
from app.extraction.paper_analysis import FIELDS, TextSection, analyze_paper
from app.pipelines.pdf_parser import parse_pdf_bytes, validate_pdf_bytes
from app.pipelines.references import parse_reference_entry, parse_reference_list
from app.pipelines.sections import chunk_section, classify_title, segment_sections, split_sentences
from app.retrieval.bm25 import BM25Index, tokenize
from app.retrieval.embeddings import HASH_MODEL_NAME, HashEmbedder, embed_texts
from app.services.metadata_clients import normalize_arxiv_id, normalize_doi

# ── Identifier normalisation ─────────────────────────────────────────────────


def test_normalize_doi_variants() -> None:
    assert normalize_doi("https://doi.org/10.1000/ABC.123") == "10.1000/abc.123"
    assert normalize_doi("doi:10.1000/x") == "10.1000/x"
    assert normalize_doi("10.48550/arXiv.1706.03762") == "10.48550/arxiv.1706.03762"
    assert normalize_doi("not a doi") is None
    assert normalize_doi("") is None


def test_normalize_arxiv_variants() -> None:
    assert normalize_arxiv_id("arXiv:1706.03762v5") == "1706.03762"
    assert normalize_arxiv_id("https://arxiv.org/abs/1706.03762") == "1706.03762"
    assert normalize_arxiv_id("https://arxiv.org/pdf/1706.03762.pdf") == "1706.03762"
    assert normalize_arxiv_id("hep-th/9901001v2") == "hep-th/9901001"
    assert normalize_arxiv_id("nope") is None


# ── PDF parsing ──────────────────────────────────────────────────────────────


def _make_pdf(lines: list[tuple[str, float]]) -> bytes:
    import pymupdf

    doc = pymupdf.open()
    page = doc.new_page()
    y = 60.0
    for text, size in lines:
        page.insert_text((56, y), text, fontsize=size)
        y += size + 8
    data = doc.tobytes()
    doc.close()
    return data


def test_pdf_parse_roundtrip_keeps_text_and_pages() -> None:
    data = _make_pdf(
        [
            ("Dense Retrieval for Scientific Claim Verification", 16),
            ("Abstract", 12),
            ("Scientific claim verification requires retrieving relevant evidence from a large corpus.", 10),
            ("We propose a dense retrieval model trained on scientific abstracts.", 10),
            ("1 Introduction", 12),
            ("Prior work relied on sparse lexical retrieval such as BM25.", 10),
            ("2 Methodology", 12),
            ("We use a bi-encoder based on SciBERT and evaluate on the SciFact dataset.", 10),
        ]
    )
    doc = parse_pdf_bytes(data)
    assert doc.page_count == 1
    assert len(doc.pages) == 1
    assert "Scientific claim verification" in doc.full_text
    assert "SciFact dataset" in doc.full_text
    assert doc.pages[0].number == 1
    # offsets map sentences back to page 1
    idx = doc.full_text.index("bi-encoder")
    assert doc.page_for_offset(idx) == 1


def test_pdf_validation_rejects_bad_input() -> None:
    with pytest.raises(ValidationError):
        validate_pdf_bytes(b"", max_bytes=1024)
    with pytest.raises(ValidationError):
        validate_pdf_bytes(b"not a pdf", max_bytes=1024)
    with pytest.raises(ValidationError):
        validate_pdf_bytes(b"%PDF-1.7" + b"0" * 2000, max_bytes=1024)
    with pytest.raises(ValidationError):
        parse_pdf_bytes(b"%PDF-1.7 this is not really a pdf")


# ── Sections and chunking ───────────────────────────────────────────────────


TEXT = (
    "Dense Retrieval for Scientific Claim Verification\n"
    "Abstract\n"
    "Scientific claim verification requires retrieving evidence. We propose a dense retriever on SciFact.\n"
    "1 Introduction\n"
    "Prior work used BM25. Dense retrieval improves recall [1].\n"
    "2 Methodology\n"
    "We train a bi-encoder with contrastive learning. We evaluate with nDCG on SciFact.\n"
    "3 Results\n"
    "Our model outperforms BM25 by 12 points. The cross-encoder reranker improves precision.\n"
    "4 Limitations\n"
    "The approach is limited by computational cost. Future work should study distillation.\n"
    "References\n"
    "[1] Karpukhin, V. et al. Dense Passage Retrieval. 2020.\n"
    "[2] Wadden, D. et al. Fact or Fiction. 2020.\n"
)


def test_segment_sections_finds_expected_kinds() -> None:
    spans = segment_sections(TEXT)
    kinds = [s.kind for s in spans]
    assert "abstract" in kinds and "introduction" in kinds and "method" in kinds
    assert "results" in kinds and "limitations" in kinds and "references" in kinds
    for s in spans:
        assert TEXT[s.char_start : s.char_end].strip() == s.text.strip()
    refs = next(s for s in spans if s.kind == "references")
    assert "[1]" in refs.text


def test_split_sentences_offsets_are_consistent() -> None:
    base = "First sentence is here. Second sentence (with parens) is here! Third one?"
    sents = split_sentences(base)
    assert len(sents) == 3
    for s in sents:
        assert base[s.start : s.end].strip() == s.text.strip()


def test_chunk_section_respects_size_and_overlap() -> None:
    body = " ".join(f"Sentence number {i} talks about retrieval models and evaluation on SciFact." for i in range(12))
    chunks = chunk_section(body, 100, [], max_chars=200, sentences_per_chunk=3, overlap=1)
    assert len(chunks) >= 3
    for c in chunks:
        assert c.char_start >= 100
        assert c.char_end > c.char_start
    # consecutive chunks share one sentence (overlap=1)
    assert "Sentence number 1" in chunks[0].text
    assert chunks[1].text.startswith("Sentence number 1")
    assert chunks[1].char_start >= chunks[0].char_start
    for prev, nxt in zip(chunks, chunks[1:], strict=False):
        assert nxt.char_start > prev.char_start
        assert nxt.ordinal == prev.ordinal + 1


def test_classify_title() -> None:
    assert classify_title("2 Methodology") == "method"
    assert classify_title("References") == "references"
    assert classify_title("Limitations and Future Work") == "limitations"
    assert classify_title("Some Random Phrase") is None
    # Table rows and prose with internal sentence punctuation are not headings.
    assert classify_title("BM25+DPR 38.8 57.9 41.1 50.6 35.8") is None
    assert classify_title("NLL 43.5 64.7 76.1 83.1") is None
    assert classify_title("6.2 Results pass through the span. The best span is selected") is None
    assert classify_title("3.1 Our Framework") == "other"


# ── Structured extraction ───────────────────────────────────────────────────


def _text_sections() -> list[TextSection]:
    spans = segment_sections(TEXT)
    return [TextSection(title=s.title, kind=s.kind, text=s.text, char_start=s.char_start, char_end=s.char_end, page_start=1) for s in spans]


def test_extraction_returns_verbatim_evidence_for_nine_fields() -> None:
    sections = _text_sections()
    abstract = next(s.text for s in sections if s.kind == "abstract")
    out = analyze_paper("Dense Retrieval for Scientific Claim Verification", abstract, sections, pages=[])
    assert set(out.fields.keys()) == set(FIELDS)
    # Every evidence quote must be an exact substring of the source text it came from.
    for fld in FIELDS:
        for item in out.fields[fld]:
            assert item["evidence_quote"].strip() in item["evidence_quote"]
            assert item["evidence_quote"].strip() in TEXT
            assert 0.0 < item["confidence"] <= 1.0
    assert out.fields["limitations"], "limitation sentence should be extracted"
    assert out.fields["methodology"], "methodology sentence should be extracted"
    assert out.fields["findings"], "findings should be extracted"
    assert "SciFact" in out.metrics or "nDCG" in out.metrics
    assert any(m["name"] == "BM25" for m in out.methods)
    assert any(d["name"] == "SciFact" for d in out.datasets)


def test_extraction_never_guesses_when_no_evidence() -> None:
    out = analyze_paper("A Paper Without Cues", "Just a short abstract with no cues at all.", [])
    for fld in ("hypothesis", "future_work", "limitations"):
        assert out.fields[fld] == []


def test_lexicon_detectors() -> None:
    assert set(find_methods("We compare BM25 against a cross-encoder and SciBERT.")) >= {"BM25", "SciBERT"}
    assert find_datasets("Experiments use the SciFact dataset.") == ["SciFact"]
    assert set(find_metrics("We report Recall, F1 and nDCG.")) >= {"Recall", "F1", "nDCG"}
    themes = classify_limitation("The method is limited by computational cost and requires labelled data.")
    assert "Computational cost & scalability" in themes
    assert "Data & annotation dependence" in themes


def test_limitation_cues_catch_modern_wording() -> None:
    """The limitations field must fire on modern limitation phrasing, not only classic cues.

    Regression test for the cue expansion measured in
    experiments/reports/extraction_eval.md (baseline detector had 0/8 recall on
    the hand-labelled gold set).
    """
    from app.extraction.lexicon import FIELD_CUES
    from app.extraction.paper_analysis import MIN_SCORE, _best_cue

    cues = FIELD_CUES["limitations"]
    modern = [
        "The computational resources on this server are insufficient for obtaining predictions from our largest models.",
        "We also note that some MSMARCO questions cannot be answered using Wikipedia alone.",
        "With these advantages also come potential downsides: the source will never be entirely factual.",
        "Low-resource applications often also have limited access to computational resources.",
        "Scale and English-language pre-training may be insufficient to match more sophisticated methods.",
    ]
    for sentence in modern:
        score, phrase = _best_cue(sentence.lower(), cues)
        assert phrase is not None, f"no cue matched: {sentence}"
        assert score >= MIN_SCORE, f"cue '{phrase}' scored {score} < {MIN_SCORE}: {sentence}"
    # The classic vocabulary must keep working too.
    score, phrase = _best_cue("we leave the ablation to future work", cues)
    assert phrase == "we leave" and score >= MIN_SCORE


# ── Reference parsing ───────────────────────────────────────────────────────


def test_parse_reference_list_numbered_and_doi() -> None:
    refs = parse_reference_list(
        "[1] Karpukhin, V. et al. Dense Passage Retrieval for Open-Domain Question Answering. 2020.\n"
        "[2] Wadden, D. et al. Fact or Fiction: Verifying Scientific Claims. https://doi.org/10.18653/v1/2020.emnlp-main.518\n"
        "[3] Robertson, S. The Probabilistic Relevance Framework: BM25 and Beyond. 2009.\n"
    )
    assert len(refs) == 3
    assert "Dense Passage Retrieval" in (refs[0]["title"] or "")
    assert refs[0]["year"] == 2020
    assert refs[1]["doi"] == "10.18653/v1/2020.emnlp-main.518"
    assert refs[1]["year"] == 2020


def test_parse_reference_entry_quoted_title() -> None:
    entry = parse_reference_entry('Smith, J., Doe, A. "A Quoted Scientific Paper Title Here." In Proceedings of ACL, 2021.')
    assert entry["title"] == "A Quoted Scientific Paper Title Here"
    assert entry["year"] == 2021


# ── BM25 and embeddings ─────────────────────────────────────────────────────


def test_tokenizer_keeps_hyphenated_and_parts() -> None:
    toks = tokenize("Cross-encoder reranking with BM25 on SciFact")
    assert "cross-encoder" in toks and "cross" in toks and "encoder" in toks
    assert "bm25" in toks and "scifact" in toks
    assert "with" not in toks  # stopword


def test_bm25_ranks_relevant_passage_first() -> None:
    docs = [
        "Graph neural networks for citation recommendation on citation graphs.",
        "Dense retrieval and BM25 for scientific claim verification on the SciFact dataset.",
        "A study of protein folding with molecular dynamics simulation.",
    ]
    index = BM25Index([10, 11, 12], docs)
    ranked = index.search("dense retrieval claim verification SciFact")
    assert ranked, "expected matches"
    assert ranked[0][0] == 11
    assert index.search("quantum chromodynamics lattice") == []
    matched = index.matched_terms("dense retrieval claim verification SciFact", 1)
    assert "scifact" in matched and "retrieval" in matched


def test_hash_embedder_is_deterministic_and_normalised() -> None:
    emb = HashEmbedder()
    a = emb.encode(["dense retrieval for scientific claim verification"])
    b = emb.encode(["dense retrieval for scientific claim verification"])
    assert a.shape == (1, 512)
    np.testing.assert_allclose(a, b)
    np.testing.assert_allclose(np.linalg.norm(a, axis=1), [1.0], atol=1e-5)
    c = emb.encode(["completely different sentence about protein folding"])
    # Index the scalar explicitly: float() on a (1, 1) array is an error in numpy >= 2.5.
    assert (a @ c.T)[0, 0] < (a @ a.T)[0, 0]


def test_embed_texts_reports_actual_model(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.core.config import get_settings

    monkeypatch.setenv("DAFTAR_EMBEDDING_BACKEND", "hash")
    get_settings.cache_clear()
    try:
        name, mat = embed_texts(["hello world"])
        assert name == HASH_MODEL_NAME
        assert mat.shape[0] == 1
    finally:
        get_settings.cache_clear()


# ── LLM guard helpers ───────────────────────────────────────────────────────


def test_quote_verification_and_markers() -> None:
    src = "Our hybrid retriever achieves nDCG of 0.71 on SciFact and outperforms BM25."
    assert quote_in_source("achieves nDCG of 0.71 on SciFact", src)
    assert not quote_in_source("achieves nDCG of 0.93 on SciFact", src)
    assert not quote_in_source("short", src)
    assert check_citation_markers("Claim one [1]. Claim two [2][3].", 3) == (True, [1, 2, 3])
    assert check_citation_markers("Claim one [4].", 3)[0] is False
    assert check_citation_markers("No markers at all.", 3)[0] is False


# ── Graph analytics on a hand-built graph ───────────────────────────────────


def test_graph_filter_payload_and_clusters() -> None:
    import networkx as nx

    from app.graph.analytics import filter_graph, graph_stats, graph_to_payload, research_clusters

    g = nx.MultiDiGraph()
    g.add_node("paper:1", type="paper", label="Paper One", paper_id=1)
    g.add_node("paper:2", type="paper", label="Paper Two", paper_id=2)
    g.add_node("paper:3", type="paper", label="Paper Three", paper_id=3)
    g.add_node("method:bm25", type="method", label="BM25")
    g.add_node("dataset:scifact", type="dataset", label="SciFact")
    g.add_edge("paper:1", "method:bm25", id=1, relation="USES_METHOD", paper_id=1, confidence=0.8)
    g.add_edge("paper:2", "method:bm25", id=2, relation="USES_METHOD", paper_id=2, confidence=0.8)
    g.add_edge("paper:1", "dataset:scifact", id=3, relation="USES_DATASET", paper_id=1, confidence=0.8)
    g.add_edge("paper:2", "dataset:scifact", id=4, relation="USES_DATASET", paper_id=2, confidence=0.8)
    g.add_edge("paper:3", "method:bm25", id=5, relation="USES_METHOD", paper_id=3, confidence=0.8)

    sub = filter_graph(g, relations=["USES_METHOD"])
    assert set(sub.edges(data="relation")) == {("paper:1", "method:bm25", "USES_METHOD"), ("paper:2", "method:bm25", "USES_METHOD"), ("paper:3", "method:bm25", "USES_METHOD")}
    assert "dataset:scifact" not in sub

    sub2 = filter_graph(g, concept_types=["method"], paper_ids={1, 2})
    assert {d["relation"] for _, _, d in sub2.edges(data=True)} == {"USES_METHOD"}

    nodes, edges = graph_to_payload(g)
    assert {n["id"] for n in nodes} >= {"paper:1", "method:bm25"}
    assert all("evidence_quote" in e for e in edges)
    stats = graph_stats(g)
    assert stats["nodes"] == 5 and stats["edges"] == 5 and stats["papers"] == 3

    clusters = research_clusters(g)
    # paper 1 and 2 share two concepts; paper 3 shares only BM25
    assert clusters and any({1, 2} <= set(c["paper_ids"]) for c in clusters)
