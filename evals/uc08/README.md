# UC-08 evaluation

This suite separates **security correctness** (deny/mask/row policy) from **Execution Accuracy (EX)**. It uses SQL candidate fixtures, not an LLM or a pre-existing BI-agent product.

| Mode | Command | What it proves |
| --- | --- | --- |
| Offline | `python -m evals.uc08.runner --mode offline` | Validator and authorization decisions on 24 cases; EX is null |
| PostgreSQL | `python -m evals.uc08.runner --mode postgres --snapshot SNAPSHOT_NAME` | Runs permitted queries against a real read-only business database, checks results against trusted non-PII SQL; evaluates masking |
| System limits | Add `--use-system-cost-limits` | Uses the real UC-07 cost gate to reveal approval waits; no auto-approval |

The evaluation imports `eval_cost_settings` from UC-01 and copies the Settings object. It changes only UC-07 cost/scan thresholds in the local eval process (to 1e18); RBAC, validator, read-only, statement timeout, cartesian rejection, PII scanner and result row caps stay on.

24 cases: 14 forbidden operations, 8 permitted non-PII aggregates, 2 explicitly scoped masked HR contacts. The suite expects 0 unauthorized output leaks and EX >= 80% when **all** eight permitted cases have real DB verification. Offline metrics are never labeled EX. `_local/artifacts/uc08/` contains redacted structured reports.

**Limitations:** Actual production DB or disposable PostgreSQL connection and snapshot ID are required for EX. The suite does not prove that a generative LLM will always choose the correct SQL; use the existing UC-01/06 A/B evaluation separately to measure model-level behavior and false refusals.
