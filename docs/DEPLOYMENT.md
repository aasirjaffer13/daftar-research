# Deployment

How DAFTAR runs in production, and how to reproduce or move it.

The live instance:

| Piece | Host | Address |
| --- | --- | --- |
| Frontend (Next.js 15) | Vercel | https://frontend-gold-kappa-41.vercel.app |
| Backend (FastAPI) | Railway, Docker image | https://backend-production-ce69f8ef.up.railway.app |
| Interactive API docs | Railway | https://backend-production-ce69f8ef.up.railway.app/docs |
| Data | Railway volume (500 MB) mounted at `/app/data` | SQLite + uploaded PDFs |

---

## Architecture

```
Browser
  │
  ▼
Vercel (Next.js, 12 pages)
  │  frontend/app/api/[...path]/route.ts
  │  proxies /api/* → DAFTAR_BACKEND_URL (read per request)
  ▼
Railway (FastAPI in Docker, non-root user)
  │  /app/data ← persistent volume (SQLite + uploads)
  ▼
SQLite (WAL) ─ embeddings, extractions, graph edges, citations
```

The frontend never calls the backend origin from the browser — everything goes
through the same-origin `/api/*` proxy. `DAFTAR_BACKEND_URL` is a server-side
variable only, which keeps the backend off the public CORS surface.

---

## Backend on Railway

The image is built from `backend/Dockerfile` (Railway builds `backend/` as its
own service). What that Dockerfile handles for you:

- **CPU-only torch** from `download.pytorch.org/whl/cpu` (~2 GB image, not ~7 GB).
- **Model weights pre-cached at build time** (`backend/scripts/precache_model.py`)
  so cold starts are fast; if the download fails the app degrades to the hashed
  n-gram embedder instead of crashing.
- **`PORT` binding** — PaaS platforms inject `PORT` and route traffic only to it.
  The entry command binds `${PORT:-8000}`.
- **Non-root user** (`daftar`, uid 10001) plus `backend/docker-entrypoint.sh`,
  which runs as root *only* to repair volume ownership (`chown` the bind-mounted
  `/app/data`) and then drops privileges via `gosu`. Without this, startup dies
  with `PermissionError` because Railway mounts the volume as root.

Environment variables that matter in production:

| Variable | Value in the live deployment | Why |
| --- | --- | --- |
| `DAFTAR_ENV` | `production` | |
| `DAFTAR_DATA_DIR` | `/app/data` | on the volume |
| `DAFTAR_DATABASE_URL` | `sqlite:////app/data/daftar.db` | on the volume |
| `DAFTAR_EMBEDDING_DEVICE` | `cpu` | no GPU on Railway |
| `DAFTAR_ENABLE_RERANKER` | `false` | measured *worse* nDCG at ~115× latency |
| `DAFTAR_LLM_PROVIDER` | `none` | extractive assistant, no API key |
| `DAFTAR_CORS_ORIGINS` | the Vercel origin | safety net; the proxy is same-origin |
| `DAFTAR_SEED_TOKEN` | set during seeding, then **unset** | arms/disarms `POST /admin/seed` |

Health check: `GET /api/v1/health` → `{"status":"ok","database":true}`.
Railway's own container healthcheck uses the same endpoint (60 s start period —
the first boot loads the embedding model).

---

## Frontend on Vercel

1. Import the repo root's `frontend/` directory as a Vercel project.
2. Set one production environment variable:
   `DAFTAR_BACKEND_URL=https://<your-backend>.up.railway.app`
3. Redeploy. The `/api/*` proxy reads this variable per request, so a backend
   move only needs the variable updated — no code change.

---

## Moving a library into a hosted instance

`backend/data/` is gitignored, so a fresh deployment starts empty. DAFTAR ships
a one-off import path:

```bash
# 1. On the machine that has the library:
python scripts/export_seed.py --out seed.zip
# → checkpointed daftar.db + uploaded PDFs, ~1 MB for a small library

# 2. Arm the endpoint on the host (Railway → service variable), then:
curl -X POST https://<backend>/api/v1/admin/seed \
     -H "X-Seed-Token: $DAFTAR_SEED_TOKEN" \
     -F "archive=@seed.zip"

# 3. Disarm: unset DAFTAR_SEED_TOKEN. The route 404s when the token is empty.
```

Behaviour: merge-only (`INSERT OR IGNORE`), idempotent, never overwrites rows,
uploads copied to the volume, `pdf_path` values rewritten to the hosted upload
dir. The response reports per-table `read` / `written` / `filled` / `skipped`,
so a silent partial import is impossible — that reporting exists because the
first version *did* silently import zero rows (see the test suite:
`backend/tests/test_admin_seed.py`).

---

## Honest limitations of this deployment

- **No authentication.** The live demo is open by design — anyone with the URL
  can read the library and upload papers. Do not point a public deployment at
  sensitive material; add auth in front of the backend (or keep the backend URL
  private and put access control at the edge) before using it for real work.
- **SQLite on a volume.** Fine for a single-user/small-team research library
  (the seeded instance holds 4 papers / 128 chunks comfortably). For larger
  corpora use the PostgreSQL 16 + pgvector profile in
  `infrastructure/docker-compose.yml` and set `DAFTAR_DATABASE_URL`.
- **Compose stack not exercised.** The backend image is proven in production
  (Railway), but the multi-service compose stack (frontend + optional Postgres)
  is written, CI-validated with `docker compose config`, and not executed here.
- **Restarts replay from the volume.** DB and uploads persist across redeploys;
  anything written outside `/app/data` does not.
