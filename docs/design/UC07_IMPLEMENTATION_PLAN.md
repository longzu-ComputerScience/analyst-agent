# UC-07 implementation plan

**Goal:** EXPLAIN every query, pause costly SQL for an authorized administrator, resume the saved SQL without regenerating it.
**Spec:** UC-07 in `Nhom24_de_tai_09_analytics_agent.md`; the external working document is `../../../ĐẶC TẢ UC/UC07_Dac_ta_Thiet_ke_Cai_dat.md`.
**Architecture:** Keep the existing application schema. Approval rules live in `approvals/cost.py`, decisions in `decisions.py`, audit in `audit.py`. Use a small LangGraph approval subgraph containing only references, with checkpoints/writes stored in internal `run_events`; the UC1 graph remains the analysis orchestrator.
**Tech stack:** Existing Python/FastAPI/LangGraph/psycopg/SQLGlot and React client.

## Constraints

- Work on the existing clean `feat/uc07-query-approval` branch.
- No migrations, DDL, permission expansion, automatic commits or pushes.
- Approval cannot override SQL validation, data permissions, timeout or result limits.
- Keep sensitive SQL out of public events/checkpoints; protected query files hold exact SQL.

## Tasks and verification

- [x] 1. Tests first: plan estimates, Cartesian joins hidden by LIMIT, fail-closed EXPLAIN, executor bypass. Implement EXPLAIN and execution authorization.
- [x] 2. Tests first: actual LangGraph interrupt/resume with event checkpoint saver, approvals permission/idempotency/concurrent decisions/cancel/restart. Implement snapshots, audit, API, worker wiring and UC1 gate.
- [x] 3. Reuse existing approval UI/API; verify chat waits and cannot self-approve. Add 10-query cost/runtime eval runner and operation guide.
- [x] 4. Run Python and frontend suites, integration tests on disposable PostgreSQL if available; review the full change and fix security/correctness findings.

## Review focus

- Repeated execution after lease loss: reject an execution already marked running.
- Policy/scope changes after approval: revalidate exact SQL and principal snapshot.
- Rejected queries: end the branch; never regenerate or retry rejected SQL.
- Internal checkpoint events: never expose via SSE.
- Missing protected SQL/checkpoint: fail closed, never regenerate SQL.

## Execution record

Implementation authorized by user after review of the UC-07 design and schema constraint. Execute inline; no additional approval round for routine implementation.

- Final Python suite: 137 passed, including disposable native PostgreSQL 18 integration tests.
- Frontend: 160 tests passed; production build passed. Compose config validated; Docker daemon unavailable, so no container runtime verification.
- Independent review identified five issues; all reproduced with failing regression tests and fixed: tautological joins, selected SQL hash binding, preview completeness, executor thresholds, atomic query-file publication.
- Additional checks cover pending recovery, cancellation audit, unchanged schema, parallel scans and SQL display privacy.
- The 12-query eval runner completed on the small fixture. Expanded Việt Kết dataset calibration and Spearman acceptance remain unmeasured.
- Kept changes uncommitted on the user's existing feature branch; no push or merge.
