CREATE DATABASE analytics_rag;
BEGIN;

CREATE TABLE documents (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  doc_type VARCHAR(32) NOT NULL CHECK (doc_type IN ('table','column','metric','join_rule','example','event','other')),
  source_ref TEXT NOT NULL,
  content_hash CHAR(64) NOT NULL,
  version INTEGER NOT NULL DEFAULT 1 CHECK (version > 0),
  based_on_version INTEGER,
  active BOOLEAN NOT NULL DEFAULT TRUE,
  title VARCHAR(255),
  source_content TEXT,
  metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  UNIQUE (source_ref, version)
);
COMMENT ON TABLE documents IS 'Nguồn tri thức và phiên bản; source_ref có thể trỏ đến bảng/cột/chỉ số/sự kiện.';

CREATE TABLE chunks (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  document_id UUID NOT NULL REFERENCES documents(id) ON UPDATE RESTRICT ON DELETE RESTRICT,
  ordinal INTEGER NOT NULL CHECK (ordinal >= 0),
  content TEXT NOT NULL,
  metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
  version INTEGER NOT NULL DEFAULT 1 CHECK (version > 0),
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  UNIQUE (document_id, version, ordinal)
);

CREATE TABLE embeddings (
  chunk_id UUID NOT NULL REFERENCES chunks(id) ON UPDATE RESTRICT ON DELETE RESTRICT,
  model_id VARCHAR(128) NOT NULL,
  dimension INTEGER NOT NULL CHECK (dimension > 0),
  embedding JSONB NOT NULL CHECK (jsonb_typeof(embedding) = 'array'),
  embedding_vector vector(768) NOT NULL,
  knowledge_version VARCHAR(64) NOT NULL,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  PRIMARY KEY (chunk_id, model_id, knowledge_version)
);
COMMENT ON TABLE embeddings IS 'Lưu embedding JSONB để tương thích và vector(768) có HNSW index cho dense retrieval.';

CREATE TABLE chunk_terms (
  chunk_id UUID NOT NULL REFERENCES chunks(id) ON UPDATE RESTRICT ON DELETE RESTRICT,
  term TEXT NOT NULL,
  tf INTEGER NOT NULL CHECK (tf > 0),
  PRIMARY KEY (chunk_id, term)
);

CREATE TABLE index_jobs (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  document_id UUID NOT NULL REFERENCES documents(id) ON UPDATE RESTRICT ON DELETE RESTRICT,
  state VARCHAR(16) NOT NULL DEFAULT 'queued' CHECK (state IN ('queued','claimed','succeeded','failed','cancelled')),
  source_version INTEGER NOT NULL CHECK (source_version > 0),
  activation JSONB,
  attempts INTEGER NOT NULL DEFAULT 0 CHECK (attempts >= 0),
  available_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  lease_until TIMESTAMPTZ,
  claimed_by VARCHAR(128),
  error_safe JSONB,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  finished_at TIMESTAMPTZ
);

CREATE TABLE knowledge_releases (
  version VARCHAR(64) PRIMARY KEY,
  state VARCHAR(16) NOT NULL CHECK (state IN ('draft','building','published','retired','failed')),
  published_at TIMESTAMPTZ,
  source_schema_version VARCHAR(64) NOT NULL,
  notes TEXT,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  CONSTRAINT ck_release_published_time CHECK (state <> 'published' OR published_at IS NOT NULL)
);

CREATE INDEX ix_documents_type_active ON documents(doc_type, active);
CREATE INDEX ix_documents_content_hash ON documents(content_hash);
CREATE INDEX ix_chunks_metadata_gin ON chunks USING GIN(metadata);
CREATE INDEX ix_chunk_terms_term ON chunk_terms(term, chunk_id);
CREATE INDEX ix_embeddings_model_version ON embeddings(model_id, knowledge_version);
CREATE INDEX ix_embeddings_vector_hnsw ON embeddings USING hnsw (embedding_vector vector_cosine_ops);
CREATE INDEX ix_index_jobs_claim ON index_jobs(state, available_at);
CREATE INDEX ix_index_jobs_lease ON index_jobs(lease_until) WHERE state = 'claimed';
CREATE INDEX ix_releases_state_published ON knowledge_releases(state, published_at DESC);

COMMIT;
