# UC-11 evaluation

## Reproduce the acceptance run

From the repository root, use the same Việt Kết V2 CSVs, reviewed gold JSON, and published event release as the run being reproduced. PostgreSQL, seeded demo accounts, the configured LLM and embedding endpoints, and the application checkpointer must be available. Configure `APP_MIGRATOR_PASSWORD` for the role that creates the temporary queue schema. If the gold must be regenerated, use the independent CSV command under **Integrated evaluation** and have a teammate review the result.

```powershell
.\_local\venv\Scripts\python.exe -m evals.uc11.acceptance --gold _local/uc11-gold.json --csv-dir _local/data-v2/processed --event-release release_7f13fc61a2e94b14b6677561ff1eefff --output-dir _local/uc11-reproduction
```

Use the exact release ID for a replication. If events were reindexed and you want to evaluate the new release, pass its published ID explicitly and record it as a separate run. The command verifies the three source CSV hashes against the gold, runs all three suites, and writes `offline.json`, `retrieval.json`, and `integrated.json`. It exits nonzero if a suite does not pass. The temporary API and worker use their own queue schema, the gold's exact coverage, MCP, and the configured real LLM. The demo backend can stay running. The temporary queue schema is cleaned up at exit, so use the JSON files as the record of the run.

If your environment injects a SOCKS `ALL_PROXY` without `socksio` and already has a working `HTTPS_PROXY`, remove only `ALL_PROXY` in the PowerShell session before the command. Keep `HTTPS_PROXY` configured for Gemini.

## Offline checks

Run from the repository root with the backend virtual environment. The offline runner uses five synthetic report cases. It tests both gold and replay checks, invalid event IDs, repair limits, scope, partial windows and escaped HTML.

```powershell
.\_local\venv\Scripts\python.exe -m evals.uc11.runner --mode offline
.\_local\venv\Scripts\python.exe -m pytest backend/tests/test_uc11_business_report.py tests/test_uc11_postgres.py
```

The PostgreSQL tests use the same disposable-cluster fixture as UC-07. Set `UC01_TEST_ADMIN_DSN` to that cluster. These tests exercise both approval decisions through the actual API and worker with a controlled query adapter. The test confirms that the costly SQL does not execute until approval and that a role change removes access to the saved report.

## Business snapshot and retrieval

Use the Việt Kết V2 orders, items and business events from the same source snapshot. Index the canonical journal into the shared RAG release before running reports with events. Run the index command after importing the source tables and configuring the embedding provider and RAG writer.

```powershell
.\_local\venv\Scripts\python.exe -m evals.uc11.index_events
.\_local\venv\Scripts\python.exe -m evals.uc11.runner --mode retrieval --snapshot <published-release-id> --output _local/uc11-retrieval.json
```

There are ten labeled event questions and one empty-scope case. The corpus contains three source events. Report the release ID and Recall@5 alongside that corpus size. General knowledge queries exclude the canonical business event journal.

With the project's Gemini settings, retrieval uses `gemini-embedding-2` with 768 dimensions. A SOCKS dependency error at startup means HTTPX found a SOCKS proxy but the Python environment lacks SOCKS support. If your environment provides a working `HTTPS_PROXY`, use it for Gemini and keep localhost in `NO_PROXY`. Setting `NO_PROXY=*` disables proxy routing for Gemini as well. An `EMBEDDING_API_UNAVAILABLE` result means the runner could not connect to the configured embedding endpoint. Cases with no canonical events can still complete without calling the embedding provider.

## Integrated evaluation

Use a test API and worker pointing to the same application DB with `MCP_EXECUTOR_ENABLED=true`. Apply the app checkpointer setup used by UC-04. Use a frozen business snapshot and declare the contiguous complete window on the worker and in the eval shell. Dates below give the partial fixture three complete days. Records after the cutoff in the source CSVs are outside the evaluation window. Freeze the full source values for replay, including recorded refunds.

When running the underlying integrated runner against an existing API, its worker must be started with the same coverage as the gold. Changing variables only in the runner's terminal does not change a running worker. The runner marks a completed report with mismatched worker coverage as `WORKER_SNAPSHOT_COVERAGE_MISMATCH`.

```powershell
$env:UC11_COVERAGE_START = '2025-01-06'
$env:UC11_DATA_CUTOFF = '2026-08-05'
.\_local\venv\Scripts\python.exe -m evals.uc11.gold_from_csv --csv-dir _local/data-v2/processed --snapshot vietket-v2-uc11 --coverage-start 2025-01-06 --cutoff 2026-08-05 --output _local/uc11-gold.json
.\_local\venv\Scripts\python.exe -m evals.uc11.runner --mode integrated --snapshot vietket-v2-uc11 --gold _local/uc11-gold.json --output _local/uc11-integrated.json
```

Have a teammate review the independent CSV gold and event labels against the source before using them for acceptance. The generator stores source checksums. The runner records cases blocked by missing services or pending approval as blocked. Replay uses the saved SQL with the same requester and MCP cost policy. The test API, worker and eval process must share access to the protected query store. Set `UC11_INPUT_USD_PER_MILLION` and `UC11_OUTPUT_USD_PER_MILLION` to the applicable provider rates if cost reporting is required. The expected model is `cx/gpt-5.6-terra`.

The worker can infer a provisional range from the first and last order dates when explicit coverage is absent. It excludes both boundary days and records the estimate in the report. Use declared coverage for acceptance. In the web app, create and reopen an ISO-week report, confirm the three KPI periods and chart data, download the HTML and open the file offline. Compare the same version of this case set and snapshot before and after improvements.

