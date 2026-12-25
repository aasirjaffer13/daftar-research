# DAFTAR backend image (Railway / any build whose context is `backend/`).
#
# This is the same image as infrastructure/Dockerfile.backend, kept at the
# service root so hosts that build from a subdirectory context (Railway deploys
# `backend/` as its own service) can find it without changing build context.
# Keep the two files in sync when dependencies change.

FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 \
    HF_HOME=/opt/hf-cache \
    TOKENIZERS_PARALLELISM=false

WORKDIR /app

# libgomp1 is needed by torch; PyMuPDF ships its own wheels.
RUN apt-get update \
 && apt-get install -y --no-install-recommends libgomp1 curl gosu \
 && rm -rf /var/lib/apt/lists/*

COPY requirements.txt requirements-optional.txt ./

# CPU-only torch keeps the image ~2 GB instead of ~7 GB.
RUN pip install --index-url https://download.pytorch.org/whl/cpu torch \
 && pip install -r requirements.txt

# Pre-cache the embedding weights so the first request is fast. A failed
# download is not fatal: the app falls back to the hashed n-gram embedder.
COPY scripts/precache_model.py ./scripts/precache_model.py
RUN python scripts/precache_model.py

COPY app ./app

RUN mkdir -p /app/data/uploads && \
    useradd --create-home --uid 10001 daftar && \
    chown -R daftar:daftar /app /opt/hf-cache

COPY docker-entrypoint.sh /usr/local/bin/docker-entrypoint.sh
RUN chmod +x /usr/local/bin/docker-entrypoint.sh

ENV DAFTAR_DATA_DIR=/app/data \
    DAFTAR_DATABASE_URL=sqlite:////app/data/daftar.db \
    DAFTAR_EXPERIMENTS_DIR=/app/experiments

# Railway (and most PaaS) inject PORT and route traffic only to it, so the
# server must bind that value. Defaults to 8000 for local `docker run`.
ENV PORT=8000
EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=60s --retries=5 \
  CMD curl -fsS "http://127.0.0.1:${PORT}/api/v1/health" || exit 1

# Starts as root only to repair volume ownership, then drops to `daftar`.
ENTRYPOINT ["/usr/local/bin/docker-entrypoint.sh"]
CMD ["sh", "-c", "exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
