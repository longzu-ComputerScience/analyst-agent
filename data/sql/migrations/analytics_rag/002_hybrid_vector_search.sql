-- Apply to analytics_rag as rag_migrator. Keep embedding JSONB during transition;
-- embedding_vector is the typed pgvector column used for ANN retrieval.
ALTER TABLE embeddings
  ADD COLUMN IF NOT EXISTS embedding_vector vector(1536);

UPDATE embeddings
SET embedding_vector = embedding::text::vector(1536)
WHERE embedding_vector IS NULL;

ALTER TABLE embeddings
  ALTER COLUMN embedding_vector SET NOT NULL;

CREATE INDEX IF NOT EXISTS ix_embeddings_vector_hnsw
  ON embeddings USING hnsw (embedding_vector vector_cosine_ops);
