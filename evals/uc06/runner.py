"""Evaluate SQL Reviewer on fixed, evaluator-owned good/bad SQL cases.

Offline mode measures structural rules with no LLM/DB. Live mode uses the
independent Reviewer LLM. Synthetic row previews are not ground-truth EX;
use compare.py for EX on a real dataset snapshot.
"""
import argparse
import json
import statistics
import time
from datetime import datetime, timezone
from pathlib import Path

from analytics_backend.config import ROOT, Settings
from analytics_backend.agents.reviewer.model import ReviewModel
from analytics_backend.agents.reviewer.reviewer import SqlReviewer
from analytics_backend.agents.reviewer.schemas import ReviewReport
from analytics_backend.agents.text_to_sql.prompts import OpenAIModel
from analytics_db_tools.contracts import ExecutionResult
from evals.dashboard import publish


CASES = ROOT / "evals/uc06/cases.jsonl"


class StructuralBaseline:
    def review(self, payload):
        return ReviewReport(verdict="approve", summary="No structural problem detected.", source="rules_only")


def read_cases(path=CASES):
    return [json.loads(line) for line in Path(path).read_text(encoding="utf-8").splitlines() if line.strip()]


def evaluate(cases, reviewer):
    cases_output = []
    for case in cases:
        begin = time.perf_counter()
        preview = case.get("preview", [])
        result = reviewer.review(
            question=case["question"], sql=case["sql"], intent=case.get("intent", {}),
            execution=ExecutionResult(success=True, data=preview, row_count=len(preview)),
            draft_answer=case.get("draft_answer", ""),
        )
        observed_categories = {f.category for f in result.findings}
        elapsed = round((time.perf_counter() - begin) * 1000, 2)
        record = {
            "id": case["id"],
            "expected": case["expected_verdict"],
            "predicted": result.verdict,
            "source": result.source,
            "expected_category": case.get("expected_category"),
            "observed_categories": sorted(observed_categories),
            "category_hit": case.get("expected_category") in observed_categories if case.get("expected_category") else None,
            "duration_ms": elapsed,
            "trace": [{"stage": "review_answer", "duration_ms": elapsed,
                       "review_verdict": result.verdict, "review_findings": len(result.findings), "skill": "sql-review"}],
        }
        cases_output.append(record)
    good = [x for x in cases_output if x["expected"] == "approve"]
    bad = [x for x in cases_output if x["expected"] == "request_changes"]
    tp = sum(x["predicted"] == "request_changes" for x in bad)
    tn = sum(x["predicted"] == "approve" for x in good)
    unavailable = sum(x["source"] == "unavailable" for x in cases_output)
    return {
        "completed": unavailable == 0,
        "unavailable_count": unavailable,
        "n_cases": len(cases_output),
        "correct_cases": len(good),
        "incorrect_cases": len(bad),
        "tp": tp, "fn": len(bad) - tp, "tn": tn, "fp": len(good) - tn,
        "error_recall": tp / len(bad) if bad and unavailable == 0 else None,
        "false_positive_rate": (len(good) - tn) / len(good) if good and unavailable == 0 else None,
        "precision": tp / (tp + len(good) - tn) if (tp + len(good) - tn) and unavailable == 0 else None,
        "mean_latency_ms": statistics.mean(x["duration_ms"] for x in cases_output) if cases_output else None,
        "cases": cases_output,
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--mode", choices=("offline", "live"), default="offline")
    parser.add_argument("--cases", type=Path, default=CASES)
    parser.add_argument("--output", type=Path, default=ROOT / "_local/artifacts/uc06")
    args = parser.parse_args()

    settings = Settings.read()
    model = StructuralBaseline()
    if args.mode == "live":
        model = ReviewModel(OpenAIModel(settings).model)
    report = evaluate(read_cases(args.cases), SqlReviewer(model))
    report.update({
        "mode": args.mode,
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "dataset": "evaluator-authored SQL cases with synthetic numerical previews (no DB execution)",
        "limitations": "Offline tests verify structural rule signals only; live quality and execution accuracy require API and PostgreSQL benchmark.",
        "tokens": None if args.mode == "offline" else {
            "input_tokens": model.input_tokens,
            "output_tokens": model.output_tokens,
        },
    })
    report['acceptance_targets'] = {'error_recall': 0.70, 'false_positive_rate_max': 0.20}
    report['acceptance_met'] = bool(report['completed'] and report['error_recall'] is not None
        and report['false_positive_rate'] is not None and report['error_recall'] >= 0.70
        and report['false_positive_rate'] <= 0.20) if args.mode == 'live' else None
    args.output.mkdir(parents=True, exist_ok=True)
    path = args.output / f"uc06-{args.mode}-{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S')}.json"
    path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"UC06 {args.mode}: recall={report['error_recall']} FPR={report['false_positive_rate']} completed={report['completed']} report={path.relative_to(ROOT) if path.is_relative_to(ROOT) else path.name}")
    if report['cases']:
        publish(report, 'UC-06', settings)
    if not report['completed']:
        raise SystemExit(2)
    if args.mode == 'live' and not report['acceptance_met']:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
