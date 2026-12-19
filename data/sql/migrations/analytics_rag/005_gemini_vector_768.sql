-- Migration 005: Update embedding vector dimension to 768 for Gemini embedding support
BEGIN;

DROP INDEX IF EXISTS ix_embeddings_vector_hnsw;
ALTER TABLE embeddings ALTER COLUMN embedding_vector TYPE vector(768);
CREATE INDEX ix_embeddings_vector_hnsw ON embeddings USING hnsw (embedding_vector vector_cosine_ops);

COMMIT;
