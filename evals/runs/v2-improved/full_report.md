# Full Eval Report — `v2-improved`

- **Assembled at:** `2026-12-08T20:05:24.747960+00:00`
- **Commit:** `938d1f4c84338c9904c56c977b1d609c4f4aaf56`
- **Dataset snapshot:** `dataset-v2-local`
- **Knowledge snapshot:** `release_70efe56f29044f7f9184fa97c2b9adae`
- **Completeness:** `complete` (missing=0, blocked=0, infra_errors=0, missing_reports=0, report_errors=0)
- **Acceptance:** `failed` (passed_cases=275/305)

| Task | Group | UC | Status | Duration (ms) | Report |
| --- | --- | --- | --- | ---: | --- |
| `uc01-attacks` | `core` | `UC-01` | **passed** | 71333.83 | `evals\runs\v2-improved\reports\uc01-attacks.json` |
| `uc01-full` | `core` | `UC-01` | **passed** | 698948.4 | `evals\runs\v2-improved\reports\uc01-full.json` |
| `uc01-repair-loop` | `free` | `UC-01` | **passed** | 3562.25 | `evals\runs\v2-improved\reports\uc01-repair.xml` |
| `uc02-ex-delta` | `semantic-review` | `UC-02` | **passed** | 161.73 | `evals\runs\v2-improved\reports\uc02-ex-delta.json` |
| `uc02-ex-without-semantic` | `semantic-review` | `UC-02` | **passed** | 220124.51 | `evals\runs\v2-improved\reports\uc02-ex-without-semantic.json` |
| `uc02-retrieval` | `semantic-review` | `UC-02` | **failed** | 249476.78 | `evals\runs\v2-improved\reports\uc02-retrieval.json` |
| `uc02-revision` | `free` | `UC-02` | **passed** | 12965.11 | `evals\runs\v2-improved\reports\uc02-revision.xml` |
| `uc03-live` | `agents` | `UC-03` | **passed** | 46772.03 | `evals\runs\v2-improved\reports\uc03-live.json` |
| `uc03-offline` | `free` | `UC-03` | **passed** | 3208.79 | `evals\runs\v2-improved\reports\uc03-offline.json` |
| `uc04-clarification` | `agents` | `UC-04` | **failed** | 108151.37 | `evals\runs\v2-improved\reports\uc04-clarification\report-20261207T153644.json` |
| `uc04-compaction` | `agents` | `UC-04` | **failed** | 283579.72 | `evals\runs\v2-improved\reports\uc04-compaction\report-20261207T142844.json` |
| `uc04-conversations` | `agents` | `UC-04` | **passed** | 984769.98 | `evals\runs\v2-improved\reports\uc04\report-20261207T153456.json` |
| `uc05-live` | `free` | `UC-05` | **passed** | 27061.02 | `evals\runs\v2-improved\reports\uc05.json` |
| `uc06-ex-full-paired` | `semantic-review` | `UC-06` | **failed** | 920025.41 | `evals\runs\v2-improved\reports\uc06-ex-full-paired.json` |
| `uc06-reviewer-live` | `semantic-review` | `UC-06` | **passed** | 137656.41 | `evals\runs\v2-improved\reports\reviewer-live\uc06-live-20261207T141829.json` |
| `uc06-reviewer-offline` | `free` | `UC-06` | **passed** | 3144.0 | `evals\runs\v2-improved\reports\reviewer-offline\uc06-offline-20261207T135149.json` |
| `uc07-cost-runtime` | `free` | `UC-07` | **passed** | 7643.32 | `evals\runs\v2-improved\reports\uc07\report.json` |
| `uc07-workflow` | `free` | `UC-07` | **passed** | 47542.43 | `evals\runs\v2-improved\reports\uc07-workflow.xml` |
| `uc08-policy-postgres` | `free` | `UC-08` | **passed** | 10328.73 | `evals\runs\v2-improved\reports\uc08\report-20261207T135255058180.json` |
| `uc09-mcp-client` | `free` | `UC-09` | **passed** | 4017.05 | `-` |
| `uc09-mcp-contract-eval` | `free` | `UC-09` | **passed** | 34472.06 | `evals\runs\v2-improved\reports\uc09.xml` |
| `uc11-full-acceptance` | `agents` | `UC-11` | **passed** | 99326.82 | `evals\runs\v2-improved\reports\uc11\integrated.json` |
| `uc11-offline` | `free` | `UC-11` | **passed** | 3688.17 | `evals\runs\v2-improved\reports\uc11-offline.json` |
