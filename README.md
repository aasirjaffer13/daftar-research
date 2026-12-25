# DAFTAR · دفتر

**An AI-powered research intelligence workspace.** Import papers, search them semantically, extract their structure with evidence, compare them honestly, map how their ideas connect, and find the gaps worth working on.

[![Live demo](https://img.shields.io/badge/live-demo-2ea043?style=for-the-badge&logo=vercel&label=%20Try%20it%20live%20%E2%86%92)](https://frontend-gold-kappa-41.vercel.app)
[![CI](https://github.com/aasirjaffer13/daftar-research/actions/workflows/ci.yml/badge.svg?style=for-the-badge)](https://github.com/aasirjaffer13/daftar-research/actions/workflows/ci.yml)

<p>
  <img alt="backend" src="https://img.shields.io/badge/backend-FastAPI%20%2B%20SQLAlchemy-1f6feb?style=flat-square">
  <img alt="frontend" src="https://img.shields.io/badge/frontend-Next.js%2015%20%2B%20TypeScript-111?style=flat-square">
  <img alt="tests" src="https://img.shields.io/badge/backend%20tests-48%20passing-2ea043?style=flat-square">
  <img alt="lint" src="https://img.shields.io/badge/ruff-clean-2ea043?style=flat-square">
  <img alt="models" src="https://img.shields.io/badge/embeddings-BGE--small%20%2F%20MiniLM%20%2F%20SciBERT-6e40c9?style=flat-square">
  <img alt="python" src="https://img.shields.io/badge/python-3.11%2B-3776ab?style=flat-square&logo=python&logoColor=white">
  <img alt="node" src="https://img.shields.io/badge/node-20%2B-339933?style=flat-square&logo=node.js&logoColor=white">
</p>

> **Live instance:** **[frontend-gold-kappa-41.vercel.app](https://frontend-gold-kappa-41.vercel.app)** — Next.js on Vercel, FastAPI on Railway, seeded with a real demo library (4 papers, 128 embedded chunks, 41 evidence-backed graph edges). Every page there runs the real stack described in this README. Deployment recipe: **[docs/DEPLOYMENT.md](docs/DEPLOYMENT.md)**.

> DAFTAR (Arabic *daftar*, "notebook, register") is built on one rule: **nothing is invented.** Every extracted field, graph edge, comparison cell and assistant sentence points at the sentence it came from. When the evidence is missing, DAFTAR says so instead of filling the space.

---

## 60-second tour

Open the [live demo](https://frontend-gold-kappa-41.vercel.app) and click through:

| Page | What you'll see |
| --- | --- |
| [Library](https://frontend-gold-kappa-41.vercel.app/library) | The seeded papers, facets, filters — the listing bug that started this deployment is fixed and battle-tested |
| [Search](https://frontend-gold-kappa-41.vercel.app/search) | Hybrid BM25 + dense retrieval, each hit explaining *why* it ranked |
| [Explorer](https://frontend-gold-kappa-41.vercel.app/explorer) | Paper anatomy: sections, chunks, embeddings |
| [Analysis](https://frontend-gold-kappa-41.vercel.app/analysis) | The 9 evidence-backed slots, each with a verbatim quote |
| [Graph](https://frontend-gold-kappa-41.vercel.app/graph) | Papers, methods, datasets and limitations as a traversable graph — click an edge to see the sentence that created it |
| [Gaps](https://frontend-gold-kappa-41.vercel.app/gaps) | Limitations aggregated into research-gap candidates, framed as candidates, never as promises |
| [Assistant](https://frontend-gold-kappa-41.vercel.app/assistant) | A grounded assistant that refuses when retrieval doesn't cover the question |

---

## Why it is different

Most "AI research tools" summarise a paper and hope you don't check. DAFTAR is built around auditability:

| Concern | What DAFTAR does |
| --- | --- |
| Can I trust the extraction? | Every one of the 9 analysis slots carries a verbatim quote, section, page and character offsets. |
| Can I trust the answer? | The assistant refuses when retrieval doesn't cover the question, and shows the similarity/coverage numbers behind the refusal. |
| Are these papers even comparable? | Comparison returns `comparable` / `partially comparable` / `not comparable` with reasons — it will tell you two papers used different datasets rather than implying one beat the other. |
| Is this a real research gap? | Gap candidates are labelled as *evidence-weighted candidates*, carry a mandatory disclaimer, and never claim novelty. |
| Are the benchmark numbers real? | Yes. Every number in `docs/EVALUATION.md` came from scripts in `experiments/` on this machine, including a result that made SciBERT look bad. |

---

## Features

### Ingestion
PDF upload · DOI · arXiv ID · URL · raw text · batch import · external search through OpenAlex and arXiv. Deduplication by hash, DOI, arXiv ID and normalised title. Metadata resolved through OpenAlex → Crossref → Semantic Scholar with graceful fallback.

### Search
BM25, dense embeddings, and hybrid reciprocal-rank fusion, with an optional cross-encoder reranker. Filters on year, topic, venue, author, section and collection. Each hit explains *why* it ranked — which signals fired, which terms matched.

### Analysis
Nine structured slots per paper — problem statement, hypothesis, contribution, methodology, datasets, metrics, findings, limitations, future work — each backed by a sentence you can highlight in the PDF. A missing field is reported as missing.

### Comparison
Up to six papers side by side: dimension matrices, shared methods and datasets, genuine conflicts, comparability verdicts, and a timeline showing method evolution.

### Knowledge graph
Papers, authors, topics, methods, datasets and limitations as a traversable graph (React Flow), with clustering, centrality and evidence on every edge. Click an edge to see the sentence that created it.

### Gap discovery
Limitations aggregated by theme across the library, then turned into candidate directions with supporting papers, verbatim evidence, an evidence-strength score and suggested research questions — always framed as candidates.

### Citation intelligence
References and cited-by from the parsed PDF and external providers, merged, with `in_library` flags so you know what you can open. Plus content-similar papers independent of citation links.

### Grounded assistant
Extractive by default (fully local, no API key), or LLM-backed with citation-marker validation if you configure one. Conversations persist with their citations.

### Experiment dashboard
Reads the measured artefacts in `experiments/results/` directly. No hardcoded numbers.

---

## Quick start

### Prerequisites
- Python 3.11+ (developed on 3.13)
- Node 20+ (developed on 24)
- ~4 GB of free disk for model weights

### 1. Backend

```bash
cd backend
pip install -r requirements.txt
uvicorn app.main:app --reload --port 8000
```

Open http://localhost:8000/docs for the interactive API.

The first request that needs embeddings downloads `BAAI/bge-small-en-v1.5` (~130 MB) and takes about a minute. If the download fails, the app falls back to an offline hashed embedder and keeps working — `/api/v1/meta` tells you which is active.

### 2. Frontend

```bash
cd frontend
npm install
npm run dev
```

Open http://localhost:3000.

### 3. Put something in it

```bash
python scripts/seed_demo.py            # 7 real arXiv papers (needs network)
python scripts/seed_demo.py --offline  # 3 clearly-labelled sample documents
```

Then visit the Dashboard, Search and Knowledge Graph.

### Docker alternative

```bash
cd infrastructure
docker compose up --build
```

Frontend on :3000, backend on :8000. Add `--profile postgres` for PostgreSQL 16 with pgvector.

*Honesty note:* the backend image (`backend/Dockerfile`) is **proven in production** — it is the exact image Railway builds and serves today. The multi-service compose stack (frontend + optional Postgres profile) is written and CI-validated (`docker compose config`), but was never executed on the development machine, which has no Docker.

---

## Deployment

The live instance runs on two free-tier hosts with no code changes:

| Piece | Host | Notes |
| --- | --- | --- |
| Frontend | **Vercel** | one env var: `DAFTAR_BACKEND_URL`, read per request by the `/api/*` proxy |
| Backend | **Railway** | built from `backend/Dockerfile`; binds injected `PORT`; drops to a non-root user after repairing volume ownership |
| Data | **Railway volume** | 500 MB at `/app/data` — SQLite + uploaded PDFs survive redeploys |

Moving a library from a local machine into any hosted instance is one command each way:
`scripts/export_seed.py` produces a zip, and the token-gated `POST /api/v1/admin/seed`
merges it (idempotent, never overwrites, per-table counts in the response).
The route 404s unless `DAFTAR_SEED_TOKEN` is set — arm it, import, disarm it.

Full walkthrough, environment tables and the failure modes found on the way
(volume permissions, `PORT` binding, the silent-import bug): **[docs/DEPLOYMENT.md](docs/DEPLOYMENT.md)**.

---

## Project structure

```
daftar research/
├── backend/                  FastAPI application
│   ├── app/
│   │   ├── api/routes/       system · papers · search · intelligence · graph · admin
│   │   ├── core/             config, logging, typed errors
│   │   ├── db/               SQLAlchemy models and session
│   │   ├── pipelines/        PDF parsing, sections, chunking, references, ingest
│   │   ├── retrieval/        embeddings, BM25, rerank, search service
│   │   ├── extraction/       lexicon, 9-slot analysis, optional LLM
│   │   ├── graph/            edge builder + NetworkX analytics
│   │   ├── services/         ingestion, papers, analysis, assistant, gaps, citations
│   │   └── schemas/          Pydantic contracts
│   ├── scripts/              precache_model.py (build-time model download)
│   ├── tests/                48 tests
│   ├── Dockerfile            production image (Railway builds this)
│   └── docker-entrypoint.sh  volume chown, then drop to non-root
├── frontend/                 Next.js 15 app (12 pages)
├── experiments/              reproducible ML evaluation
│   ├── retrieval_benchmark.py
│   ├── extraction_eval.py
│   ├── results/              raw JSON with hardware + package metadata
│   ├── reports/              generated Markdown
│   └── gold/                 hand-labelled limitation set
├── infrastructure/           Dockerfiles, compose, pgvector SQL
├── scripts/                  seed_demo.py · export_seed.py
└── docs/                     architecture, models, API, evaluation, security, deployment, plan
```

---

## Configuration

Everything is environment-driven with a `DAFTAR_` prefix. Copy `.env.example` to `.env`. No secrets are committed.

The settings that matter most:

| Variable | Default | Why you would change it |
| --- | --- | --- |
| `DAFTAR_EMBEDDING_MODEL` | `BAAI/bge-small-en-v1.5` | best measured quality/latency trade-off here; swap for MiniLM on very weak hardware |
| `DAFTAR_EMBEDDING_BACKEND` | `auto` | `hash` runs fully offline with no model download |
| `DAFTAR_ENABLE_RERANKER` | `false` | costs ~4.5 s/query on CPU; measured *lower* nDCG than plain BGE on SciFact |
| `DAFTAR_LLM_PROVIDER` | `none` | `openai_compatible` or `ollama` to enable LLM answers |
| `DAFTAR_DATABASE_URL` | SQLite in `backend/data/` | point at PostgreSQL + pgvector for larger corpora |
| `DAFTAR_OA_PDF_DOWNLOAD` | `false` | set true to fetch open-access PDFs on DOI import |
| `DAFTAR_SEED_TOKEN` | *(empty)* | arms the one-off `POST /admin/seed` library import on a hosted instance; empty = route 404s |

See `docs/ARCHITECTURE.md` for the full surface.

---

## Measured results

Retrieval on BEIR SciFact (5,183 documents, 300 queries), CPU only:

| System | nDCG@10 | Recall@10 | MRR | Query latency |
| --- | --- | --- | --- | --- |
| Hybrid RRF (BM25 + BGE-small) | **0.702** | **0.832** | **0.672** | 60 ms |
| Dense — BGE-small-en-v1.5 | 0.701 | 0.828 | 0.671 | 52 ms |
| Hybrid RRF + cross-encoder rerank | 0.682 | 0.813 | 0.654 | 6,868 ms |
| BM25 (Okapi) | 0.665 | 0.782 | 0.638 | 8 ms |
| Dense — all-MiniLM-L6-v2 | 0.645 | 0.783 | 0.611 | 31 ms |
| Dense — SciBERT (mean pooling) | 0.130 | 0.207 | 0.125 | 57 ms |

Dense BGE-small remains the shipped default. Hybrid RRF now tops the table, but only by 0.0013 nDCG@10 — this benchmark produces no per-query test, so that gap is reported as measured and **not** claimed as a win; it would not justify carrying a second, BM25 index for. What hybrid does buy is depth: Recall@50 rises from 0.933 to 0.944, and it costs 60 ms instead of 52 ms. The cross-encoder reranker is available and off by default: it reorders the top 50 hybrid candidates for 4.7% *worse* nDCG@10 at roughly 115× the query latency. SciBERT's 0.130 is a genuine negative result and is recorded so nobody repeats the experiment expecting otherwise.

The rerank latency above is reranking time alone; end-to-end it adds to the hybrid cost. Latency rows are means over 300 queries on the machine noted in `docs/EVALUATION.md`.

Full protocols, threats to validity and the extraction evaluation are in **[docs/EVALUATION.md](docs/EVALUATION.md)**.

---

## Design

Deep charcoal ground, warm ivory surfaces, muted manuscript-brown accents, serif headings. No glassmorphism, no neon gradients, no generic AI-dashboard look. The interface is meant to read like a well-set research notebook.

---

## Documentation

| Document | Contents |
| --- | --- |
| [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md) | How the live instance runs; reproducing it; moving a library; deployment failure modes |
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | System design, module boundaries, data model |
| [docs/API.md](docs/API.md) | Task-oriented API guide, all 40 operations |
| [docs/EVALUATION.md](docs/EVALUATION.md) | Measured results, protocols, validity threats, what is *not* measured |
| [docs/MODEL_SELECTION.md](docs/MODEL_SELECTION.md) | Model choices against the hardware budget |
| [docs/DEPENDENCIES.md](docs/DEPENDENCIES.md) | Required vs. optional dependencies, external APIs |
| [docs/SECURITY.md](docs/SECURITY.md) | Auth model, secrets, data residency, SSRF surface |
| [docs/PLAN.md](docs/PLAN.md) | What is done, what is partially done, what is not done |

---

## Testing

```bash
cd backend && pytest -q          # 48 tests
cd backend && ruff check app tests  # lint, clean
cd frontend && npm run typecheck # tsc --noEmit
cd frontend && npm run build     # production build, all 12 pages
```

Tests run against a temporary SQLite database with a forced hashed embedder, reranker disabled and LLM disabled — so the suite never downloads a model and finishes in seconds. CI runs the same suite plus `ruff` and a compose-file validation on every push.

---

## Status and honest limitations

Implemented and verified: ingestion, retrieval, analysis, comparison, graph, gaps, citations, assistant, experiment dashboard, all 12 frontend pages (typecheck + build + live smoke test), and a production deployment (Vercel + Railway) with the library seeded through the import path and every page re-verified against the live URLs.

**Not verified or missing, stated openly:**

- **The live deployment has no authentication.** Anyone with the URL can read the demo library and upload papers. That is deliberate for a public demo — do not use an unmodified deployment for sensitive material.
- No automated frontend tests (Vitest is wired, no tests written).
- The compose stack (frontend + optional Postgres) was never executed locally — no Docker on the development machine. The backend image *is* proven: Railway builds and serves it. CI validates the compose file's syntax.
- No CUDA path was exercised (torch here is a CPU build).
- The limitation detector's 0.941 F1 is **in-sample** and over-optimistic; the unbiased baseline is 0.000.
- The assistant's refusal gate was checked on 11 questions — a smoke test, not a benchmark.
- No gold standard exists here for gap discovery or comparison quality, so no accuracy is claimed for either.

See [docs/PLAN.md](docs/PLAN.md) for the complete, itemised record.

---

## License

No license file is included. Treat it as all rights reserved until one is added.
