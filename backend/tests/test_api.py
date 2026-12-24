"""API integration tests: library CRUD, imports, search, graph, dashboard, meta."""

from __future__ import annotations

import json

from fastapi.testclient import TestClient

from app.services import experiments as experiments_service
from tests.conftest import SAMPLE_PAPERS, import_sample


def _pdf_bytes(lines: list[tuple[str, float]], *, title: str | None = None) -> bytes:
    import pymupdf

    doc = pymupdf.open()
    page = doc.new_page()
    y = 60.0
    for text, size in lines:
        page.insert_text((56, y), text, fontsize=size)
        y += size + 8
    if title:
        doc.set_metadata({"title": title})
    data = doc.tobytes()
    doc.close()
    return data


def test_health_and_meta(client: TestClient) -> None:
    h = client.get("/api/v1/health").json()
    assert h["status"] == "ok" and h["database"] is True

    m = client.get("/api/v1/meta").json()
    assert m["app"] == "DAFTAR"
    assert m["embedding"]["configured_model"] == "BAAI/bge-small-en-v1.5"
    assert m["embedding"]["backend_setting"] == "hash"
    assert m["embedding"]["active_model"] == "hash-ngram-512"
    assert m["llm"]["enabled"] is False
    assert m["counts"]["papers"] == 0
    assert m["versions"]["python"]
    assert m["versions"]["fastapi"]
    assert m["features"]["grounded_assistant"] is True


def test_import_text_duplicate_and_detail(client: TestClient) -> None:
    body = client.post("/api/v1/papers/import/text", json=SAMPLE_PAPERS[0]).json()
    assert body["status"] == "imported" and body["paper_id"] == 1
    assert "chunks" in body["message"]

    dup = client.post("/api/v1/papers/import/text", json=SAMPLE_PAPERS[0]).json()
    assert dup["status"] == "duplicate" and dup["paper_id"] == 1

    detail = client.get("/api/v1/papers/1").json()
    assert detail["title"] == SAMPLE_PAPERS[0]["title"]
    assert detail["doi"] == "10.1000/test.1"
    assert detail["authors"] == ["A. Researcher", "B. Scientist"]
    assert detail["parse_status"] == "parsed"
    assert detail["has_fulltext"] is False  # text import has no pages, but sections exist
    kinds = [s["kind"] for s in detail["sections"]]
    assert "abstract" in kinds and "method" in kinds and "references" in kinds
    assert len(detail["citations"]) == 2
    fields = {e["field"] for e in detail["extractions"]}
    assert {"limitations", "methodology", "findings"} <= fields
    # every extraction carries its verbatim quote
    for e in detail["extractions"]:
        assert e["evidence_quote"]
        assert e["evidence_quote"].strip() in SAMPLE_PAPERS[0]["text"] or e["evidence_quote"].strip() in SAMPLE_PAPERS[0]["abstract"]

    short = client.post("/api/v1/papers/import/text", json={"title": "Too short", "text": "tiny"})
    assert short.status_code == 422

    missing = client.get("/api/v1/papers/999")
    assert missing.status_code == 404
    assert missing.json()["error"]["type"] == "NotFoundError"


def test_upload_pdf_and_reject_invalid(client: TestClient) -> None:
    bad = client.post("/api/v1/papers/upload", files={"file": ("fake.pdf", b"not a pdf at all", "application/pdf")})
    assert bad.status_code == 422
    assert "not a valid PDF" in bad.json()["error"]["message"]

    wrong_type = client.post("/api/v1/papers/upload", files={"file": ("notes.txt", b"%PDF-1.7", "text/plain")})
    assert wrong_type.status_code == 422

    pdf = _pdf_bytes(
        [
            ("Sparse Retrieval with BM25 for Scientific Search", 15),
            ("Abstract", 12),
            ("Sparse lexical retrieval remains a strong baseline for scientific search on SciFact.", 10),
            ("We study BM25 parameter sensitivity and report recall and nDCG.", 10),
            ("1 Introduction", 12),
            ("Prior work shows that BM25 is limited by vocabulary mismatch on paraphrased queries.", 10),
            ("2 Methodology", 12),
            ("We evaluate BM25 on the SciFact dataset using recall and nDCG as evaluation metrics.", 10),
            ("3 Results", 12),
            ("Our experiments show that BM25 achieves higher recall than dense retrieval at low cost.", 10),
            ("4 Limitations", 12),
            ("The approach is limited to exact lexical overlap and does not generalize to low-resource domains.", 10),
            ("References", 12),
            ("[1] Robertson, S. The Probabilistic Relevance Framework: BM25 and Beyond. 2009.", 10),
            ("[2] Karpukhin, V. et al. Dense Passage Retrieval. 2020.", 10),
        ],
        title="Sparse Retrieval with BM25 for Scientific Search",
    )
    resp = client.post("/api/v1/papers/upload", files={"file": ("bm25.pdf", pdf, "application/pdf")})
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["status"] == "imported", body
    detail = client.get(f"/api/v1/papers/{body['paper_id']}").json()
    assert detail["has_fulltext"] is True
    assert detail["pdf_available"] is True
    assert [s["kind"] for s in detail["sections"]][:2] == ["abstract", "introduction"]
    assert all(s["page_start"] == 1 for s in detail["sections"])
    assert detail["citations"] and detail["citations"][0]["doi"] is None

    # duplicate upload is detected by sha256 even though the filename differs
    dup = client.post("/api/v1/papers/upload", files={"file": ("again.pdf", pdf, "application/pdf")}).json()
    assert dup["status"] == "duplicate" and dup["paper_id"] == body["paper_id"]

    pdf_route = client.get(f"/api/v1/papers/{body['paper_id']}/pdf")
    assert pdf_route.status_code == 200
    assert pdf_route.headers["content-type"].startswith("application/pdf")


def test_list_filters_facets_and_patch_delete(client: TestClient) -> None:
    ids = [import_sample(client, i) for i in range(3)]

    listing = client.get("/api/v1/papers").json()
    assert listing["total"] == 3 and len(listing["items"]) == 3
    facets = listing["facets"]
    assert facets["fulltext"] == 0
    assert {"year": 2023, "count": 1} in facets["years"]
    assert len(facets["topics"]) > 0

    assert client.get("/api/v1/papers", params={"year_from": 2022}).json()["total"] == 2
    assert client.get("/api/v1/papers", params={"author": "Engineer"}).json()["total"] == 1
    assert client.get("/api/v1/papers", params={"q": "citation recommendation"}).json()["items"][0]["id"] == ids[2]
    assert client.get("/api/v1/papers", params={"source": "manual_text"}).json()["total"] == 3
    assert client.get("/api/v1/papers", params={"sort": "year_asc", "page_size": 2}).json()["items"][0]["year"] == 2021
    assert client.get("/api/v1/papers", params={"sort": "year_asc", "page_size": 2, "page": 2}).json()["items"][0]["year"] == 2023

    patched = client.patch(f"/api/v1/papers/{ids[0]}", json={"venue": "Updated Venue", "year": 2024}).json()
    assert patched["venue"] == "Updated Venue" and patched["year"] == 2024
    assert client.get("/api/v1/meta").json()["counts"]["papers"] == 3

    deleted = client.delete(f"/api/v1/papers/{ids[1]}")
    assert deleted.json() == {"deleted": True, "paper_id": ids[1]}
    assert client.get("/api/v1/papers").json()["total"] == 2
    assert client.get(f"/api/v1/papers/{ids[1]}").status_code == 404
    # graph edges of the deleted paper are gone
    graph = client.get("/api/v1/graph").json()
    assert graph["stats"]["papers"] == 2
    assert all(e["paper_id"] != ids[1] for e in graph["edges"])


def test_collections_lifecycle(client: TestClient) -> None:
    ids = [import_sample(client, i) for i in range(3)]
    created = client.post("/api/v1/collections", json={"name": "Retrieval Reads", "description": "core set", "paper_ids": [ids[0], ids[1], 999]}).json()
    assert created["paper_count"] == 2 and len(created["papers"]) == 2
    cid = created["id"]

    clash = client.post("/api/v1/collections", json={"name": "retrieval reads"})
    assert clash.status_code == 422

    add = client.post(f"/api/v1/collections/{cid}/papers", json={"paper_ids": [ids[2], ids[0]]}).json()
    assert add["paper_count"] == 3

    filtered = client.get("/api/v1/papers", params={"collection_id": cid}).json()
    assert filtered["total"] == 3
    assert client.get("/api/v1/papers", params={"collection_id": cid, "year_to": 2021}).json()["total"] == 1

    removed = client.delete(f"/api/v1/collections/{cid}/papers/{ids[1]}").json()
    assert removed["paper_count"] == 2
    assert client.get("/api/v1/collections").json()[0]["name"] == "Retrieval Reads"

    assert client.delete(f"/api/v1/collections/{cid}").json()["deleted"] is True
    assert client.get(f"/api/v1/collections/{cid}").status_code == 404
    assert client.get("/api/v1/papers").json()["total"] == 3

    # import straight into a collection
    col2 = client.post("/api/v1/collections", json={"name": "Sparse"}).json()
    payload = {
        "title": "A Newly Imported Paper on Sparse Coding",
        "abstract": "Sparse coding with learned dictionaries is evaluated for image reconstruction.",
        "authors": ["H. New"],
        "year": 2024,
        "doi": "10.1000/test.77",
        "collection_id": col2["id"],
        "text": (
            "Introduction\nSparse coding represents signals as sparse combinations of dictionary atoms.\n\n"
            "Methodology\nWe learn a dictionary on image patches and evaluate reconstruction error with PSNR.\n\n"
            "Results\nOur dictionary achieves lower reconstruction error than fixed wavelet bases.\n\n"
            "Limitations\nThe approach is limited by computational cost of dictionary learning.\n"
        ),
    }
    imported = client.post("/api/v1/papers/import/text", json=payload).json()
    assert imported["status"] == "imported"
    assert client.get(f"/api/v1/collections/{col2['id']}").json()["paper_count"] == 1


def test_import_validation_and_batch(client: TestClient, monkeypatch) -> None:
    bad_doi = client.post("/api/v1/papers/import/doi", json={"doi": "not-a-doi"})
    assert bad_doi.status_code == 422
    bad_arxiv = client.post("/api/v1/papers/import/arxiv", json={"arxiv_id": "xyz"})
    assert bad_arxiv.status_code == 422
    bad_url = client.post("/api/v1/papers/import/url", json={"url": "ftp://example.com/x"})
    assert bad_url.status_code == 422

    empty = client.post("/api/v1/papers/import/batch", json={"dois": [], "arxiv_ids": []})
    assert empty.status_code == 422
    too_many = client.post("/api/v1/papers/import/batch", json={"dois": [f"10.1000/x{i}" for i in range(25)]})
    assert too_many.status_code == 422

    # Batch loop with stubbed single-item importers (no network).
    from app.services import ingestion

    def fake_doi(db, doi, **kwargs):
        return {"status": "failed", "paper_id": None, "title": None, "message": f"stub failure for {doi}", "warnings": []}

    def fake_arxiv(db, aid, **kwargs):
        return {"status": "imported", "paper_id": 42, "title": "Stub arXiv Paper", "message": "ok", "warnings": []}

    monkeypatch.setattr(ingestion, "import_doi", fake_doi)
    monkeypatch.setattr(ingestion, "import_arxiv", fake_arxiv)
    batch = client.post("/api/v1/papers/import/batch", json={"dois": ["10.1000/a"], "arxiv_ids": ["2101.00001"]}).json()
    assert batch["counts"] == {"imported": 1, "duplicate": 0, "failed": 1}
    assert [r["identifier"] for r in batch["results"]] == ["10.1000/a", "2101.00001"]


def test_search_modes_explanations_and_filters(client: TestClient, seeded: list[int]) -> None:
    query = "dense retrieval for scientific claim verification on SciFact"

    hybrid = client.post("/api/v1/search", json={"query": query, "mode": "hybrid", "top_k": 5}).json()
    assert hybrid["mode"] == "hybrid"
    assert hybrid["embedding_model"] == "hash-ngram-512"
    assert hybrid["results"], "expected hybrid results"
    assert hybrid["results"][0]["paper_id"] == seeded[0]
    scores = [r["score"] for r in hybrid["results"]]
    assert scores == sorted(scores, reverse=True)
    top = hybrid["results"][0]
    assert "rrf" in top["scores"] and "bm25" in top["scores"] and "dense" in top["scores"]
    assert "semantic similarity" in top["explanation"].lower() and "bm25 lexical score" in top["explanation"].lower()
    assert top["matched_terms"], "expected lexical matched terms"
    assert any("hashed-ngram" in n for n in hybrid["notes"])

    bm25 = client.post("/api/v1/search", json={"query": "BM25 recall SciFact", "mode": "bm25", "top_k": 5}).json()
    assert bm25["embedding_model"] is None
    assert {r["paper_id"] for r in bm25["results"][:3]} <= {seeded[0], seeded[1]}
    assert all(r["scores"].get("bm25", 0) > 0 for r in bm25["results"])

    dense = client.post("/api/v1/search", json={"query": "citation graphs and link prediction", "mode": "dense", "top_k": 5}).json()
    assert dense["results"][0]["paper_id"] == seeded[2]
    assert dense["results"][0]["scores"]["dense"] > 0.2
    assert "dense_rank" in dense["results"][0]["scores"]

    filtered = client.post(
        "/api/v1/search",
        json={"query": "retrieval", "mode": "hybrid", "top_k": 10, "filters": {"year_from": 2022}},
    ).json()
    assert filtered["results"]
    assert all(r["year"] >= 2022 for r in filtered["results"])

    scoped = client.post(
        "/api/v1/search",
        json={"query": "retrieval", "mode": "hybrid", "top_k": 10, "filters": {"paper_ids": [seeded[1]]}},
    ).json()
    assert scoped["results"] and all(r["paper_id"] == seeded[1] for r in scoped["results"])

    section_filtered = client.post(
        "/api/v1/search",
        json={"query": "limitations computational cost", "mode": "bm25", "top_k": 10, "filters": {"section_kind": "limitations"}},
    ).json()
    assert section_filtered["results"]
    assert all(r["section_kind"] == "limitations" for r in section_filtered["results"])

    nothing = client.post("/api/v1/search", json={"query": "anything", "mode": "bm25", "filters": {"year_from": 2099}}).json()
    assert nothing["results"] == [] and nothing["candidates"] == 0
    assert "No indexed chunks match" in nothing["notes"][0]


def test_reindex_regenerates_missing_embeddings(client: TestClient, seeded: list[int]) -> None:
    from app.db.models import Chunk, Embedding
    from app.db.session import session_scope

    db = session_scope()
    try:
        total_chunks = db.query(Chunk).count()
        db.query(Embedding).delete()
        db.commit()
    finally:
        db.close()
    body = client.post("/api/v1/search/reindex").json()
    assert body["model"] == "hash-ngram-512"
    assert body["embedded"] == total_chunks == body["total_chunks"]
    again = client.post("/api/v1/search/reindex").json()
    assert again["embedded"] == 0


def test_graph_endpoints_and_evidence(client: TestClient, seeded: list[int]) -> None:
    graph = client.get("/api/v1/graph").json()
    rels = {e["relation"] for e in graph["edges"]}
    assert {"AUTHORED_BY", "USES_METHOD", "USES_DATASET", "HAS_LIMITATION"} <= rels
    assert graph["stats"]["papers"] == 3 and graph["stats"]["nodes"] > 0
    assert graph["clusters"], "papers sharing methods/datasets should cluster"
    assert graph["central"], "central nodes expected"
    method_edges = [e for e in graph["edges"] if e["relation"] == "USES_METHOD"]
    assert method_edges and all(e["evidence_quote"] for e in method_edges)
    assert any(n["type"] == "method" and n["label"] == "BM25" for n in graph["nodes"])
    assert graph["relation_labels"]["USES_METHOD"] == "uses method"

    only_methods = client.get("/api/v1/graph", params=[("relation", "USES_METHOD"), ("concept_type", "method")]).json()
    assert only_methods["edges"] and all(e["relation"] == "USES_METHOD" for e in only_methods["edges"])
    assert all(n["type"] in {"paper", "method"} for n in only_methods["nodes"])

    bm25_node = next(n for n in graph["nodes"] if n["type"] == "method" and n["label"] == "BM25")
    neighbours = client.get(f"/api/v1/graph/neighbors/{bm25_node['id']}").json()
    assert neighbours["node_id"] == bm25_node["id"]
    assert {n["type"] for n in neighbours["nodes"]} == {"paper", "method"}

    ego = client.get("/api/v1/graph", params={"ego": f"paper:{seeded[0]}", "depth": 1}).json()
    assert any(n["id"] == f"paper:{seeded[0]}" for n in ego["nodes"])
    assert any("neighbourhood" in n for n in ego["notes"])

    edge_id = int(method_edges[0]["id"][1:])
    ev = client.get(f"/api/v1/graph/edges/{edge_id}").json()
    assert ev["relation"] == "USES_METHOD" and ev["evidence_quote"]
    assert client.get("/api/v1/graph/edges/999999").status_code == 404
    assert client.get("/api/v1/graph/neighbors/method:does-not-exist").status_code == 404

    search = client.get("/api/v1/graph", params={"q": "scifact"}).json()
    assert any(n["label"] == "SciFact" or "scifact" in n["label"].lower() for n in search["nodes"])

    concepts = client.get("/api/v1/graph/concepts", params={"concept_type": "dataset"}).json()["concepts"]
    assert [c["label"] for c in concepts if c["label"] == "SciFact"]


def test_citation_edges_and_context_relations(client: TestClient) -> None:
    base_id = import_sample(client, 1)  # BM25 paper
    citing = {
        "title": "Hybrid Sparse and Dense Retrieval for Scientific Search",
        "abstract": "We combine sparse BM25 retrieval with dense reranking for scientific search. Experiments on SciFact show improved recall.",
        "authors": ["F. Hybrid"],
        "year": 2024,
        "venue": "IR Workshop",
        "doi": "10.1000/test.9",
        "text": (
            "Introduction\n"
            "Sparse retrieval with BM25 is efficient. Our hybrid model extends the sparse retrieval method of [1] and improves upon it.\n\n"
            "Methodology\n"
            "We combine BM25 with a dense reranker and evaluate on the SciFact dataset using recall and nDCG.\n\n"
            "Results\n"
            "On SciFact, our hybrid approach achieves higher recall than BM25 and outperforms the baselines.\n\n"
            "Limitations\n"
            "The approach is limited by computational cost of the reranker. Future work should study efficiency.\n\n"
            "References\n"
            "[1] Engineer, C. Efficient Sparse Retrieval with BM25 for Scientific Search. 2021.\n"
            "[2] Robertson, S. The Probabilistic Relevance Framework: BM25 and Beyond. 2009.\n"
        ),
    }
    new_id = client.post("/api/v1/papers/import/text", json=citing).json()["paper_id"]

    detail = client.get(f"/api/v1/papers/{new_id}").json()
    resolved = [c for c in detail["citations"] if c["resolved_paper_id"] == base_id]
    assert resolved, "reference [1] should resolve to the library paper by title"

    graph = client.get("/api/v1/graph").json()
    rels = {(e["source"], e["target"], e["relation"]) for e in graph["edges"]}
    assert (f"paper:{new_id}", f"paper:{base_id}", "CITES") in rels
    assert (f"paper:{new_id}", f"paper:{base_id}", "EXTENDS") in rels
    extends = next(e for e in graph["edges"] if e["relation"] == "EXTENDS" and e["source"] == f"paper:{new_id}")
    assert "extends the sparse retrieval method" in extends["evidence_quote"]

    cit = client.get(f"/api/v1/papers/{base_id}/citations", params={"external": False}).json()
    citing_ids = {c["library_paper_id"] for c in cit["cited_by"]}
    assert new_id in citing_ids
    assert cit["counts"]["library_citing"] == 1
    assert any(e["type"] == "CITES" for e in cit["network"]["edges"])


def test_dashboard_reflects_library(client: TestClient, seeded: list[int]) -> None:
    dash = client.get("/api/v1/dashboard").json()
    totals = dash["totals"]
    assert totals["papers"] == 3
    assert totals["chunks"] > 0 and totals["embedded_chunks"] == totals["chunks"]
    assert totals["parsed"] == 3
    assert totals["graph_edges"] > 0 and totals["extractions"] > 0
    dist = dash["distributions"]
    assert {y["year"] for y in dist["papers_by_year"]} == {2021, 2022, 2023}
    assert len(dist["field_coverage"]) == 9
    assert any(m["label"] == "BM25" for m in dist["top_methods"])
    assert any(d["label"] == "SciFact" for d in dist["top_datasets"])
    assert len(dash["recent_papers"]) == 3
    assert dash["readiness"] == {
        "can_search": True,
        "can_analyze": True,
        "can_compare": True,
        "can_explore_graph": True,
        "can_discover_gaps": True,
        "can_assist": True,
    }

    # readiness flips to False when the library is empty
    for pid in seeded:
        client.delete(f"/api/v1/papers/{pid}")
    dash2 = client.get("/api/v1/dashboard").json()
    assert dash2["totals"]["papers"] == 0
    assert dash2["readiness"]["can_search"] is False and dash2["readiness"]["can_assist"] is False


def test_experiments_service_roundtrip(client: TestClient, tmp_path) -> None:
    from app.core.config import get_settings

    settings = get_settings()
    monkeydia = settings.experiments_dir
    try:
        settings.experiments_dir = tmp_path
        (tmp_path / "results").mkdir(parents=True)
        (tmp_path / "reports").mkdir(parents=True)
        (tmp_path / "reports" / "retrieval_benchmark.md").write_text("# Report body", encoding="utf-8")
        payload = {
            "experiment": "retrieval_benchmark",
            "title": "Retrieval benchmark (test fixture)",
            "generated_at": "2026-01-01T00:00:00+00:00",
            "dataset": {"name": "SciFact", "queries": 2},
            "report": "retrieval_benchmark.md",
            "systems": [
                {"name": "bm25", "label": "BM25", "metrics": {"P@10": 0.5, "nDCG@10": 0.6}},
                {"name": "hybrid", "label": "Hybrid RRF", "metrics": {"P@10": 0.6, "nDCG@10": 0.7}},
            ],
            "findings": ["Fixture finding."],
        }
        (tmp_path / "results" / "retrieval_benchmark.json").write_text(json.dumps(payload), encoding="utf-8")

        listing = client.get("/api/v1/experiments").json()
        assert len(listing["experiments"]) == 1
        exp = listing["experiments"][0]
        assert exp["name"] == "retrieval_benchmark" and exp["system_count"] == 2
        assert exp["report_available"] is True
        detail = client.get("/api/v1/experiments/retrieval_benchmark").json()
        assert detail["report_markdown"] == "# Report body"
        assert detail["data"]["systems"][1]["metrics"]["nDCG@10"] == 0.7
        assert client.get("/api/v1/experiments/nope").status_code == 404
        assert client.get("/api/v1/experiments/..%2Fsecret").status_code == 404
        assert experiments_service._safe_stem("ok-name") == "ok-name"  # noqa: SLF001
    finally:
        settings.experiments_dir = monkeydia
