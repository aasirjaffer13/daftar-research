# DAFTAR — Phased Plan & Verified Status

Legend: `[x]` done and verified by a test run or a real execution · `[~]` implemented but verified only with caveats (stated inline) · `[ ]` not done.

This file is a record of what is actually true, not a wish list. Where something is marked complete it was demonstrated by running it; where it is not, that is said plainly.

Last verified: 2026-12-25.

---

## Phase 0 — Inspection and design

- [x] Workspace inspected (Windows 11, Python 3.13.7, Node 24.18, no Docker, GPU present but `torch 2.14.0+cpu` has no usable CUDA)
- [x] `docs/ARCHITECTURE.md` — system design, module boundaries, implemented vs. optional vs. planned
- [x] `docs/MODEL_SELECTION.md` — model choice against the RTX 3050 4 GB / 16 GB RAM target
- [x] `docs/DEPENDENCIES.md` — what is required, what is optional, what the metadata APIs need
- [x] `docs/API.md`, `docs/EVALUATION.md`, `docs/SECURITY.md` — written against the built system

## Phase 1 — Foundation

- [x] Monorepo layout, `.gitignore`, `.env.example` (no secrets committed)
- [x] Backend settings (`pydantic-settings`, `DAFTAR_*` env prefix), logging, typed error envelope
- [x] SQLAlchemy 2.0 models for papers, sections, chunks, embeddings, extractions, authors, topics, citations, graph edges, collections, conversations
- [x] FastAPI app factory, request-id middleware, `/api/v1/health`, `/api/v1/meta`
- [x] SQLite by default (zero setup); PostgreSQL + pgvector documented and dockerised, not the tested local path
- [x] Test infrastructure: fixtures with a temporary SQLite DB, forced hash embedder, reranker off, LLM off — **41 tests passing**
- [x] Frontend Next.js 15 + TypeScript + Tailwind + design tokens (charcoal / ivory / manuscript brown) + app shell
- [x] GitHub Actions CI (`pytest` + `ruff` for backend, `tsc --noEmit` + `next build` for frontend, compose validation)
- [x] Dockerfiles for backend and frontend, `docker-compose.yml` with an optional `postgres` profile — **written and syntax-reviewed; never executed (no Docker on this machine)**

## Phase 2 — Paper ingestion

- [x] PDF upload with streaming size cap, `%PDF-` magic-byte check, page cap and UUID storage filename
- [x] PyMuPDF parsing with per-page provenance
- [x] DOI import through OpenAlex → Crossref → Semantic Scholar with first-hit-wins fallback
- [x] arXiv import by ID and by URL, optional open-access PDF download
- [x] External metadata search (OpenAlex with arXiv fallback)
- [x] Batch import, capped at `DAFTAR_MAX_IMPORT_BATCH`, per-item results, failures do not abort the batch
- [x] Deduplication by SHA-256 → DOI → arXiv ID → normalised title; `duplicate` reported as success
- [x] Reference-list parsing and citation storage
- [~] Graceful failure path verified on real identifiers: 7 of 9 arXiv IDs imported, 2 failed metadata retrieval and reported it without crashing
- [x] `scripts/seed_demo.py` — real arXiv import by default, `--offline` sample text, `--reset`, idempotent on re-run (verified in offline mode: 3 documents → 12 chunks, 12 embeddings, 7 extractions, 22 edges)

## Phase 3 — NLP pipeline and semantic search

- [x] Section segmentation with heading classifier that rejects table rows and prose with internal punctuation
- [x] Sentence-aware chunking with character and page offsets
- [x] Embedding backend: lazy load, model cache, batching, `auto | sentence_transformers | hash` with a hashed n-gram offline fallback
- [x] BGE query-instruction prefix applied to queries only (verified: on-topic query scores 0.91 / 0.71 / 0.42 against three passages)
- [x] BM25, dense cosine, hybrid RRF, optional cross-encoder rerank
- [x] Filters (year range, topic, venue, author, section kind, collection, paper IDs) and per-hit `scores` + `explanation`
- [x] `/api/v1/search` and `/api/v1/search/reindex`
- [x] Search UI with mode switching, filters and evidence display
- [~] Real-model run verified end to end: 7 arXiv papers → 1,692 chunks all embedded with BGE-small, BM25 and dense queries returning correct top hits

## Phase 4 — Intelligence features

- [x] Nine-slot structured analysis with verbatim evidence quote, section, page and char offsets per item
- [x] Missing fields reported as missing (`missing_fields`) rather than invented
- [x] Structured brief endpoint (`/papers/{id}/brief`)
- [x] Multi-paper comparison: dimensions, matrices, shared concepts, **conflicts vs. not-comparable** verdicts with reasons
- [x] Citation extraction plus cited-by / references via providers, with `in_library` flags and provider warnings
- [x] Content-similar related papers with reasons
- [x] Grounded assistant: extractive by default, optional LLM with citation-marker validation
- [~] Assistant refusal behaviour verified on 11 questions: on-topic answered at dense 0.77–0.85, off-topic refused at 0.43–0.59 against a 0.62 threshold. This is a smoke test, not a benchmark.
- [~] LLM path is implemented and guarded but **not exercised**, because no LLM key was configured during development

## Phase 5 — Knowledge graph

- [x] Evidence-backed edges (authored-by, studies, has-topic, uses-method, uses-dataset, has-limitation, cites, extends, improves, contradicts)
- [x] Every edge carries `evidence_quote`, section, page and confidence; edge detail endpoint exposes it
- [x] NetworkX analytics: connected components, centrality, ego neighbourhoods, subgraph search
- [x] `/api/v1/graph`, `/graph/concepts`, `/graph/neighbors/{id}`, `/graph/edges/{id}`
- [x] React Flow UI with filters, clusters, node search and evidence panel
- [~] Real run produced 268 edges across 7 papers; edge *precision* was not measured (see `docs/EVALUATION.md` §4)

## Phase 6 — Research gap discovery

- [x] Limitation clustering by theme with paper counts, shares and future-work mentions
- [x] Candidate directions with rationale, supporting papers, verbatim evidence, evidence strength, confidence label and suggested research questions
- [x] A disclaimer on every response stating these are evidence-weighted candidates, not claims of novelty
- [x] `/api/v1/gaps/discover` and the Gaps UI
- [~] No gold-standard evaluation exists for this task, so no accuracy figure is claimed

## Phase 7 — ML experiments and evaluation

- [x] SciFact downloader with SHA-256 recorded (`experiments/download_scifact.py`)
- [x] SciERC downloader with doc-level inclusive token offsets — **1,685/1,685 test mentions verified** after fixing a conditioning bug that had dropped 1,283
- [x] Retrieval benchmark: BM25, dense MiniLM / BGE-small / SciBERT, hybrid RRF, hybrid + rerank
- [x] Real metrics: P@K, Recall@K, MRR, nDCG@K, per-query latency, corpus encode time
- [x] Extraction evaluation: SciERC mention-string P/R/F1 + hand-labelled limitation gold set with confidence intervals
- [x] Ranking cache (`--reuse-rankings`) so a 66-minute SciBERT encode does not have to be repeated
- [x] Results stored as JSON with platform, CPU, RAM, GPU and package versions; Markdown reports generated from those files
- [x] Experiment Dashboard reading the artefacts, with an explicit empty state when no results exist
- [x] Real numbers reported in `docs/EVALUATION.md` (six systems; Hybrid RRF 0.702 and BGE-small 0.701 nDCG@10 on SciFact, a gap the protocol cannot resolve and does not claim as a win; SciBERT at 0.130 reported as the negative result it is)
- [~] Limitation-detector improvement (0.000 → 0.941 F1) is **in-sample** — the cue list was written after inspecting the misses. Disclosed inline in the report and the docs.

## Phase 8 — Finalization

- [x] Backend suite green: 41 passed
- [x] Frontend clean: `tsc --noEmit` exit 0 and `next build` exit 0 across all 12 pages
- [x] End-to-end smoke test against a real backend: all 12 pages returned HTTP 200, and health / meta / search / experiments returned live data through the runtime API proxy
- [x] Seed script for a populated library (both modes verified)
- [x] `README.md`, `docs/API.md`, `docs/EVALUATION.md`, `docs/SECURITY.md`
- [ ] **No automated frontend tests.** Vitest is installed and `npm test` is wired, but no test files have been written. The frontend is verified by typecheck, build and manual rendering only.
- [x] **Lint is clean.** `ruff check app tests` exits 0 across the backend (33 findings fixed: 26 via safe auto-fix, 7 dead-code removals by hand) and was verified locally against the same command CI runs. ESLint is still not configured for the frontend.
- [ ] **Docker images have never been built or run.** Docker is unavailable on this machine.
- [ ] **No CUDA code path has been exercised.** Torch here is a CPU build, so GPU batching and float16 paths are written but untested.
- [ ] No `pip-audit` / `npm audit` dependency scanning.

## Phase 9 — Deliberately out of scope

- Celery/Redis workers: ingestion runs synchronously in the request. Long imports block; a job queue is the obvious next step for a shared deployment.
- pgvector ANN serving: the default tested path is JSON vectors with numpy cosine search. The SQL is provided for when the corpus outgrows memory.
- Full S2ORC / ACL Anthology bulk ingestion (size and licensing).
- SPECTER2 evaluation (needs the `adapters` package).
- Authentication, multi-tenancy and rate limiting (see `docs/SECURITY.md` §1 and §7).
- A fresh, independently labelled limitation gold set to replace the in-sample number.

## Known issues carried forward

1. Two arXiv identifiers (2112.01488, 2212.10496) failed metadata retrieval during the real-library run. The failure is handled and reported; the cause was not investigated upstream.
2. The reranker costs ~4.5 s per query on CPU and is the reason it is off by default.
3. `sections.py` heading classification is heuristic. It rejects table rows and punctuated prose, but unusual layouts can still mislead section segmentation — 28 of 71 sampled sentences in the gold set were parser artefacts, which is a direct measure of this weakness.
4. The assistant's relevance gate is calibrated on one embedding family; a model swap requires re-tuning (thresholds are keyed per backend to make that explicit).
