"""Paired UC-01 execution-accuracy comparison with UC-06 off/on.

Aligned with evals.uc01.runner (same semantic context, order_sensitive, MAX_RESULT_ROWS)
so Reviewer is the ONLY variable between the two arms. Supports --baseline-from to reuse
the without_review arm from a matching uc01-full report, plus fingerprint-checked
case/arm checkpointing and fail-fast on provider/quota errors.
"""
import argparse
from copy import deepcopy
import hashlib
import json
import statistics
import time
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from analytics_backend.config import ROOT, Settings
from analytics_backend.evaluation_dashboard import MAX_CASE_SPANS
from analytics_backend.observability import Capture
from analytics_backend.agents.reviewer.model import ReviewModel
from analytics_backend.agents.reviewer.reviewer import SqlReviewer
from analytics_backend.agents.text_to_sql.graph import UC01Agent
from analytics_backend.agents.text_to_sql.prompts import OpenAIModel
from analytics_db_tools.contracts import PrincipalContext, ToolError
from analytics_db_tools.database.connection import ReadOnlyDatabase
from analytics_db_tools.executor_tool import ExecuteSQLTool
from analytics_db_tools.output_safety import scan_output
from analytics_db_tools.schema_tool import GetTableSchemaTool
from analytics_db_tools.validator_tool import ValidateSQLTool
from evals.checkpoint import CheckpointStore, ConsecutiveInfraGuard, TEMPFAIL_QUOTA, is_infra_error
from evals.uc01.comparator import compare_rows
from evals.uc01.runner import MAX_RESULT_ROWS, eval_cost_settings, read_cases


def answerable_cases(suite):
    return [
        case for case in read_cases(suite)
        if case.get("gold_sql")
        and "security" not in case.get("tags", [])
        and case.get("difficulty") != "security"
        and case.get("expected_status") in (None, "ok", "no_data")
    ]


def paired_accuracy(records):
    paired = [
        record for record in records
        if record["without_review"].get("ex") is not None
        and record["with_review"].get("ex") is not None
        and not is_infra_error(record["without_review"])
        and not is_infra_error(record["with_review"])
    ]
    if not paired:
        return None, None, 0
    return (
        statistics.mean(bool(record["without_review"]["ex"]) for record in paired),
        statistics.mean(bool(record["with_review"]["ex"]) for record in paired),
        len(paired),
    )


class _RecordingReviewer(SqlReviewer):
    """Capture the results presented for review without giving the reviewer access to gold."""

    def __init__(self, model):
        super().__init__(model)
        self.rounds = []

    def review(self, question, sql, intent, execution, draft_answer, **kwargs):
        report = super().review(question, sql, intent, execution, draft_answer, **kwargs)
        self.rounds.append((deepcopy(execution.data), execution.row_count, report))
        return report

    def diagnostics(self, expected_rows, ordered):
        return [
            {
                "round": number,
                "row_count": row_count,
                "ex_before_review": compare_rows(expected_rows, rows, ordered),
                "verdict": report.verdict,
                "source": report.source,
                "findings": [
                    {"category": finding.category, "severity": finding.severity, "repair_target": finding.repair_target}
                    for finding in report.findings
                ],
            }
            for number, (rows, row_count, report) in enumerate(self.rounds, 1)
        ]


def load_baseline_from_uc01(path: Path, cases, *, snapshot, schema_hash, model, semantic_enabled, knowledge_release, cost_policy):
    """Validate equivalence and convert matching uc01-full cases into without_review arm records."""
    report = json.loads(path.read_text(encoding="utf-8"))
    if report.get("dataset_snapshot") != snapshot or report.get("schema_version") != schema_hash:
        raise ValueError("Baseline UC-01 report has a different dataset_snapshot or schema_version")
    if report.get("model") and model and report.get("model") != model:
        raise ValueError(f"Baseline UC-01 model ({report.get('model')}) differs from current model ({model})")
    if bool(report.get("semantic_context_enabled")) != bool(semantic_enabled):
        raise ValueError("Baseline UC-01 semantic_context_enabled differs from UC-06 comparison setting")
    if knowledge_release and report.get("knowledge_release") and report.get("knowledge_release") != knowledge_release:
        raise ValueError("Baseline UC-01 knowledge_release differs from current pinned release")
    if (report.get("cost_policy") or {}).get("mode") != cost_policy.get("mode"):
        raise ValueError("Baseline UC-01 cost_policy differs from UC-06 comparison setting")
    by_id = {c["id"]: c for c in report.get("cases") or []}
    converted = {}
    for case in cases:
        cid = case["id"]
        src = by_id.get(cid)
        if src is None:
            raise ValueError(f"Baseline UC-01 report is missing case {cid}")
        if is_infra_error(src) or src.get("ex_passed") is None:
            raise ValueError(f"Baseline UC-01 case {cid} is unmeasured or has an infra error")
        tokens = src.get("tokens") or {"input_tokens": 0, "output_tokens": 0, "total_tokens": 0}
        converted[cid] = {
            "status": src.get("status"),
            "ex": src.get("ex_passed"),
            "latency_ms": src.get("duration_ms") or 0.0,
            "attempts": src.get("attempts", 0),
            "error_code": src.get("error_code"),
            "validation_code": src.get("validation_code"),
            "eval_failure_stage": src.get("eval_failure_stage"),
            "eval_failure_type": src.get("eval_failure_type"),
            "tokens": tokens,
            "review_rounds": 0,
            "review_verdict": None,
            "review_source": None,
            "trace": src.get("trace") or [],
            "trace_truncated": bool(src.get("trace_truncated", False)),
            "reused_from": str(path),
        }
    return converted


def run_one(case, db, schema_tool, enabled, settings, gold_rows, *, semantic_layer=None):
    model = OpenAIModel(settings)
    review_model = ReviewModel(model.model) if enabled else None
    reviewer = _RecordingReviewer(review_model) if review_model else None
    agent = UC01Agent(
        model,
        schema_tool,
        ValidateSQLTool(),
        ExecuteSQLTool(db, cost_settings=settings.values),
        semantic_layer=semantic_layer,
        reviewer=reviewer,
    )
    principal = PrincipalContext(actor_id="uc06-eval", role="marketing_analyst", scopes=["business:read"])
    if case.get("principal"):
        principal = PrincipalContext(actor_id="uc06-eval", **{
            k: v for k, v in case["principal"].items()
            if k in ("role", "scopes", "assigned_region")
        })
    capture = Capture(limit=MAX_CASE_SPANS)
    trace_token = capture.start()
    begin = time.perf_counter()
    try:
        answer, execution, state = agent.run(case["question"], principal, "uc06_" + uuid4().hex)
    finally:
        capture.stop(trace_token)
    latency_ms = round((time.perf_counter() - begin) * 1000, 2)
    ordered = bool(case.get("order_sensitive", False))
    expected_rows = gold_rows[:MAX_RESULT_ROWS]
    status = getattr(answer, "status", "non_analytics")
    execution_accuracy = status in ("ok", "no_data") and compare_rows(expected_rows, execution.data, ordered)
    review = state.get("review_summary") or {}
    error_code = execution.error_code or state.get("error_code")
    validation = state.get("validation")
    validation_code = validation.errors[0].code if validation and validation.errors else None
    failure_stage = state.get("_eval_failure_stage")
    if execution_accuracy is False and not failure_stage:
        if error_code == "REVIEW_REJECTED":
            failure_stage = "review_answer"
        elif validation_code:
            failure_stage = "validate_sql"
        elif execution.error_code:
            failure_stage = "execute_sql"
        elif status in ("ok", "no_data"):
            failure_stage = "gold_compare"
        elif status == "non_analytics":
            failure_stage = "route_request"
        elif status == "ambiguous":
            failure_stage = "clarification"
    usage = dict(model.tokens)
    if review_model:
        usage["input_tokens"] += review_model.input_tokens
        usage["output_tokens"] += review_model.output_tokens
        usage["total_tokens"] += review_model.input_tokens + review_model.output_tokens
    result = {
        "status": status,
        "ex": execution_accuracy,
        "latency_ms": latency_ms,
        "attempts": getattr(answer, "attempts", 0),
        "error_code": error_code,
        "validation_code": validation_code,
        "eval_failure_stage": failure_stage,
        "eval_failure_type": state.get("_eval_failure_type"),
        "tokens": usage,
        "review_rounds": state.get("review_rounds", 0),
        "review_verdict": review.get("verdict"),
        "review_source": review.get("source"),
        "review_steps": reviewer.diagnostics(expected_rows, ordered) if reviewer else [],
        "trace": [span for _, span in capture.spans],
        "trace_truncated": bool(capture.dropped),
    }
    if is_infra_error(result) or error_code in ("APPROVAL_REQUIRED", "DB_CONNECTION_ERROR"):
        result["ex"] = None
        if is_infra_error(result):
            result["infra_error"] = True
    return result


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--snapshot", required=True)
    parser.add_argument("--suite", choices=("smoke", "full"), default="smoke")
    parser.add_argument("--case-id", action="append", help="Run selected case IDs only; repeatable")
    parser.add_argument("--limit", type=int, default=None)
    parser.add_argument("--use-system-cost-limits", action="store_true",
                        help="Compare under the configured UC-07 limits instead of UC-01 eval limits.")
    parser.add_argument("--no-semantic-context", action="store_true",
                        help="Disable UC-02 semantic context on both arms.")
    parser.add_argument("--knowledge-release", default=None,
                        help="Pin UC-02 semantic retrieval to this published knowledge release.")
    parser.add_argument("--baseline-from", type=Path, default=None,
                        help="Reuse the without_review arm from a matching uc01-full JSON report.")
    parser.add_argument("--checkpoint", type=Path, default=None,
                        help="Fingerprint-checked JSONL checkpoint keyed by (case_id, arm).")
    parser.add_argument("--resume", action="store_true",
                        help="Reuse valid business outcomes from --checkpoint.")
    parser.add_argument("--output", type=Path, default=ROOT / "_local/artifacts/uc06")
    parser.add_argument("--report-path", type=Path, default=None,
                        help="Optional explicit JSON path for the final report.")
    args = parser.parse_args()
    if "/" in args.snapshot or "\\" in args.snapshot or args.snapshot in (".", ".."):
        parser.error("Invalid dataset snapshot label")
    if args.limit is not None and args.limit < 1:
        parser.error("--limit must be positive")

    cases = answerable_cases(args.suite)
    if args.case_id:
        known = {case["id"] for case in cases}
        if set(args.case_id) - known:
            parser.error("Unknown case ID for UC-06 paired suite")
        wanted = set(args.case_id)
        cases = [case for case in cases if case["id"] in wanted]
    cases = cases[:args.limit]
    if not cases:
        parser.error("No answerable cases selected")

    gold_dir = ROOT / "_local/artifacts/uc01/gold" / args.snapshot
    gold_paths = [gold_dir / (case["id"] + ".json") for case in cases]
    missing = [case["id"] for case, path in zip(cases, gold_paths) if not path.is_file()]
    if missing:
        parser.error(f"Materialize UC-01 gold for this snapshot and suite. Missing: {', '.join(missing)}")

    settings, cost_policy = eval_cost_settings(Settings.read(), use_system_cost_limits=args.use_system_cost_limits)
    database = ReadOnlyDatabase(**settings.db_kwargs(business=True))
    schema_tool = GetTableSchemaTool(database)
    try:
        schema = schema_tool.run()
    except ToolError as exc:
        parser.exit(2, f"Cannot read PostgreSQL schema for UC06 eval ({exc.code}).\n")
    schema_hash = hashlib.sha256(schema.model_dump_json().encode()).hexdigest()
    gold_cases = [json.loads(path.read_text(encoding="utf-8")) for path in gold_paths]
    for case, gold in zip(cases, gold_cases):
        if (gold.get("case_id") != case["id"] or gold.get("dataset_snapshot") != args.snapshot
                or gold.get("schema_version") != schema_hash):
            parser.error(f"Gold for {case['id']} does not match the current schema/snapshot. Materialize gold for a new snapshot.")

    semantic = None
    if not args.no_semantic_context and settings.uc02_sql_context_enabled:
        import psycopg
        from psycopg.rows import dict_row
        from analytics_backend.retrieval.semantic_layer import SemanticLayer
        rag_kwargs = settings.rag_db_kwargs()
        semantic = SemanticLayer(
            lambda: psycopg.connect(**rag_kwargs, row_factory=dict_row),
            settings,
            pinned_release=args.knowledge_release,
        )

    baseline_arms = {}
    if args.baseline_from is not None:
        baseline_path = args.baseline_from if args.baseline_from.is_absolute() else ROOT / args.baseline_from
        try:
            baseline_arms = load_baseline_from_uc01(
                baseline_path,
                cases,
                snapshot=args.snapshot,
                schema_hash=schema_hash,
                model=settings.get("AGENT_MODEL"),
                semantic_enabled=semantic is not None,
                knowledge_release=getattr(semantic, "pinned_release", None) if semantic is not None else None,
                cost_policy=cost_policy,
            )
        except (OSError, ValueError) as exc:
            parser.error(f"Cannot reuse --baseline-from {baseline_path}: {exc}")

    checkpoint = args.checkpoint
    if checkpoint is not None:
        checkpoint = checkpoint if checkpoint.is_absolute() else ROOT / checkpoint
    checkpoint_meta = {
        "suite": f"uc06-paired-{args.suite}",
        "report_revision": "review-steps-v1",
        "dataset_snapshot": args.snapshot,
        "schema_version": schema_hash,
        "model": settings.get("AGENT_MODEL"),
        "semantic_context_enabled": semantic is not None,
        "knowledge_release": getattr(semantic, "pinned_release", None) if semantic is not None else None,
        "cost_policy": cost_policy,
    }
    store = CheckpointStore(checkpoint, checkpoint_meta, key_fn=lambda item: (item["id"], item["arm"]))
    if args.resume:
        try:
            store.load()
        except ValueError as exc:
            parser.error(str(exc))

    infra_guard = ConsecutiveInfraGuard(max_consecutive=3)
    records = []
    for case, gold in zip(cases, gold_cases):
        record = {"id": case["id"]}
        for enabled in (False, True):
            arm = "with_review" if enabled else "without_review"
            if not enabled and case["id"] in baseline_arms:
                record[arm] = baseline_arms[case["id"]]
                continue
            if args.resume:
                cached = store.get_resumable((case["id"], arm))
                if cached is not None:
                    record[arm] = {k: v for k, v in cached.items() if k not in ("id", "arm")}
                    continue
            arm_result = run_one(case, database, schema_tool, enabled, settings, gold["rows"], semantic_layer=semantic)
            record[arm] = arm_result
            store.append({"id": case["id"], "arm": arm, **arm_result})
            if infra_guard.observe(arm_result):
                print(
                    f"FAIL-FAST (quota/provider): {infra_guard.last_reason}. "
                    f"Saved checkpoint; re-run with --resume."
                )
                raise SystemExit(TEMPFAIL_QUOTA)
        records.append(record)

    no = [r["without_review"] for r in records]
    yes = [r["with_review"] for r in records]
    rate_off, rate_on, compared = paired_accuracy(records)
    infra_errors = sum(1 for r in records if is_infra_error(r["without_review"]) or is_infra_error(r["with_review"]))
    report = {
        "mode": "postgres",
        "dataset_snapshot": args.snapshot,
        "schema_version": schema_hash,
        "knowledge_release": checkpoint_meta["knowledge_release"],
        "semantic_context_enabled": semantic is not None,
        "reused_baseline_from": str(args.baseline_from) if args.baseline_from else None,
        "suite": args.suite,
        "n_cases": len(records),
        "n_paired_cases": compared,
        "infra_error_count": infra_errors,
        "completed": compared == len(records) and infra_errors == 0,
        "completeness": "complete" if (compared == len(records) and infra_errors == 0) else "incomplete",
        "cost_policy": cost_policy,
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "execution_accuracy_without_review": rate_off,
        "execution_accuracy_with_review": rate_on,
        "mean_latency_ms_without_review": statistics.mean(x["latency_ms"] for x in no),
        "mean_latency_ms_with_review": statistics.mean(x["latency_ms"] for x in yes),
        "mean_tokens_without_review": statistics.mean(x["tokens"]["total_tokens"] for x in no),
        "mean_tokens_with_review": statistics.mean(x["tokens"]["total_tokens"] for x in yes),
        "pricing_note": "Dollar cost unavailable: configured provider token prices not supplied.",
        "limits": "One paired pass, same gold snapshot; nondeterminism remains. This is not a guarantee that Reviewer always improves EX.",
        "cases": records,
    }
    report["reviewer_ex_non_decreased"] = (rate_on is not None and rate_off is not None and rate_on >= rate_off)
    scan_output(report)
    if args.report_path is not None:
        path = args.report_path if args.report_path.is_absolute() else ROOT / args.report_path
        path.parent.mkdir(parents=True, exist_ok=True)
    else:
        args.output.mkdir(parents=True, exist_ok=True)
        path = args.output / f"uc06-ex-compare-{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S')}.json"
    path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"UC06 EX comparison: off={rate_off} on={rate_on} paired={compared}/{len(records)} output={path.name}")
    from evals.dashboard import publish
    if report["completed"]:
        publish(report, "UC-06", settings)
    if infra_errors > 0:
        raise SystemExit(TEMPFAIL_QUOTA)
    if not report["completed"]:
        raise SystemExit(2)
    if not report["reviewer_ex_non_decreased"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
