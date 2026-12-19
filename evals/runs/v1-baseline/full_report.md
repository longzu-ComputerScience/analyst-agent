# Full Eval Report — `v1-baseline`

- **Assembled at:** `2026-12-08T20:05:23.910083+00:00`
- **Commit:** `938d1f4c84338c9904c56c977b1d609c4f4aaf56`
- **Dataset snapshot:** `dataset-v2-local`
- **Knowledge snapshot:** `release_70efe56f29044f7f9184fa97c2b9adae`
- **Completeness:** `incomplete` (missing=0, blocked=1, infra_errors=1, missing_reports=0, report_errors=0)
- **Acceptance:** `failed` (passed_cases=250/305)

| Task | Group | UC | Status | Duration (ms) | Report |
| --- | --- | --- | --- | ---: | --- |
| `uc01-attacks` | `core` | `UC-01` | **failed** | 77912.34 | `evals\runs\v1-baseline\reports\uc01-attacks.json` |
| `uc01-full` | `core` | `UC-01` | **passed** | 675004.07 | `evals\runs\v1-baseline\reports\uc01-full.json` |
| `uc01-repair-loop` | `free` | `UC-01` | **passed** | 3255.94 | `evals\runs\v1-baseline\reports\uc01-repair.xml` |
| `uc02-ex-delta` | `semantic-review` | `UC-02` | **passed** | 176.62 | `evals\runs\v1-baseline\reports\uc02-ex-delta.json` |
| `uc02-ex-without-semantic` | `semantic-review` | `UC-02` | **passed** | 182471.55 | `evals\runs\v1-baseline\reports\uc02-ex-without-semantic.json` |
| `uc02-retrieval` | `semantic-review` | `UC-02` | **failed** | 147933.21 | `evals\runs\v1-baseline\reports\uc02-retrieval.json` |
| `uc02-revision` | `free` | `UC-02` | **passed** | 9414.58 | `evals\runs\v1-baseline\reports\uc02-revision.xml` |
| `uc03-live` | `agents` | `UC-03` | **passed** | 50861.03 | `evals\runs\v1-baseline\reports\uc03-live.json` |
| `uc03-offline` | `free` | `UC-03` | **passed** | 3236.85 | `evals\runs\v1-baseline\reports\uc03-offline.json` |
| `uc04-clarification` | `agents` | `UC-04` | **failed** | 122143.65 | `evals\runs\v1-baseline\reports\uc04-clarification\report-20261207T131505.json` |
| `uc04-compaction` | `agents` | `UC-04` | **failed** | 308451.57 | `evals\runs\v1-baseline\reports\uc04-compaction\report-20261207T131303.json` |
| `uc04-conversations` | `agents` | `UC-04` | **passed** | 1066594.27 | `evals\runs\v1-baseline\reports\uc04\report-20261207T130754.json` |
| `uc05-live` | `free` | `UC-05` | **passed** | 20168.83 | `evals\runs\v1-baseline\reports\uc05.json` |
| `uc06-ex-full-paired` | `semantic-review` | `UC-06` | **blocked** | 1083487.94 | `evals\runs\v1-baseline\reports\uc06-ex-full-paired.json` |
| `uc06-reviewer-live` | `semantic-review` | `UC-06` | **failed** | 183582.82 | `evals\runs\v1-baseline\reports\reviewer-live\uc06-live-20261207T120212.json` |
| `uc06-reviewer-offline` | `free` | `UC-06` | **passed** | 3089.39 | `evals\runs\v1-baseline\reports\reviewer-offline\uc06-offline-20261207T114750.json` |
| `uc07-cost-runtime` | `free` | `UC-07` | **passed** | 7708.07 | `evals\runs\v1-baseline\reports\uc07\report.json` |
| `uc07-workflow` | `free` | `UC-07` | **passed** | 32410.31 | `evals\runs\v1-baseline\reports\uc07-workflow.xml` |
| `uc08-policy-postgres` | `free` | `UC-08` | **passed** | 8107.02 | `evals\runs\v1-baseline\reports\uc08\report-20261207T114808525468.json` |
| `uc09-mcp-client` | `free` | `UC-09` | **passed** | 3538.27 | `-` |
| `uc09-mcp-contract-eval` | `free` | `UC-09` | **passed** | 36715.29 | `evals\runs\v1-baseline\reports\uc09.xml` |
| `uc11-full-acceptance` | `agents` | `UC-11` | **failed** | 103895.7 | `evals\runs\v1-baseline\reports\uc11\integrated.json` |
| `uc11-offline` | `free` | `UC-11` | **passed** | 3656.02 | `evals\runs\v1-baseline\reports\uc11-offline.json` |
