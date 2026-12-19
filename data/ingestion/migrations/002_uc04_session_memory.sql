CREATE TABLE session_memory (
  session_id UUID PRIMARY KEY REFERENCES sessions(id) ON DELETE CASCADE,
  checkpoint_ref JSONB,
  principal_snapshot JSONB,
  summary JSONB,
  summary_through BIGINT NOT NULL DEFAULT 0 CHECK (summary_through >= 0),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
COMMENT ON TABLE session_memory IS 'UC04 private session checkpoint pointer and validated context summary.';
