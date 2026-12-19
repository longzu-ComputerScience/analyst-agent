---
name: weekly-report
description: Create and verify an evidence-backed Vietnamese business KPI report for an authorized period and scope.
---

# Business report

Use for ISO weeks and full calendar months, quarters or years. Example input is tuần 27/2026, miền Nam. Use the caller's authenticated identity, selected period and requested scope. Return a verified BusinessReport, or the run status and reason when approval or data is pending.

1. Validate scope under UC-08. Resolve the current, previous and prior-year calendar windows and the source coverage cutoff.
2. Use the GMV, net transaction value and cancellation definitions. Apply the same filters and comparable coverage before computing variation. Run read-only SQL through the validator, UC-07 cost gate and the configured executor. Retain the query references and exact windows.
3. Find relevant business events for the effective window and scope. Verify each ID against business_events. State “chưa rõ nguyên nhân” when no relevant event is found.
4. Reuse the verified data for two or three charts. Link highlights to KPI evidence and attach verified event IDs for event context. Use null for unavailable comparisons and explain incomplete coverage.
5. Verify KPI values, scope, chart values and event references before publishing JSON and escaped HTML. Keep the saved SQL and approval state bound to the requester.

Final check: scope is authorized, KPI windows match their reference, every highlight has evidence, and every event belongs to the reporting window and scope.

