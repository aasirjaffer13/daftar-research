# Optional pgvector schema for PostgreSQL deployments.
#
# The default local setup uses SQLite with JSON-serialised float lists and numpy
# cosine search (see backend/app/retrieval/embeddings.py). This file is applied
# only when DAFTAR_DATABASE_URL points at PostgreSQL; the application still
# stores embeddings in the portable `chunk_embeddings.vector` JSON column and
# uses this table as an additional, indexed copy for large corpora.
--
-- Apply with:
--   psql "$DAFTAR_DATABASE_URL" -f infrastructure/sql/001_pgvector.sql

CREATE EXTENSION IF NOT EXISTS vector;

-- Mirror of the portable chunk_embeddings table with a real vector column.
-- vector dimensionality is fixed at 384 because the default model is
-- BAAI/bge-small-en-v1.5; recreate this table if you switch to a model with a
-- different hidden size (e.g. 768 for SciBERT).
CREATE TABLE IF NOT EXISTS chunk_vectors_384 (
    chunk_id     INTEGER PRIMARY KEY
                 REFERENCES chunks(id) ON DELETE CASCADE,
    paper_id     INTEGER NOT NULL REFERENCES papers(id) ON DELETE CASCADE,
    model        TEXT    NOT NULL,
    embedding    vector(384) NOT NULL
);

-- Cosine distance index. HNSW is preferred over IVFFlat because it does not
-- need a training pass over existing rows and stays accurate as the corpus
-- grows incrementally, which matches how papers are imported one at a time.
CREATE INDEX IF NOT EXISTS chunk_vectors_384_embedding_idx
    ON chunk_vectors_384
    USING hnsw (embedding vector_cosine_ops)
    WITH (m = 16, ef_construction = 64);

CREATE INDEX IF NOT EXISTS chunk_vectors_384_model_idx
    ON chunk_vectors_384 (model);

-- Example similarity query used by the hybrid retriever when pgvector is on:
--
--   SELECT chunk_id, 1 - (embedding <=> $1) AS score
--   FROM chunk_vectors_384
--   WHERE model = $2
--   ORDER BY embedding <=> $1
--   LIMIT $3;
