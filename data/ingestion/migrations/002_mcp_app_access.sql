-- UC-09 app-side access for the db-tools MCP server.
-- Run with app_migrator against an existing analytics_app database, after the
-- mcp_app_access login role and its password are provisioned:
--
--   psql -U app_migrator -d analytics_app -f 002_mcp_app_access.sql
--
-- Fresh databases get the same grants from docker/postgres/init/01-init.sql.
-- Least privilege: column-level SELECT on demo_users for principal lookup and
-- column-level INSERT on audit_events. No access to sessions, messages, results,
-- runs, idempotency_records or demo_user_credentials.
BEGIN;

GRANT USAGE ON SCHEMA public TO mcp_app_access;

GRANT SELECT (id, role, scopes, region_scope, enabled) ON demo_users TO mcp_app_access;

GRANT INSERT (actor_id, action, target_ref, payload_safe) ON audit_events TO mcp_app_access;

REVOKE CREATE ON SCHEMA public FROM mcp_app_access;

COMMIT;
