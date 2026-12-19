# Observability and evaluation dashboard

Admin-only pages: `/observability` and `/evaluations`. Uses the existing demo
identity boundary (not production authentication). No telemetry is sent to
third parties. No SQL, prompts, output rows, credentials, messages, gold, or
raw provider responses are exposed by these endpoints.

## Runtime
- `GET /api/v1/observability/overview?hours=24` (1..168): exact run counts by
  creation time; success = succeeded / terminal (succeeded, failed, cancelled);
  P95 = PostgreSQL percentile_cont over start-to-finish wall time of completed
  runs, including human waiting. Recent run table is capped at 100.
- Query and MCP errors: count audited MCP tool failures and logical query
  failures separately (the latter can include MCP); never sum the two.
  Blocked decisions count persisted policy deny spans and query.blocked audits.
  Pending approvals count pending records created in the selected time window.
- `GET /api/v1/observability/runs/{uuid}`: bounded chronological safe events and
  audit spans. Known static stages, tool names, error categories and numeric
  metadata only. Unknown strings are replaced or discarded.
- Worker captures safe_trace metadata per claimed job, capped at 512 spans,
  persisted in existing audit_events when the job ends (including pause/error).
  Existing historical runs may only have public events and audit actions.
  No new database schema or external telemetry infrastructure is required.
- Token totals are observed structured LLM calls only (including retries and
  reviewer). Raw model calls outside StructuredModelClient, embeddings, provider
  internal usage and missing metadata are not measured. Unknown is null, not zero.
  Optional estimates use `OBS_INPUT_VND_PER_MILLION` and
  `OBS_OUTPUT_VND_PER_MILLION` for the configured model tariff, only if every
  captured call reports usage. Estimates are not bills or total workflow cost.
  Leave rates unset unless verified for the actual provider/model. Do not
  combine different model tariffs. Truncated capture disables the estimate.
- Telemetry writes fail open with a generic warning; a worker crash before flush
  may lose buffered spans, not business data. Public event history survives.

## Evaluation snapshot contract
The UC01, UC04, UC06 and UC08 runners publish a validated **metadata-only** JSON
file atomically after writing the source report. API list and detail routes use
the shared `_local/artifacts/dashboard/<UUID>.json` directory. Set
`EVAL_DASHBOARD_DIR` to override it. Relative paths are resolved from the project
root. Docker Compose mounts the shared host directory read-only in the API
container. Each snapshot contains case IDs, outcomes, available measurements and
up to 24 sanitized trace steps per case. UC04 exports worker audit spans for the
current turn before the evaluation database is removed. UC06 reports can also
carry the saved expected and actual verdicts, Reviewer source and finding categories.
Existing snapshots without recorded steps still load and show the available
case results. The API exposes steps from the snapshot's detail endpoint.
The schema is `analytics_backend.evaluation_dashboard.Snapshot`; JSON Schema
can be obtained with `Snapshot.model_json_schema()`. Max 100 snapshots and 1000
cases per snapshot, max 2 MB per file. Version is actual commit SHA or unknown;
mode offline/live/postgres; suite UC01..UC09/UC11/FULL optionally with
-smoke/-full/-offline/-live/-postgres suffix. dataset_snapshot is a SHA-256
identifier of the fixed dataset. EX is derived only from measured ex_passed
values and requires a dataset snapshot. Pass rate covers all cases; EX
denominator covers verified cases. A missing measurement is null. P95 uses
nearest rank. Cost VND only if actually measured/estimated by the runner;
do not fabricate. Compare only same mode, suite, snapshot and case IDs.

To publish a previously saved report, supply the report path and its use case.
```powershell
python -m scripts.publish_eval_snapshot $reportPath --uc UC-01
```
UC01 records EX for gold-scored cases and excludes skipped cases. UC04 records EX
for follow-up SQL turns, matching the UC04 report. UC06 uses predicted versus
expected verdict and treats unavailable reviews as failures. UC08 carries the
runner's measured EX in PostgreSQL mode. Each publication gets a new UUID and
uses the report's original timestamp and commit, with `unknown` for missing SHAs.

## Verification
```powershell
python -m pytest backend/tests/test_observability.py db-tools/tests/test_output_safety.py
cd frontend
npm run typecheck
npm test
npm run build
```
Live demo: start postgres, seed app users and load dataset per README; run
`python -m analytics_backend.dev` and `npm run dev`. Sign in as data_admin.
Run a real chat, visit Giám sát Agent, inspect its trace, then Đánh giá.
Do not use frontend mock mode as evidence of real telemetry.
