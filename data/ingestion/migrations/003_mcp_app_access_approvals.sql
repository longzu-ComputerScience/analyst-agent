-- UC-09 needs to read approvals so an MCP call can honour a human decision made
-- in the agent process. CostAuthorization is signed with a per-process key and
-- cannot be verified across processes; the approvals row is the durable record.
--
-- Read-only and column-scoped: the server needs to know whether a run has an
-- approved decision for a given sql hash, and nothing else.
--
--   psql -U app_migrator -d analytics_app -f 003_mcp_app_access_approvals.sql
BEGIN;

GRANT SELECT (run_id, sql_hash, status, decided_at, requested_by) ON approvals TO mcp_app_access;

COMMIT;
