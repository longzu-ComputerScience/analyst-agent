-- Only the selected query can inherit the approval, and only during its execution.
BEGIN;
CREATE OR REPLACE VIEW public.mcp_active_approvals AS
SELECT a.run_id, chosen.sql_hash, a.requested_by, a.status,
       a.versions->'principal' AS principal, a.versions->>'policy' AS policy_version
FROM public.approvals a
JOIN public.runs r ON r.id = a.run_id AND r.requested_by = a.requested_by
JOIN public.query_executions original ON original.run_id = r.id AND original.id::text = a.query_ref
                                    AND original.sql_hash = a.sql_hash
JOIN public.query_executions chosen ON chosen.run_id = r.id AND chosen.id::text =
    CASE a.status WHEN 'approved' THEN a.query_ref
                  WHEN 'alternative' THEN original.explain_summary->>'selected_query_ref' END
WHERE r.status = 'running' AND r.cancel_requested_at IS NULL AND chosen.status = 'running'
  AND a.decided_by IS NOT NULL AND a.decided_at IS NOT NULL;
GRANT SELECT ON public.mcp_active_approvals TO mcp_app_access;
REVOKE SELECT (run_id, sql_hash, status, decided_at, requested_by) ON public.approvals FROM mcp_app_access;
COMMIT;
