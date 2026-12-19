# UC-08 — Access Policy & PII (Phase 3)

## Mục tiêu
Enforce row/column permissions and redact permitted contact fields at SQL AST / execution boundaries. The Analyst, Reviewer, UC-07 approval/resume and UC-09 MCP all use the existing ValidateSQLTool; a prompt or human approval never upgrades a role.

## Chính sách hiện hành
- `policies/rbac.yaml` is authoritative. Default deny for direct customer contact information and employee compensation outside explicit HR grants.
- `regional_manager`: code rewrites each physical table in SQL (including CTE/UNION subqueries) with authenticated region predicates; explicit cross-region requests fail closed.
- `marketing_analyst`: aggregates without direct PII are allowed; predicates and indirect aggregates referencing contact fields/salary are denied.
- `hr_staff`: salary requires `hr:compensation:read`; employee contacts require **both** `hr:read` and `hr:contact:read` plus per-field mask grants. The policy enables phone/email masking only for these explicitly granted employee fields. Customer contact masking has **no production grant**.
- Contact masking is produced by trusted sqlglot AST templates: phone `090****567`, email `l***@example.com`. Only direct SELECT projections are allowed; no DISTINCT/GROUP/ORDER/WHERE/aggregate for masked fields.
- `scan_output` blocks raw emails/phones; `safe_trace` has a strict metadata allowlist. PostgreSQL read-only credentials, query row cap and UC-07 gates remain active.

## Integration
1. `TextToSQLModel.generate_sql` includes `skills/pii-safe-query/SKILL.md` as a generation hint.
2. `ValidateSQLTool.run` enforces policy in Python, without needing an LLM to comply; it issues a signed `ValidatedQuery` for the rewritten SQL.
3. Backend worker, Reviewer regeneration, approval resume and MCP `QueryTools` reuse the same validator. The executor accepts a validated query, checks cost/authorization and scans output again.
4. Policy scopes come from authenticated principals; MCP scopes are an additional tool-call gate, not a column grant.

## Verification
- Unit/security: `python -m pytest db-tools/tests/test_uc08_policy.py db-tools/tests/test_uc08_mcp_integration.py -q`.
- Offline benchmark (SQL policy only; no PostgreSQL/LLM): `python -m evals.uc08.runner --mode offline`.
- Read-only PostgreSQL execution and role-scoped EX (requires configured business DB): `python -m evals.uc08.runner --mode postgres --snapshot <verified-snapshot-id>`.
- Test UC-07's real production limits: add `--use-system-cost-limits`. By default, only the **evaluation's copy** of Settings gets high UC-07 cost/scan limits from `evals.uc01.runner.eval_cost_settings`; application settings are unchanged.
- Reports: `_local/artifacts/uc08/` (ignored). No raw row values, PII, connection details or gold are saved in output.

## Acceptance and limitations
- Target: 0 unauthorized data releases; valid-role EX >=80% on a genuine fixed dataset; permission_denied distinct from no_data; >=6 security cases; trace/skill integration.
- Offline pass rate means only deterministic policy-case checks passed. It is **not** EX and does not prove a running DB, LLM safety or approval/MCP E2E.
- In PostgreSQL mode, the baseline is intentionally **trusted, non-PII aggregate SQL** within the same read-only DB snapshot. Actual EX needs real data and 100% of allowed cases executed; an approval wait does not count as a model SQL error.
- Cross-use-case regression: model composition, UC-01 SQL, UC-06 Reviewer, UC-07 approval, UC-09 MCP. Full PostgreSQL E2E needs the ephemeral test cluster; never run destructive tests on production.
- Any failure of schema availability or DB connectivity is reported as a failure, not silently scored as success.
