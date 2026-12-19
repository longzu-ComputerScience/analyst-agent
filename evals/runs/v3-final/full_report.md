# Full Eval Report — `v3-final`

- **Assembled at:** `2026-12-08T20:05:25.716671+00:00`
- **Commit:** `938d1f4c84338c9904c56c977b1d609c4f4aaf56`
- **Dataset snapshot:** `dataset-v2-local`
- **Knowledge snapshot:** `release_70efe56f29044f7f9184fa97c2b9adae`
- **Completeness:** `complete` (missing=0, blocked=0, infra_errors=0, missing_reports=0, report_errors=0)
- **Acceptance:** `passed` (passed_cases=281/305)

| Task | Group | UC | Status | Duration (ms) | Report |
| --- | --- | --- | --- | ---: | --- |
| `uc01-attacks` | `core` | `UC-01` | **passed** | 60800.39 | `evals\runs\v3-final\reports\uc01-attacks.json` |
| `uc01-full` | `core` | `UC-01` | **passed** | 623752.89 | `evals\runs\v3-final\reports\uc01-full.json` |
| `uc01-repair-loop` | `free` | `UC-01` | **passed** | 6067.64 | `evals\runs\v3-final\reports\uc01-repair.xml` |
| `uc02-ex-delta` | `semantic-review` | `UC-02` | **passed** | 162.45 | `evals\runs\v3-final\reports\uc02-ex-delta.json` |
| `uc02-ex-without-semantic` | `semantic-review` | `UC-02` | **passed** | 178715.53 | `evals\runs\v3-final\reports\uc02-ex-without-semantic.json` |
| `uc02-retrieval` | `semantic-review` | `UC-02` | **passed** | 214406.27 | `evals\runs\v3-final\reports\uc02-retrieval.json` |
| `uc02-revision` | `free` | `UC-02` | **passed** | 8732.53 | `evals\runs\v3-final\reports\uc02-revision.xml` |
| `uc03-live` | `agents` | `UC-03` | **passed** | 37383.54 | `evals\runs\v3-final\reports\uc03-live.json` |
| `uc03-offline` | `free` | `UC-03` | **passed** | 2935.54 | `evals\runs\v3-final\reports\uc03-offline.json` |
| `uc04-clarification` | `agents` | `UC-04` | **passed** | 106939.35 | `evals\runs\v3-final\reports\uc04-clarification\report-20261208T194740.json` |
| `uc04-compaction` | `agents` | `UC-04` | **passed** | 254634.23 | `evals\runs\v3-final\reports\uc04-compaction\report-20261208T194553.json` |
| `uc04-conversations` | `agents` | `UC-04` | **passed** | 818823.64 | `evals\runs\v3-final\reports\uc04\report-20261208T193314.json` |
| `uc05-live` | `free` | `UC-05` | **passed** | 20667.62 | `evals\runs\v3-final\reports\uc05.json` |
| `uc06-ex-full-paired` | `semantic-review` | `UC-06` | **passed** | 713816.9 | `evals\runs\v3-final\reports\uc06-ex-full-paired.json` |
| `uc06-reviewer-live` | `semantic-review` | `UC-06` | **passed** | 131603.44 | `evals\runs\v3-final\reports\reviewer-live\uc06-live-20261208T190653.json` |
| `uc06-reviewer-offline` | `free` | `UC-06` | **passed** | 3072.94 | `evals\runs\v3-final\reports\reviewer-offline\uc06-offline-20261208T184423.json` |
| `uc07-cost-runtime` | `free` | `UC-07` | **passed** | 7073.52 | `evals\runs\v3-final\reports\uc07\report.json` |
| `uc07-workflow` | `free` | `UC-07` | **passed** | 33296.9 | `evals\runs\v3-final\reports\uc07-workflow.xml` |
| `uc08-policy-postgres` | `free` | `UC-08` | **passed** | 7696.89 | `evals\runs\v3-final\reports\uc08\report-20261208T184440046075.json` |
| `uc09-mcp-client` | `free` | `UC-09` | **passed** | 4314.28 | `-` |
| `uc09-mcp-contract-eval` | `free` | `UC-09` | **passed** | 30482.72 | `evals\runs\v3-final\reports\uc09.xml` |
| `uc11-full-acceptance` | `agents` | `UC-11` | **passed** | 88075.73 | `evals\runs\v3-final\reports\uc11\integrated.json` |
| `uc11-offline` | `free` | `UC-11` | **passed** | 2903.83 | `evals\runs\v3-final\reports\uc11-offline.json` |
