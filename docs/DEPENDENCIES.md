# DAFTAR — External Dependencies & API Requirements

Everything in the "Core (no key)" tier is sufficient to run DAFTAR fully. Keyed services are optional enhancements.

## 1. Metadata & literature APIs

| Service | Used for | Auth | Limits / notes | Fallback |
|---|---|---|---|---|
| **Crossref** `api.crossref.org` | DOI metadata (title, authors, venue, year, references, abstract) | None (polite pool with `mailto`) | Set `CROSSREF_MAILTO` for polite pool; be gentle (~1 req/s) | OpenAlex → text-derived metadata |
| **OpenAlex** `api.openalex.org` | metadata, abstracts (inverted index), cited-by, references | None; optional free API key for higher limits | 100k/day polite pool | Crossref |
| **Semantic Scholar Graph API** | citation counts, references, cited-by, paper search | Optional `S2_API_KEY` (unauthenticated is heavily rate-limited) | Without key: expect 429s; client backs off | OpenAlex |
| **arXiv API** `export.arxiv.org/api/query` | arXiv metadata + open-access PDF download | None | 1 req / 3 s recommended; keep `ARXIV_MAX_PDF_MB` small | — |
| **OpenAlex / Unpaywall PDFs** | open-access PDF for DOI import when available | `UNPAYWALL_EMAIL` for Unpaywall | Only download when `OA_PDF_DOWNLOAD=true` | metadata-only import |

All clients: timeouts (10 s), retry with exponential backoff on 429/5xx, `User-Agent: DAFTAR/0.1 (mailto:...)`, never throw raw HTML into the pipeline.

## 2. ML models & libraries (Hugging Face Hub, no key)

| Model | License | Size | Required? |
|---|---|---|---|
| `BAAI/bge-small-en-v1.5` | MIT | ~130 MB | default embedding (downloaded on first use) |
| `sentence-transformers/all-MiniLM-L6-v2` | Apache-2.0 | ~90 MB | fast fallback |
| `allenai/scibert_scivocab_uncased` | Apache-2.0 | ~440 MB | experiment comparison |
| `cross-encoder/ms-marco-MiniLM-L-6-v2` | Apache-2.0 | ~90 MB | optional reranker |

Set `HF_HOME` to relocate the cache. Offline mode: `HF_HUB_OFFLINE=1` and `EMBEDDING_BACKEND=hash` (or a cached model).

## 3. Datasets (public)

| Dataset | Use | Source | Licence | Size |
|---|---|---|---|---|
| **BEIR SciFact** | retrieval benchmark (corpus, queries, qrels) | `public.ukp.informatik.tu-darmstadt.de/thakur/BEIR/datasets/scifact.zip` | CC BY-NC 2.0 (dataset); BEIR Apache-2.0 code | ~15 MB |
| **SciERC** | scientific NER extraction evaluation | `https://huggingface.co/datasets/allenai/scierc` (or `DFKI-SLT/scierc`) | CC BY 4.0 (as published by AllenAI) | ~2 MB |
| **DAFTAR limitation gold set** | evaluation of limitations/future-work extraction | authored in-repo from real arXiv abstracts (CC-BY arXiv papers), `experiments/data/gold_limitations.json` | CC BY 4.0 (our annotations) | 16 abstracts × 3 fields |
| **SciFact subset for ingestion demo** | optional seed corpus | BEIR SciFact abstracts | CC BY-NC 2.0 | small |

Large corpora (full S2ORC ~ several GB, full ACL Anthology) are deliberately **not** required. SciFact (~5k abstracts) is enough to demonstrate and benchmark retrieval on the target hardware.

## 4. Runtime services

| Dependency | Required? | Notes |
|---|---|---|
| Python ≥ 3.11 | yes | verified on 3.13 |
| Node ≥ 20 | yes for frontend | verified on 24 |
| SQLite (stdlib) | default DB | zero setup |
| PostgreSQL 16 + pgvector | optional (Docker Compose) | set `DATABASE_URL=postgresql+psycopg://...` |
| Redis + Celery | optional | present in docker-compose only for background ingestion when `USE_CELERY=true`; default is in-process background tasks |
| Docker | optional locally | required for the compose deployment |
| FAISS (`faiss-cpu`) | optional | local vector index accelerator |
| spaCy `en_core_sci_sm` | optional | richer entity extraction |

## 5. Python dependencies (backend)

`fastapi`, `uvicorn[standard]`, `pydantic`, `pydantic-settings`, `sqlalchemy>=2.0`, `python-multipart`, `httpx`, `pymupdf`, `numpy`, `scikit-learn`, `networkx`, `rank-bm25`, `torch` (CPU wheel ok), `transformers`, `sentence-transformers`, `psycopg[binary]` (postgres only), `pgvector` (optional), `faiss-cpu` (optional), `pytest`, `pytest-cov`, `ruff`.

## 6. Frontend dependencies

`next`, `react`, `react-dom`, `typescript`, `tailwindcss`, `postcss`, `autoprefixer`, `clsx`, `tailwind-merge`, `class-variance-authority`, `lucide-react`, `framer-motion`, `@xyflow/react`, `recharts`, `sonner` (toasts), `vitest`, `@testing-library/react`, `jsdom`.

## 7. Environment variables

See `.env.example`. None are hardcoded; secrets are only read from the environment.

## 8. API keys summary

| Key | Required | Effect if missing |
|---|---|---|
| `S2_API_KEY` | no | Semantic Scholar calls may 429; OpenAlex is used |
| `OPENALEX_API_KEY` | no | polite pool only |
| `CROSSREF_MAILTO` / `UNPAYWALL_EMAIL` | no | polite pool unavailable |
| `LLM_API_KEY` | no | assistant runs extractive grounded mode, LLM features disabled |
