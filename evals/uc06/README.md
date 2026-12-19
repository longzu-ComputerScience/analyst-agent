# UC-06 Reviewer Evaluation

## SQL classification

20 curated cases: 10 incorrect SQL, 10 correct SQL. Cases use synthetic numeric previews; these are **NOT actual database execution accuracy or live-model scores**.

- Offline rule-only diagnostic: python -m evals.uc06.runner --mode offline
- Live Reviewer: python -m evals.uc06.runner --mode live

Output reports under _local/artifacts/uc06 have TP/FN/FP/TN, error recall, false-positive rate, precision, latency, and tokens when model calls succeed.

## Paired UC-01 EX evaluation

Requires configured AGENT_API_KEY, AGENT_ENDPOINT, AGENT_MODEL, MCP_READER_PASSWORD and read-only PostgreSQL containing a real, fixed dataset snapshot.

1. python -m evals.uc01.runner --suite smoke --snapshot SNAP --materialize
2. python -m evals.uc06.compare --suite smoke --snapshot SNAP
3. Repeat after tuning to make a regression report; --suite full uses larger benchmark.

Both variants use the UC-01 eval-only cost settings by default. Pass `--use-system-cost-limits` to run with the configured UC-07 thresholds. The application configuration is unaffected. Paired EX uses only cases with both sides measurable. An approval wait, database connection failure or unavailable Reviewer leaves the pair incomplete and the runner exits with code 2 after saving the report. Each run records safe failure codes and stages for diagnosis.

Both variants run on identical SQL questions and ground-truth results. Gold never enters Reviewer prompt. Invalid/missing snapshot is rejected. Record model identity, schema version, dataset snapshot, timing and token overhead. Cost in USD requires actual price per token, never invent it.

Target: Reviewer detects at least 70% known errors and falsely flags at most 20% of correct queries; with-review EX must not drop relative to UC-01 baseline. Offline structural rules are only one layer of the Reviewer harness.
