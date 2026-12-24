"""Integration tests for analysis, comparison, gaps, citations and the assistant."""

from __future__ import annotations

from fastapi.testclient import TestClient

from tests.conftest import SAMPLE_PAPERS, import_sample


# ── Single-paper analysis and brief ─────────────────────────────────────────


def test_analysis_and_brief_are_evidence_backed(client: TestClient, seeded: list[int]) -> None:
    pid = seeded[0]
    analysis = client.get(f"/api/v1/papers/{pid}/analysis").json()
    assert analysis["paper_id"] == pid
    assert analysis["llm_used"] is False and analysis["extraction_mode"] == "rule"
    assert set(analysis["fields"].keys()) == {
        "problem_statement", "hypothesis", "contribution", "methodology", "datasets",
        "metrics", "findings", "limitations", "future_work",
    }
    limits = analysis["fields"]["limitations"]
    assert limits and limits[0]["evidence_quote"] and limits[0]["section_title"] == "Limitations"
    for items in analysis["fields"].values():
        for item in items:
            assert item["evidence_quote"].strip() in SAMPLE_PAPERS[0]["text"] or item["evidence_quote"].strip() in SAMPLE_PAPERS[0]["abstract"]
            assert 0.0 < item["confidence"] <= 1.0
    assert any(m["name"] == "SciBERT" for m in analysis["methods"])
    assert any(d["name"] == "SciFact" for d in analysis["datasets"])
    assert set(analysis["metrics"]) >= {"Recall", "nDCG"}

    brief = client.get(f"/api/v1/papers/{pid}/brief").json()
    md = brief["markdown"]
    assert md.startswith(f"# Research Brief — {SAMPLE_PAPERS[0]['title']}")
    assert "## 1. Problem statement" in md and "## 9. Future research directions" in md
    assert "Evidence:" in md and "verbatim" in md
    assert brief["citations"], "brief should list evidence citations"
    assert brief["llm_summary"] is None
    # Missing fields are declared rather than invented
    for missing in brief["missing_fields"]:
        assert "No explicit evidence" in md

    # LLM requested while disabled must be a no-op
    brief_llm = client.get(f"/api/v1/papers/{pid}/brief", params={"use_llm": True}).json()
    assert brief_llm["llm_summary"] is None

    assert client.get("/api/v1/papers/999/analysis").status_code == 404


# ── Comparison ──────────────────────────────────────────────────────────────


def test_compare_comparable_papers(client: TestClient, seeded: list[int]) -> None:
    ids = seeded[:2]
    body = client.post("/api/v1/compare", json={"paper_ids": ids}).json()
    assert [p["id"] for p in body["papers"]] == ids
    assert len(body["dimensions"]) == 9
    for dim in body["dimensions"]:
        assert len(dim["cells"]) == 2
        assert dim["cells"][0]["paper_id"] == ids[0]
    assert "SciFact" in body["shared"]["datasets"]
    assert "Recall" in body["shared"]["metrics"]
    assert "BM25" in body["shared"]["methods"]
    assert any(m["name"] == "SciFact" and m["paper_count"] == 2 for m in body["matrices"]["datasets"])
    assert body["comparability"][0]["verdict"] == "comparable"
    assert body["comparability"][0]["reasons"]
    assert body["trends"]["timeline"] and body["trends"]["method_evolution"]
    assert body["llm_used"] is False and body["narrative"] is None


def test_compare_not_comparable_and_validation(client: TestClient, seeded: list[int]) -> None:
    other = {
        "title": "Sparse Coding for Image Denoising with Learned Dictionaries",
        "abstract": "We study sparse coding for image denoising using learned dictionaries on CIFAR-10. Experiments report accuracy improvements.",
        "authors": ["G. Vision"],
        "year": 2020,
        "venue": "Vision Conference",
        "doi": "10.1000/test.4",
        "text": (
            "Introduction\n"
            "Image denoising is a classical inverse problem in computer vision. We revisit sparse coding with learned dictionaries.\n\n"
            "Methodology\n"
            "We train a dictionary on CIFAR-10 patches and evaluate reconstruction with accuracy and mean squared error.\n\n"
            "Results\n"
            "Our learned dictionary achieves higher accuracy than wavelet thresholding on CIFAR-10.\n\n"
            "Limitations\n"
            "The approach is limited by computational cost of dictionary learning and does not generalize to video.\n"
        ),
    }
    other_id = client.post("/api/v1/papers/import/text", json=other).json()["paper_id"]

    body = client.post("/api/v1/compare", json={"paper_ids": [seeded[0], other_id]}).json()
    pair = body["comparability"][0]
    assert pair["verdict"] == "not_comparable"
    assert pair["shared_datasets"] == [] and pair["shared_metrics"] == []
    assert any("No shared dataset or evaluation metric" in r for r in pair["reasons"])
    assert body["conflicts"] == []

    # partial comparability: paper 3 shares Recall with paper 1 but uses DBLP instead of SciFact
    partial = client.post("/api/v1/compare", json={"paper_ids": [seeded[0], seeded[2]]}).json()
    verdicts = {tuple(c["paper_ids"]): c["verdict"] for c in partial["comparability"]}
    assert verdicts[(seeded[0], seeded[2])] in {"partially_comparable", "comparable"}

    assert client.post("/api/v1/compare", json={"paper_ids": [seeded[0]]}).status_code == 422
    same = client.post("/api/v1/compare", json={"paper_ids": [seeded[0], seeded[0]]})
    assert same.status_code == 422
    assert "distinct" in same.json()["error"]["message"]
    assert client.post("/api/v1/compare", json={"paper_ids": [seeded[0], 999]}).status_code == 404


def test_compare_flags_possible_conflict_on_shared_benchmark(client: TestClient) -> None:
    def paper(title: str, doi: str, text: str) -> int:
        return client.post(
            "/api/v1/papers/import/text",
            json={"title": title, "abstract": text[:200], "authors": ["X. Author"], "year": 2023, "doi": doi, "text": text},
        ).json()["paper_id"]

    pos_id = paper(
        "Positive Result on the SciFact Benchmark",
        "10.1000/conflict.pos",
        "Introduction\nClaim verification is evaluated on SciFact using Recall.\n\n"
        "Methodology\nWe train a dense retriever and evaluate on the SciFact dataset with recall.\n\n"
        "Results\nOn SciFact, our retriever achieves higher recall and outperforms every baseline substantially.\n",
    )
    neg_id = paper(
        "Negative Result on the SciFact Benchmark",
        "10.1000/conflict.neg",
        "Introduction\nClaim verification is evaluated on SciFact using Recall.\n\n"
        "Methodology\nWe reproduce a dense retriever and evaluate on the SciFact dataset with recall.\n\n"
        "Results\nOn SciFact, our retriever underperforms the baseline and degrades recall substantially.\n",
    )
    body = client.post("/api/v1/compare", json={"paper_ids": [pos_id, neg_id]}).json()
    assert body["comparability"][0]["verdict"] == "comparable"
    assert len(body["conflicts"]) == 1
    conflict = body["conflicts"][0]
    assert conflict["type"] == "possible_conflict"
    assert set(conflict["paper_ids"]) == {pos_id, neg_id}
    assert "SciFact" in conflict["scope"]["datasets"]
    assert len(conflict["evidence"]) >= 2
    assert all(ev["quote"] for ev in conflict["evidence"])
    assert "possible" in conflict["description"].lower()


# ── Research gaps ───────────────────────────────────────────────────────────


def test_gap_discovery_returns_evidence_and_disclaimer(client: TestClient, seeded: list[int]) -> None:
    body = client.post("/api/v1/gaps/discover", json={}).json()
    assert "candidate research opportunities" in body["disclaimer"].lower()
    assert "not evidence of absence" in body["disclaimer"].lower()
    assert body["scope"]["paper_count"] == 3
    assert body["limitation_clusters"], "limitation themes should be clustered"
    for cluster in body["limitation_clusters"]:
        assert cluster["paper_count"] >= 1 and cluster["paper_ids"]
        for q in cluster["sample_quotes"]:
            assert q["quote"]
    assert body["stats"]["papers_with_limitations"] == 3
    assert body["candidates"], "expected candidate gaps"
    valid_kinds = {"recurring_limitation", "single_paper_observation", "unexplored_combination", "underexplored_dataset", "emerging_concept"}
    valid_labels = {"strong_evidence", "moderate", "exploratory"}
    for cand in body["candidates"]:
        assert cand["kind"] in valid_kinds
        assert cand["confidence_label"] in valid_labels
        assert 0.0 < cand["evidence_strength"] <= 1.0
        assert cand["evidence"], "every candidate needs evidence"
        assert all(ev["quote"] for ev in cand["evidence"])
        assert cand["suggested_research_questions"]
        assert cand["supporting_paper_ids"]
        assert "candidate" in cand["rationale"].lower() or "unexplored" in cand["rationale"].lower() or "may" in cand["rationale"].lower()

    # Collection-scoped discovery
    col = client.post("/api/v1/collections", json={"name": "Retrieval only", "paper_ids": seeded[:2]}).json()
    scoped = client.post("/api/v1/gaps/discover", json={"collection_id": col["id"]}).json()
    assert scoped["scope"]["paper_count"] == 2
    assert set(scoped["scope"]["paper_ids"]) == set(seeded[:2])
    for cand in scoped["candidates"]:
        assert set(cand["supporting_paper_ids"]) <= set(seeded[:2])

    both = client.post("/api/v1/gaps/discover", json={"collection_id": col["id"], "paper_ids": [seeded[0]]})
    assert both.status_code == 422

    # Empty library
    for pid in seeded:
        client.delete(f"/api/v1/papers/{pid}")
    empty = client.post("/api/v1/gaps/discover", json={}).json()
    assert empty["candidates"] == [] and empty["scope"]["paper_count"] == 0
    assert empty["disclaimer"]


# ── Citations ───────────────────────────────────────────────────────────────


def test_citation_and_related_endpoints(client: TestClient, seeded: list[int]) -> None:
    pid = seeded[0]
    cit = client.get(f"/api/v1/papers/{pid}/citations", params={"external": False}).json()
    assert cit["paper"]["title"] == SAMPLE_PAPERS[0]["title"]
    assert cit["counts"]["references"] == 2
    assert cit["providers_used"] == ["parsed_reference"]
    first = cit["references"][0]
    assert "Dense Passage Retrieval" in (first["title"] or first["raw_reference"])
    assert first["year"] == 2020
    assert cit["network"]["nodes"][0]["focus"] is True
    assert cit["cited_by"] == []

    related = client.get(f"/api/v1/papers/{pid}/related").json()
    assert related["paper_id"] == pid
    ids = [r["paper_id"] for r in related["related"]]
    assert seeded[1] in ids
    assert all(r["score"] > 0 and r["reasons"] for r in related["related"])
    assert pid not in ids
    assert client.get("/api/v1/papers/999/citations").status_code == 404
    assert client.get("/api/v1/papers/999/related").status_code == 404


# ── Assistant ───────────────────────────────────────────────────────────────


def test_assistant_answers_with_verified_citations(client: TestClient, seeded: list[int]) -> None:
    q = "What dataset is used to evaluate claim verification experiments?"
    body = client.post("/api/v1/assistant/ask", json={"question": q}).json()
    assert body["mode"] == "extractive"
    assert body["llm_used"] is False
    assert body["evidence_sufficient"] is True
    gate = body["relevance_check"]
    assert gate["sufficient"] is True and gate["basis"] in {"lexical", "lexical+dense", "dense"}
    assert gate["threshold"] == 0.38  # hashed fallback embedding calibration
    assert body["answer"].startswith("Verbatim evidence from your library:")
    used = [c for c in body["citations"] if c["used"]]
    assert used, "expected cited evidence"
    assert "[1]" in body["answer"]
    valid_indices = {c["index"] for c in body["citations"]}
    for c in used:
        assert c["index"] in valid_indices
        assert f"[{c['index']}]" in body["answer"]
        assert c["quote"] and c["paper_title"]
        # quoted sentence is verbatim inside the retrieved passage
        matched_ev = next((e for e in body["evidence"] if e["chunk_id"] == c["chunk_id"]), None)
        assert matched_ev is not None
        assert c["quote"].rstrip("…").strip() in " ".join(matched_ev["text"].split())
    assert "Extractive answer" in body["answer"]

    # Scoped to a single paper
    scoped = client.post("/api/v1/assistant/ask", json={"question": q, "paper_ids": [seeded[1]]}).json()
    assert scoped["citations"] and all(c["paper_id"] == seeded[1] for c in scoped["citations"])


def test_assistant_refuses_when_library_has_no_evidence(client: TestClient, seeded: list[int]) -> None:
    body = client.post("/api/v1/assistant/ask", json={"question": "What is the best recipe for chocolate cake?"}).json()
    assert body["evidence_sufficient"] is False
    assert body["answer"].startswith("I could not find indexed passages in your library")
    assert all(c["used"] is False for c in body["citations"])
    assert any("declined" in n for n in body["notes"])

    empty = client.post("/api/v1/assistant/ask", json={"question": "anything about retrieval?", "paper_ids": [999]}).json()
    assert empty["evidence_sufficient"] is False and empty["citations"] == []


def test_assistant_conversations(client: TestClient, seeded: list[int]) -> None:
    first = client.post("/api/v1/assistant/ask", json={"question": "Which methods are compared on SciFact?"}).json()
    cid = first["conversation_id"]
    second = client.post("/api/v1/assistant/ask", json={"question": "Which limitations are reported for BM25?", "conversation_id": cid}).json()
    assert second["conversation_id"] == cid

    listing = client.get("/api/v1/assistant/conversations").json()["conversations"]
    assert len(listing) == 1 and listing[0]["message_count"] == 4
    assert listing[0]["title"].startswith("Which methods are compared")

    detail = client.get(f"/api/v1/assistant/conversations/{cid}").json()
    assert [m["role"] for m in detail["messages"]] == ["user", "assistant", "user", "assistant"]
    assert detail["messages"][1]["citations"] and detail["messages"][3]["citations"]
    assert detail["messages"][1]["meta"]["mode"] == "extractive"

    assert client.get("/api/v1/assistant/conversations/999").status_code == 404
    assert client.post("/api/v1/assistant/ask", json={"question": "hello there?", "conversation_id": 999}).status_code == 404
    assert client.delete(f"/api/v1/assistant/conversations/{cid}").json()["deleted"] is True
    assert client.get(f"/api/v1/assistant/conversations/{cid}").status_code == 404
