"""Score final UC-03 reports against evaluator-owned execution results."""
import argparse
import json
from pathlib import Path
from statistics import mean
from time import perf_counter

from analytics_db_tools.contracts import ExecutionResult
from analytics_backend.agents.insights.report import prepare_insights, render_insights
from analytics_backend.agents.model import AnalyticsModel
from analytics_backend.config import Settings
from analytics_backend.schemas.uc01 import IntentSpec, SQLAnswer

from .scoring import chart_is_valid, claim_errors


CASES = Path(__file__).with_name("cases.jsonl")


def read_cases(path=CASES):
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def inputs(case):
    columns = [{"name": key, "type": value} for key, value in case["columns"].items()]
    rows = [dict(zip(case["columns"], row, strict=True)) for row in case["data"]]
    execution = ExecutionResult(success=True, data=rows, row_count=len(rows),
                                columns=columns, **case.get("execution", {}))
    answer = SQLAnswer(status="ok" if rows else "no_data", sql="SELECT * FROM fixture_result",
                       intent=IntentSpec(**case["intent"]), result_preview=rows[:50],
                       answer_text="", column_labels=case.get("column_labels", {}))
    return answer, execution


def run_case(case, model=None):
    answer, execution = inputs(case)
    before = dict(getattr(model, "tokens", {}))
    requests_before = getattr(model, "usage_requests", 0)
    observations_before = getattr(model, "usage_observations", 0)
    metrics = {}
    start = perf_counter()
    plan = prepare_insights(answer, execution, case["question"], model, case["id"], metrics=metrics)
    report = render_insights(plan, execution.columns, execution.data)
    elapsed = (perf_counter() - start) * 1000
    requests = getattr(model, "usage_requests", 0) - requests_before
    observations = getattr(model, "usage_observations", 0) - observations_before
    after = getattr(model, "tokens", {})
    tokens = {key: after.get(key, 0) - before.get(key, 0) if observations == requests else None
              for key in ("input_tokens", "output_tokens")}
    return report, execution, {**metrics, **tokens, "latency_ms": elapsed,
                               "provider_requests": requests, "usage_observations": observations}


def score(case, report, execution, metrics):
    gold = case["gold"]
    spec = report["chart_spec"]
    insights = report["insights"]
    errors = [claim_errors(insight, case, execution) for insight in insights]
    fields = spec["fields"]
    axes = [fields.get("x", fields.get("labels")), fields.get("y", fields.get("values"))]
    return {
        "id": case["id"], "gold": gold["type"], "predicted": spec["type"],
        "chart_correct": spec["type"] == gold["type"],
        "axes_correct": axes == gold["axes"] if gold["axes"] else not fields,
        "chart_valid": chart_is_valid(spec, execution),
        "claim_count_ok": gold["min"] <= len(insights) <= gold.get("max", 4)
            and len({item["claim"] for item in insights}) == len(insights),
        "caveat_ok": bool(report["caveats"]) or not gold.get("caveat"),
        "claims_verified": sum(not issues for issues in errors), "claims_published": len(insights),
        "claims": [{"claim": item["claim"], "evidence": item["evidence"], "errors": problems}
                   for item, problems in zip(insights, errors)],
        "caveats": report["caveats"], **metrics,
    }


def summarize(records):
    known = [row for row in records if row["input_tokens"] is not None]
    published = sum(row["claims_published"] for row in records)
    verified = sum(row["claims_verified"] for row in records)
    requests = sum(row["provider_requests"] for row in records)
    observations = sum(row["usage_observations"] for row in records)
    return {
        "runs": len(records), "chart_accuracy": mean(row["chart_correct"] for row in records),
        "valid_charts": sum(row["chart_valid"] for row in records),
        "correct_axes": sum(row["axes_correct"] for row in records),
        "runs_with_required_claim_count": sum(row["claim_count_ok"] for row in records),
        "runs_with_required_caveat": sum(row["caveat_ok"] for row in records),
        "claims_proposed": sum(row["proposed"] for row in records),
        "claims_rejected": sum(row["rejected"] for row in records),
        "claims_published": published, "claims_verified": verified,
        "numeric_fidelity": verified / published if published else None,
        "mean_latency_ms_per_run": mean(row["latency_ms"] for row in records),
        "mean_input_tokens_per_known_run": mean(row["input_tokens"] for row in known) if known else None,
        "mean_output_tokens_per_known_run": mean(row["output_tokens"] for row in known) if known else None,
        "usage_known_runs": len(known), "provider_requests": requests, "usage_observations": observations,
        "provider_usage_coverage": observations / requests if requests else None,
        "fallbacks": sum(row["fallback"] for row in records),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=("offline", "live"), default="offline")
    parser.add_argument("--output", type=Path, help="Write full JSON with claims and evidence.")
    args = parser.parse_args()
    from analytics_backend.evaluation_dashboard import MAX_CASE_SPANS
    from analytics_backend.observability import Capture
    settings = Settings.read() if args.mode == "live" else None
    records = []
    for case in read_cases():
        model = AnalyticsModel(settings) if settings else None
        capture = Capture(limit=MAX_CASE_SPANS)
        trace_token = capture.start()
        try:
            report, execution, metrics = run_case(case, model)
        finally:
            capture.stop(trace_token)
        scored = score(case, report, execution, metrics)
        scored["trace"] = [span for _, span in capture.spans]
        scored["trace_truncated"] = bool(capture.dropped)
        records.append(scored)
    summary = summarize(records)
    from .adverse import run_adverse
    adverse = run_adverse()
    n = summary["runs"]
    passed = (summary["chart_accuracy"] >= 0.8 and summary["valid_charts"] == n
              and summary["correct_axes"] == n and summary["numeric_fidelity"] == 1
              and summary["runs_with_required_claim_count"] == n
              and summary["runs_with_required_caveat"] == n and all(r["passed"] for r in adverse))
    result = {"mode": args.mode, "passed": passed, "summary": summary, "cases": records, "adverse": adverse}
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"mode": args.mode, "passed": passed, **summary,
                      "adverse_passed": sum(r["passed"] for r in adverse), "adverse_runs": len(adverse)}, indent=2))
    from evals.dashboard import publish
    publish(result, "UC-03", settings or Settings.read())
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
