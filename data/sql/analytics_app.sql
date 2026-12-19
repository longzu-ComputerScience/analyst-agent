CREATE DATABASE analytics_app;
BEGIN;

CREATE TABLE demo_users (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  display_name VARCHAR(120) NOT NULL,
  role VARCHAR(32) NOT NULL CHECK (role IN ('regional_manager','marketing_analyst','hr_staff','data_admin')),
  region_scope VARCHAR(16),
  scopes JSONB NOT NULL DEFAULT '[]'::jsonb CHECK (jsonb_typeof(scopes) = 'array'),
  enabled BOOLEAN NOT NULL DEFAULT TRUE,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  CONSTRAINT ck_demo_user_region CHECK (region_scope IS NULL OR region_scope IN ('BAC','TRUNG','NAM'))
);
COMMENT ON TABLE demo_users IS 'Danh tính demo; role/scope do backend xác minh, không tin giá trị tự gửi từ frontend.';

CREATE TABLE sessions (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  user_id UUID NOT NULL REFERENCES demo_users(id) ON UPDATE RESTRICT ON DELETE RESTRICT,
  title VARCHAR(255),
  status VARCHAR(24) NOT NULL DEFAULT 'active' CHECK (status IN ('active','archived')),
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE runs (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  session_id UUID NOT NULL REFERENCES sessions(id) ON UPDATE RESTRICT ON DELETE RESTRICT,
  requested_by UUID NOT NULL REFERENCES demo_users(id) ON UPDATE RESTRICT ON DELETE RESTRICT,
  parent_run_id UUID REFERENCES runs(id) ON UPDATE RESTRICT ON DELETE SET NULL,
  question TEXT NOT NULL CHECK (length(question) BETWEEN 1 AND 8000),
  mode VARCHAR(32) NOT NULL DEFAULT 'chat' CHECK (mode IN ('chat','root_cause','business_report')),
  status VARCHAR(32) NOT NULL DEFAULT 'queued' CHECK (status IN ('queued','running','waiting_approval','waiting_input','succeeded','failed','cancelled')),
  dataset_version VARCHAR(64),
  knowledge_version VARCHAR(64),
  policy_version VARCHAR(64),
  result_id UUID,
  error_safe JSONB,
  cancel_requested_at TIMESTAMPTZ,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  started_at TIMESTAMPTZ,
  finished_at TIMESTAMPTZ,
  CONSTRAINT ck_runs_finish_after_start CHECK (finished_at IS NULL OR started_at IS NULL OR finished_at >= started_at)
);

CREATE TABLE messages (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  session_id UUID NOT NULL REFERENCES sessions(id) ON UPDATE RESTRICT ON DELETE RESTRICT,
  run_id UUID REFERENCES runs(id) ON UPDATE RESTRICT ON DELETE SET NULL,
  role VARCHAR(16) NOT NULL CHECK (role IN ('user','assistant','system')),
  content_safe TEXT NOT NULL,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
COMMENT ON COLUMN messages.content_safe IS 'Nội dung đã xử lý PII; không dùng message làm nguồn cấp quyền.';

CREATE TABLE run_jobs (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  run_id UUID NOT NULL REFERENCES runs(id) ON UPDATE RESTRICT ON DELETE RESTRICT,
  operation VARCHAR(16) NOT NULL CHECK (operation IN ('start','resume','cancel')),
  state VARCHAR(16) NOT NULL DEFAULT 'queued' CHECK (state IN ('queued','claimed','completed','failed')),
  available_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  lease_until TIMESTAMPTZ,
  claimed_by VARCHAR(128),
  claim_version BIGINT NOT NULL DEFAULT 0 CHECK (claim_version >= 0),
  attempts INTEGER NOT NULL DEFAULT 0 CHECK (attempts >= 0),
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  completed_at TIMESTAMPTZ
);

CREATE TABLE run_events (
  run_id UUID NOT NULL REFERENCES runs(id) ON UPDATE RESTRICT ON DELETE RESTRICT,
  event_id BIGINT NOT NULL CHECK (event_id > 0),
  type VARCHAR(64) NOT NULL,
  payload_safe JSONB NOT NULL DEFAULT '{}'::jsonb,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  PRIMARY KEY (run_id, event_id)
);

CREATE TABLE approvals (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  run_id UUID NOT NULL REFERENCES runs(id) ON UPDATE RESTRICT ON DELETE RESTRICT,
  query_ref TEXT,
  sql_hash CHAR(64) NOT NULL,
  versions JSONB NOT NULL DEFAULT '{}'::jsonb,
  status VARCHAR(16) NOT NULL DEFAULT 'pending' CHECK (status IN ('pending','approved','rejected','alternative')),
  estimated_cost NUMERIC(18,4) CHECK (estimated_cost IS NULL OR estimated_cost >= 0),
  estimated_rows BIGINT CHECK (estimated_rows IS NULL OR estimated_rows >= 0),
  requested_by UUID NOT NULL REFERENCES demo_users(id) ON UPDATE RESTRICT ON DELETE RESTRICT,
  decided_by UUID REFERENCES demo_users(id) ON UPDATE RESTRICT ON DELETE RESTRICT,
  decided_at TIMESTAMPTZ,
  reason TEXT,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  CONSTRAINT ck_approval_decision CHECK ((status = 'pending' AND decided_at IS NULL) OR (status <> 'pending' AND decided_at IS NOT NULL))
);

CREATE TABLE query_executions (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  run_id UUID NOT NULL REFERENCES runs(id) ON UPDATE RESTRICT ON DELETE RESTRICT,
  step_key VARCHAR(128) NOT NULL,
  sql_safe TEXT,
  protected_sql_ref TEXT,
  sql_hash CHAR(64) NOT NULL,
  explain_summary JSONB,
  status VARCHAR(24) NOT NULL DEFAULT 'prepared' CHECK (status IN ('prepared','approved','running','succeeded','failed','blocked','timed_out')),
  result_id UUID,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  finished_at TIMESTAMPTZ,
  UNIQUE (run_id, step_key)
);

CREATE TABLE results (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  run_id UUID NOT NULL REFERENCES runs(id) ON UPDATE RESTRICT ON DELETE RESTRICT,
  owner_id UUID NOT NULL REFERENCES demo_users(id) ON UPDATE RESTRICT ON DELETE RESTRICT,
  scope_snapshot JSONB NOT NULL DEFAULT '{}'::jsonb,
  columns_json JSONB NOT NULL DEFAULT '[]'::jsonb CHECK (jsonb_typeof(columns_json) = 'array'),
  rows_safe JSONB NOT NULL DEFAULT '[]'::jsonb CHECK (jsonb_typeof(rows_safe) = 'array'),
  row_count BIGINT NOT NULL DEFAULT 0 CHECK (row_count >= 0),
  truncated BOOLEAN NOT NULL DEFAULT FALSE,
  expires_at TIMESTAMPTZ NOT NULL,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

ALTER TABLE runs ADD CONSTRAINT fk_runs_result FOREIGN KEY (result_id) REFERENCES results(id) ON UPDATE RESTRICT ON DELETE SET NULL;
ALTER TABLE query_executions ADD CONSTRAINT fk_query_executions_result FOREIGN KEY (result_id) REFERENCES results(id) ON UPDATE RESTRICT ON DELETE SET NULL;

CREATE TABLE user_memories (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  user_id UUID NOT NULL REFERENCES demo_users(id) ON UPDATE RESTRICT ON DELETE RESTRICT,
  key VARCHAR(128) NOT NULL,
  value_safe JSONB NOT NULL,
  expires_at TIMESTAMPTZ,
  version INTEGER NOT NULL DEFAULT 1 CHECK (version > 0),
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  UNIQUE (user_id, key)
);
COMMENT ON TABLE user_memories IS 'Sở thích của người dùng; không lưu PII hoặc kết quả truy vấn.';

CREATE TABLE audit_events (
  id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  actor_id UUID REFERENCES demo_users(id) ON UPDATE RESTRICT ON DELETE RESTRICT,
  run_id UUID REFERENCES runs(id) ON UPDATE RESTRICT ON DELETE RESTRICT,
  action VARCHAR(128) NOT NULL,
  target_ref TEXT,
  payload_safe JSONB NOT NULL DEFAULT '{}'::jsonb,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE idempotency_records (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  actor_id UUID NOT NULL REFERENCES demo_users(id) ON UPDATE RESTRICT ON DELETE RESTRICT,
  route VARCHAR(255) NOT NULL,
  key VARCHAR(255) NOT NULL,
  payload_hash CHAR(64) NOT NULL,
  response_ref JSONB,
  expires_at TIMESTAMPTZ NOT NULL,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  UNIQUE (actor_id, route, key)
);

CREATE INDEX ix_sessions_user_updated ON sessions(user_id, updated_at DESC);
CREATE INDEX ix_messages_session_created ON messages(session_id, created_at);
CREATE INDEX ix_messages_run_id ON messages(run_id);
CREATE INDEX ix_runs_session_created ON runs(session_id, created_at DESC);
CREATE INDEX ix_runs_requested_by ON runs(requested_by);
CREATE INDEX ix_runs_status ON runs(status);
CREATE UNIQUE INDEX uq_runs_one_active_per_session ON runs(session_id)
  WHERE status IN ('queued','running','waiting_approval','waiting_input');
CREATE INDEX ix_run_jobs_claim ON run_jobs(state, available_at);
CREATE INDEX ix_run_jobs_lease_until ON run_jobs(lease_until) WHERE state = 'claimed';
CREATE INDEX ix_run_events_created ON run_events(run_id, created_at);
CREATE INDEX ix_approvals_status_created ON approvals(status, created_at);
CREATE INDEX ix_approvals_requested_by ON approvals(requested_by);
CREATE INDEX ix_query_executions_run_created ON query_executions(run_id, created_at);
CREATE INDEX ix_results_owner_expiry ON results(owner_id, expires_at);
CREATE INDEX ix_user_memories_expiry ON user_memories(expires_at);
CREATE INDEX ix_audit_events_run_created ON audit_events(run_id, created_at);
CREATE INDEX ix_idempotency_expiry ON idempotency_records(expires_at);

COMMIT;
