# DAFTAR — Technical Architecture

> DAFTAR (دفتر, "notebook / register") turns scattered scientific papers into connected, searchable and analysable knowledge.

This document describes the system that is actually implemented in this repository. It distinguishes clearly between **implemented**, **optional** and **planned** components.

---

## 1. Design principles

1. **Grounded by construction.** Every extracted field, graph edge, comparison cell, gap suggestion and assistant answer carries provenance: paper id, section, page (when parsed from PDF), char offsets and a verbatim evidence quote.
2. **No fabrication.** Missing information is returned as `null` / empty with an explicit `missing_reason`, never guessed. Gap discovery outputs *candidate* opportunities with evidence strength, never claims of objective novelty.
3. **Degrades gracefully.** Each capability has a deterministic local fallback so the platform is fully usable offline / on CPU: hashed embeddings if a transformer cannot be loaded, extractive assistant if no LLM key is configured, SQLite if PostgreSQL is unavailable, in-process vector scoring if FAISS is unavailable.
4. **Hardware-aware ML.** Models are lazy-loaded, cached, run in batches, use float16 on CUDA and are released when switching models. Target machine: RTX 3050 4 GB + 16 GB RAM.
5. **Modular monorepo.** Ingestion, retrieval, extraction, graph, analysis and evaluation are separate Python packages with explicit interfaces. The frontend is a thin, typed client.
6. **Evidence-first experiments.** Retrieval is evaluated on a real public IR benchmark (BEIR SciFact). Extraction is evaluated on an annotated scientific-entity dataset plus a small audited gold set. Raw results are stored as JSON with hardware/config metadata.

---

## 2. High-level system diagram

```
┌──────────────────────────────────────────────────────────────────────────┐
│                     Frontend — Next.js 15 / TypeScript                   │
│  App Router pages: Dashboard · Library · Paper Explorer · Search ·       │
│  Analysis · Compare · Knowledge Graph (React Flow) · Gaps · Citations ·  │
│  Assistant · Experiments (Recharts) · Settings                           │
└───────────────────────────────┬──────────────────────────────────────────┘
                                │ typed REST /api/v1 (JSON)
┌───────────────────────────────▼──────────────────────────────────────────┐
│                        Backend — FastAPI (Python)                        │
│                                                                          │
│  api/routes ──► services ──► pipelines ──► retrieval / extraction / graph │
│       │             │            │             │            │             │
│       │             │            │             ▼            ▼             │
│       │             │            │      embeddings     NetworkX graph    │
│       │             │            │      BM25 + dense   evidence edges    │
│       │             │            ▼      RRF hybrid                         │
│       │             │      PDF parsing  cross-encoder rerank              │
│       │             ▼      (PyMuPDF)                                       │
│       │      comparison / gaps / assistant / dashboard / citations       │
│       ▼                                                                   │
│  SQLAlchemy 2.0 ──► SQLite (local)  |  PostgreSQL 16 + pgvector (Docker) │
└───────────────────────────────┬──────────────────────────────────────────┘
                                │
        ┌───────────────────────┼─────────────────────────┐
        ▼                       ▼                         ▼
  OpenAlex / Crossref     Hugging Face Hub          Optional LLM endpoint
  Semantic Scholar /      (embeddings, cross-       (OpenAI-compatible or
  arXiv (metadata only)    encoder)                 Ollama; off by default)
```

---

## 3. Backend package layout

```
backend/app/
├── main.py                 FastAPI app factory, CORS, lifespan, router mounting
├── core/
│   ├── config.py           pydantic-settings configuration (env-driven)
│   ├── logging.py          structured logging setup
│   └── errors.py           domain errors + HTTP error mapping
├── db/
│   ├── base.py             declarative base
│   ├── models.py           SQLAlchemy ORM models
│   └── session.py          engine/session factory, SQLite pragmas, init_db
├── schemas/                Pydantic v2 request/response models
├── api/
│   ├── deps.py             session dependency, pagination helpers
│   └── routes/             papers, search, analysis, compare, graph, gaps,
│                           citations, assistant, experiments, dashboard, meta
├── services/
│   ├── metadata_clients.py Crossref / OpenAlex / Semantic Scholar / arXiv
│   ├── ingestion.py        PDF URL DOI import orchestration
│   ├── dashboard.py        aggregate library statistics
│   ├── comparison.py       multi-paper comparison matrix + contradiction logic
│   ├── gaps.py             evidence-backed candidate research directions
│   ├── citations.py        citation graph navigation + related papers
│   └── assistant.py        grounded RAG assistant (extractive or LLM)
├── pipelines/
│   ├── pdf_parser.py       PyMuPDF text + page map + PDF safety checks
│   ├── sections.py         heading detection and section segmentation
│   └── ingest_paper.py     parse → section → extract → chunk → embed → graph
├── extraction/
│   ├── lexicon.py          scientific cue phrases, method/dataset/metric lexicons
│   ├── paper_analysis.py   nine-slot structured brief with sentence provenance
│   └── llm.py              optional LLM enhancement (guarded, schema-validated)
├── retrieval/
│   ├── embeddings.py       lazy model registry, hashed fallback, batching
│   ├── bm25.py             BM25Okapi over chunk corpus with sci tokenizer
│   ├── dense.py            cosine search over stored chunk embeddings
│   ├── hybrid.py           Reciprocal Rank Fusion + filters + explanations
│   └── rerank.py           optional cross-encoder reranker (lazy)
├── graph/
│   ├── builder.py          evidence-backed edge extraction (USES_METHOD,
│   │                       USES_DATASET, STUDIES, CITES, EXTENDS, IMPROVES,
│   │                       CONTRADICTS, ...)
│   └── analytics.py        NetworkX clustering, centralities, subgraphs
└── evaluation/             result loaders used by the Experiment Dashboard
```

## 4. Data model (SQLAlchemy)

| Table | Purpose | Key provenance fields |
|---|---|---|
| `papers` | one row per paper | `doi`, `source` (`pdf_upload`/`doi`/`arxiv`/`openalex`/`manual`), `external_ids` JSON, `parse_status`, `pdf_path` |
| `authors`, `paper_authors` | normalized authors, ordered | — |
| `topics`, `paper_topics` | controlled-ish keywords/topics with score | `score` |
| `sections` | parsed sections (`abstract`, `introduction`, `method`, `results`, `limitations`, `references`, …) | `page_start`, `page_end`, `char_start`, `char_end`, `ordinal` |
| `chunks` | retrieval units (sentence-window chunks inside sections) | `section_id`, `page`, `char_start`, `char_end`, `text` |
| `embeddings` | one vector per chunk per model | `model_name`, `dim`, `vector` (JSON float list) |
| `extractions` | structured nine-slot analysis, each field a list of items | `field`, `value`, `evidence_quote`, `section`, `page`, `char_start`, `confidence`, `method` |
| `graph_edges` | knowledge graph edges | `source_type/id`, `target_type/id`, `relation`, `evidence_quote`, `paper_id`, `section`, `page`, `confidence` |
| `collections`, `collection_papers` | user library collections | — |
| `citations` | reference lists + resolved external citation links | `raw_reference`, `resolved_paper_id`, `external_id`, `source` |
| `paper_relations` | cached external citation links (cited-by) | `provider`, `fetched_at` |
| `assistant_messages` | conversation turns with citations JSON | `conversation_id`, `role`, `content`, `citations` |

Vectors are stored as JSON arrays so the system runs on SQLite with no extensions. On PostgreSQL the same columns are `JSONB`; the optional pgvector migration (infrastructure/sql/001_pgvector.sql) adds a `vector` column for high-scale deployments. FAISS is an optional local accelerator built on first request if installed.

## 5. Ingestion pipeline

```
PDF bytes ──► safety checks (size, %PDF header, page limit)
           ──► PyMuPDF text per page ──► section segmentation
           ──► metadata resolution (embedded metadata, DOI regex, Crossref)
           ──► chunking ──► embedding (batched) ──► storage
           ──► structured extraction (nine slots, evidence spans)
           ──► reference parsing ──► citation/graph edges
DOI / arXiv / URL ──► metadata API ──► optional open-access PDF ──► same pipeline
```

* **PDF safety:** upload size limit, extension + magic-byte check, page cap, encrypted-PDF rejection, sanitized storage filename (UUID), no shell execution.
* **Metadata precedence:** explicit API metadata (DOI/arXiv) → PDF-embedded DOI → Crossref → OpenAlex → derived from first page text. Fields we could not resolve stay empty; the UI shows "not found in source".
* **Section detection:** numbered/known headings (`Abstract`, `Introduction`, `Related Work`, `Methods`, `Experiments`, `Results`, `Discussion`, `Limitations`, `Conclusion`, `References`, `Appendix`), fallback to Abstract-only + body.
* **Chunking:** sentence-aware windows of ~3 sentences / ≤ 900 chars with 1-sentence overlap, never crossing section boundaries.

## 6. Retrieval

| Mode | Implementation | Notes |
|---|---|---|
| `bm25` | Okapi BM25 over section-aware chunks (rank_bm25) | scientific tokenizer (keeps `gpt-4`, `covid-19`), stopword list |
| `dense` | cosine similarity over 768/384-d unit vectors (numpy) | model recorded per vector; only vectors from the active embedding model are compared |
| `hybrid` | Reciprocal Rank Fusion of BM25 + dense (`k=60`) | default mode |
| rerank | optional cross-encoder top-N re-scoring | `ENABLE_RERANKER=true`, default model `cross-encoder/ms-marco-MiniLM-L-6-v2` |

Filters: year range, topic, author, venue, collection, section. Each hit returns score breakdown, matched modes, and an **explanation**: the best-matching chunk, highlighted matched terms, and the contribution of each retriever.

## 7. Extraction & paper analysis

Nine slots per paper (Pydantic-validated): problem statement, research hypothesis, proposed contribution, technical methodology, datasets, evaluation metrics, main findings, limitations, future research directions.

Each slot is a list of `ExtractedItem { value, evidence_quote, section, page, char_start, char_end, confidence, method }`.

* **Method A (always on, deterministic):** cue-phrase + dependency-free sentence scoring over sections, lexicon matching for methods/datasets/metrics, with negative-context guards (e.g. "limitation" sentences containing "future work").
* **Method B (optional LLM refinement):** if `LLM_PROVIDER` is configured, an LLM is asked to normalise and deduplicate candidate items **and may only cite quotes that exist verbatim in the provided text**; any returned quote not found in the source is discarded (quote verification). Without a provider, extraction remains fully local.

## 8. Comparative engine

Select ≥ 2 papers → aligned comparison matrix across nine dimensions. Each cell references extracted evidence.

Contradiction detection distinguishes:
* **Direct result contradiction** (same task + same/overlapping dataset + opposing direction of outcome on comparable metrics) → labelled `possible_conflict`.
* **Conditional difference** (different datasets, metrics, model scale, or evaluation setup) → labelled `not_comparable` with reason.

Never emits a verdict "paper A is wrong"; labels are descriptive and evidence-bearing.

## 9. Knowledge graph

Node types: `paper`, `author`, `topic`, `method`, `dataset`, `venue`. Concepts (methods/datasets/topics) are normalized entities.

Evidence-backed edge rules (spaCy optional; regex/dependency-free default):
* `AUTHORED_BY`, `HAS_TOPIC`, `CITES` (resolved references/DOI), `USES_METHOD`, `USES_DATASET`, `STUDIES` (topic/problem), `EXTENDS` (explicit "builds on / extends [ref]" + citation match), `IMPROVES` (explicit "outperforms / improves upon" + citation match), `CONTRADICTS` (sentences asserting conflicting findings with same dataset/task), `HAS_LIMITATION` (limitation concept).

Every edge stores `paper_id` (provenance owner), `evidence_quote`, `section`, `page`, `confidence` and `extraction_method`. Graph is rebuilt deterministically from DB rows; NetworkX computes connected components (research clusters), degree/betweenness centrality and citation PageRank.

## 10. Research gap discovery

Pipeline over a collection (or the whole library):
1. Aggregate limitation evidence by normalized limitation concept (lexicon + keyphrase normalization).
2. Compute frequency, recency-weighted trend and coverage across papers.
3. Identify **under-explored combinations**: method/topic co-occurrence graph → concept pairs that co-occur rarely (or never in the library) while both are individually frequent.
4. Identify missing dataset × method overlaps, dataset-coverage gaps (datasets used only in one venue/era), and limitation clusters with low future-work mention.
5. Build candidate directions: each has `title`, `rationale`, `supporting_paper_ids`, `evidence` (quotes+locations), `evidence_strength` (0–1 heuristic from # independent papers, recency, specificity), `confidence_label` (`exploratory`/`moderate`/`strong_evidence`), `suggested_research_questions`.
6. A mandatory disclaimer is attached to every response: candidate opportunities, not verified novelty; external literature search required.

## 11. Research assistant (grounded RAG)

* Query understanding: intent (single-paper / multi-paper / comparative / trend / direction) + entity filters.
* Retrieval: hybrid over library (expanded to whole relevant sections for context), optional rerank; top-k with token budget.
* Answer modes:
  * **Extractive grounded** (default, no external LLM): composes answers from retrieved evidence sentences with inline `[n]` citations, explicit "the library does not contain evidence for…" when coverage is weak.
  * **LLM grounded** (optional OpenAI-compatible or Ollama endpoint): strict system prompt; every sentence must cite `[n]`; a post-check verifies cited chunk ids exist, quotes are present in context, and unstubbed answers without citations are flagged/wrapped with an insufficient-evidence notice.
* Every citation resolves to paper, section, page, quote. No citation is generated from model parameters.

## 12. Evaluation layer

`experiments/` is self-contained and reproducible:

| Experiment | Dataset | Systems | Metrics |
|---|---|---|---|
| Retrieval | BEIR SciFact (5183 abstracts, 300 test queries, public qrels) | BM25 · dense (MiniLM, BGE-small, SciBERT mean-pooling) · hybrid RRF · hybrid + cross-encoder | P@5, P@10, Recall@10, Recall@100, MRR@10, nDCG@10, p50/p95 latency |
| Extraction | SciERC NER (public, 500 abstracts) + audited 24-abstract DAFTAR gold set for limitations/future work | rule/lexicon extractor | micro P/R/F1 per entity type; limitation/future-work F1 |
| Embedding efficiency | SciFact corpus subset | each embedding model | encode throughput, vector dim, model size |

Results are stored under `experiments/results/`, rendered as Markdown in `experiments/reports/`, and served to the Experiment Dashboard via `/api/v1/experiments`.

## 13. Frontend

Next.js App Router, TypeScript strict, Tailwind CSS with a small custom design-token layer, shadcn-style primitives (owned in-repo, not a black-box dependency), `framer-motion` for restrained transitions, `@xyflow/react` for the graph, `recharts` for charts.

Design language: deep charcoal canvas (`#14120f`), warm ivory surfaces (`#f5f0e6`), manuscript-brown accent (`#9a6b3f`), oxblood for contradictions, muted teal for evidence, serif display type (Fraunces/Newsreader-style fallback stack) + Inter for UI, generous spacing, 1px hairlines, no glassmorphism, no neon gradients or generic AI dashboard motifs.

A typed API client (`lib/api.ts`) wraps every backend endpoint; every button performs a real request. No mocked data rows.

## 14. Deployment

* **Local dev (no Docker):** SQLite + uvicorn + `next dev`.
* **Docker Compose:** `postgres` (pgvector image), `backend` (CPU torch image; GPU override documented), `frontend`.
* **CI (GitHub Actions):** backend pytest + ruff, frontend lint/typecheck/vitest/build, experiment smoke run on cached models.
* **Production notes:** env-driven `DATABASE_URL`, CORS allowlist, upload dir volume, optional `LLM_*` secrets, Vercel for frontend and any container host for the API.

## 15. Known limitations (stated honestly)

* Mean-pooled SciBERT is a general scientific encoder, not a retrieval-tuned model; expect it to trail BGE-small/MiniLM on IR metrics. That is measured, not assumed.
* Rule-based extraction has high precision on cue-bearing sentences and lower recall on implicit phrasing; the optional LLM path improves recall but requires external compute and quote verification.
* The deterministic knowledge graph captures explicit cues only. Absence of an edge is not evidence of absence of a relation.
* Contradiction detection is heuristic and only flags comparable setups.
* Citation "cited-by" navigation requires network access to OpenAlex/Semantic Scholar and is rate-limited without API keys.
* Gap discovery is library-relative. A "gap" in a 50-paper library may be well studied elsewhere; the UI and API always state this.
