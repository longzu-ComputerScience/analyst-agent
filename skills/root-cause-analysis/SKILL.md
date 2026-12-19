---
name: root-cause-analysis
description: Explain why a business metric changed between two periods with a reviewable, checkpointed multi-step plan of scoped template queries, contribution branching and an automatic reconciliation check.
---

# UC-05 — Root Cause Analysis Skill

**Owner:** Hân · **Trigger:** A run with `mode=root_cause`, i.e. a “vì sao …” question about a change between two periods.

## Input and output contract
Input:
- The user's question (untrusted text).
- The authenticated principal: role and assigned region.
- The schema with value catalogs.
- Optional run options, whitelisted by the API: `{auto_approve_plan: bool, max_depth: 1–4, max_queries: 2–20}`.

Output:
- `analysis_plan.json`: the task state, checkpointed in namespace `uc05.plan` after every step. Each step is `todo/doing/done/skipped/failed` and keeps its SQL, fingerprint, attempts and aggregated rows.
- A `RootCauseResult`:
  - `status`: `completed`, `limit_reached`, `premise_false`, `incomplete_period`, `no_change`, `no_data` or `failed`.
  - `summary`.
  - `context`: period, metric, `scope` (the row scope actually queried), `normalization` (the metric's order-status rule).
  - `causal_path`.
  - `contribution_rows` that partition the total change.
  - `reconciliation`.
  - `unanalyzed`.
  - `steps` with SQL evidence.
  - `query_count`, `depth`, `query_latency_ms`.
  - `caveats`.

## Procedure
1. **Parse deterministically.** No model is involved.
   - Read the metric from the registry aliases: `net_gmv`, `gmv`, `refund`, `order_count`.
   - Read the periods: month or quarter, “cùng kỳ”; the default baseline is the previous period.
   - Read the claimed direction, and scope filters only when the value exists in the catalogs (region words, channel names).
   - Missing metric or period → ask for clarification; never guess.
2. **Confirm the phenomenon first.** Run one totals query for both periods, then check in this order:
   - Empty result → `no_data`.
   - One period has < 20% of the other's orders → `incomplete_period`.
   - The claimed direction is wrong → `premise_false`.
   - The change is under 0.5% → `no_change`.

   Any of these stops the run. Never build causes for a change that did not happen.
3. **Plan, then wait for review.**
   - Start with a metric step when the metric has components (`net_gmv = gmv − refund`; `gmv` is split into orders × AOV by Shapley).
   - Then add dimensions in the order region → channel → promotion → category → product, plus `order_status` only for `refund` and `net_gmv`.
   - Leave out dimensions fixed by the principal (a regional manager's region) or by the question, and blocked allocations (refund by category or product).
   - The run waits at `plan_review` unless `auto_approve_plan` is set. The user may add, drop or reorder whitelisted dimensions. Anything else returns 422 `PLAN_DIMENSION_NOT_ALLOWED`, and every edit is audited as `plan.edited`.
4. **One query per step, checkpoint after each.**
   - Build each query from a fixed template: segment × (focus, peers outside the focus) × period, plus order counts n0/n1.
   - Every query goes through `ValidateSQLTool` (UC-08 policy and row scope).
   - Every query also goes through the UC-07 cost gate. An over-threshold query pauses the run at `waiting_approval`. After an admin approves, the run resumes that same step.
   - On resume, a `doing` step goes back to `todo`. `done` steps are never re-executed.
5. **Branch.**
   - Drill into a segment when its share of the branch change is ≥ 50%.
   - Also drill when its peer-adjusted (abnormal) contribution is ≥ 30% of the branch change and at least 1.5× the runner-up.
   - Never drill into a segment that holds ≥ 95% of the focus's orders in both periods (`non_discriminating`).
   - Otherwise try the next dimension on the same branch.
6. **Stop.**
   - Stop at the depth limit (≤ 4), at the query budget (≤ 20), when the branch is < 5% of the total change, or when the plan is exhausted.
   - Remaining steps become `skipped` with a reason and are listed in `unanalyzed`. The summary must say what was not analyzed.
7. **Retry.**
   - Retry `QUERY_TIMEOUT`, `DB_CONNECTION_ERROR` and `QUERY_ERROR` at most twice. Every attempt counts toward the budget.
   - Then mark the step `failed`, add a caveat, and continue with the next dimension.
   - Policy and validation denials are never retried.
8. **Conclude.**
   - Build contribution rows from the query rows: the cause plus “the rest” at every level, with value and % of the total change.
   - The reconciliation sum must be within 5% of the confirmed total change. The UI shows this as the verification badge.
   - Attach the SQL of each step.
   - Report the summed database time (`query_latency_ms`; approval waits excluded).
   - Mention matching `business_events` as context, not evidence.

## Safety
- Never let a model or the user write SQL for a step. Identifiers come only from the registries; values are escaped literals.
- Never widen a principal's scope. A regional manager's region is fixed. Changing the principal mid-run cancels the run instead of reusing numbers.
- Store only aggregated rows in the plan. Plans pass the output PII scan before they are checkpointed.
- An arithmetic contribution is not proof of causation; always say so. A conclusion reached after a failed step is less reliable, and its caveat must stay visible.
- Requires the checkpoint schema (`python -m analytics_backend.database.setup_memory` on a new app DB); without it the run ends with `ROOT_CAUSE_ERROR`.

## Example
Regional manager (Trung): “Vì sao số đơn tháng 6/2026 giảm so với tháng 5?”
- **Premise:** 8.802 → 8.191, confirmed −611 orders.
- **channel:** Shopee holds 72.8% → drill.
- **promotion:** “NONE” holds all focus orders → `non_discriminating`, no drill.
- **category:** Đồ gia dụng holds only 37.3% of the branch change (< 50%), but its peer-adjusted contribution is 30.8% and ≥ 1.5× the runner-up → drill.
- **product:** no dominant segment → stop.
- **Conclusion:** Trung × Shopee × Đồ gia dụng.
  - Shopee −445 (72.8%), Đồ gia dụng −166 (27.2%).
  - Rows reconcile exactly to −611 (gap 0%).
  - 7 queries; 2 UC-07 approvals under the default threshold.
