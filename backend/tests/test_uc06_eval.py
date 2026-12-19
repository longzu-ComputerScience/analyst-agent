"""Regression checks for UC-06 EX selection, execution diagnostics and pairing."""
from types import SimpleNamespace

import pytest

from analytics_backend.config import Settings
from analytics_backend.agents.reviewer.schemas import ReviewFinding, ReviewReport
from analytics_db_tools.contracts import ExecutionResult
from evals.uc01.runner import eval_cost_settings
from evals.uc06 import compare


def test_smoke_selects_answerable_cases_with_expected_ok():
    cases = compare.answerable_cases("smoke")
    assert len(cases) == 8
    assert all(case["expected_status"] == "ok" for case in cases)


def test_paired_accuracy_uses_the_same_cases_on_both_sides():
    def case(off, on):
        return {"without_review": {"ex": off}, "with_review": {"ex": on}}
    assert compare.paired_accuracy([case(True, None), case(False, True)]) == (0.0, 1.0, 1)
    assert compare.paired_accuracy([case(True, None)]) == (None, None, 0)


def test_review_steps_score_each_snapshot_and_only_export_structured_metadata(monkeypatch):
    reports = iter([
        ReviewReport(
            verdict="request_changes", summary="review summary",
            findings=[ReviewFinding(category="time_range", evidence="finding detail", suggestion="repair detail")],
        ),
        ReviewReport(verdict="approve", summary="accepted"),
    ])
    monkeypatch.setattr(compare.SqlReviewer, "review", lambda *args, **kwargs: next(reports))
    reviewer = compare._RecordingReviewer(object())
    execution = ExecutionResult(success=True, data=[{"gmv": 100}], row_count=1)
    reviewer.review("Question", "SELECT 100", {}, execution, "Draft")
    execution.data[0]["gmv"] = 200
    reviewer.review("Question", "SELECT 200", {}, execution, "Draft")

    steps = reviewer.diagnostics([{"gmv": 100}], ordered=True)
    assert [s["ex_before_review"] for s in steps] == [True, False]
    assert [s["verdict"] for s in steps] == ["request_changes", "approve"]
    assert steps[0]["findings"] == [{"category": "time_range", "severity": "error", "repair_target": "sql"}]
    assert set(steps[0]) == {"round", "row_count", "ex_before_review", "verdict", "source", "findings"}


@pytest.mark.parametrize("status,error,validation,state,stage,expected_ex", [
    ("error", "APPROVAL_REQUIRED", None, {}, "execute_sql", None),
    ("error", "DB_CONNECTION_ERROR", None, {}, "execute_sql", None),
    ("error", "AGENT_ERROR", None, {"_eval_failure_stage": "generate_sql"}, "generate_sql", None),
    ("error", None, "UNKNOWN_COLUMN", {}, "validate_sql", False),
    ("ambiguous", None, None, {}, "clarification", False),
    ("non_analytics", None, None, {}, "route_request", False),
    ("cannot_answer", "REVIEW_REJECTED", None,
     {"review_summary": {"source": "unavailable", "verdict": "request_changes"}}, "review_answer", None),
    ("ok", None, None, {"review_summary": {"source": "llm_and_rules", "verdict": "approve"}}, None, True),
])
def test_eval_records_failure_stage_and_passes_eval_costs(
        monkeypatch, status, error, validation, state, stage, expected_ex):
    real_settings = Settings({"UC07_COST_THRESHOLD": "50000"})
    settings, _ = eval_cost_settings(real_settings)
    thresholds = []

    def executor(db, *, cost_settings):
        thresholds.append(cost_settings["UC07_COST_THRESHOLD"])
        return object()

    answer = SimpleNamespace() if status == "non_analytics" else SimpleNamespace(status=status, attempts=1)
    result = ExecutionResult(success=status == "ok", data=[{"n": 1}] if status == "ok" else [], error_code=error)
    if validation:
        state = {**state, "validation": SimpleNamespace(errors=[SimpleNamespace(code=validation)])}
    model = SimpleNamespace(model=object(), tokens={"input_tokens": 0, "output_tokens": 0, "total_tokens": 0})
    monkeypatch.setattr(compare, "OpenAIModel", lambda *_: model)
    monkeypatch.setattr(compare, "ReviewModel", lambda *_: SimpleNamespace(input_tokens=0, output_tokens=0))
    monkeypatch.setattr(compare, "ExecuteSQLTool", executor)
    monkeypatch.setattr(compare, "UC01Agent",
                        lambda *args, **kwargs: SimpleNamespace(run=lambda *_: (answer, result, state)))
    case = {"question": "Count orders", "gold_sql": "SELECT COUNT(*) AS n FROM orders"}
    record = compare.run_one(case, object(), object(), True, settings, [{"n": 1}])
    assert record["status"] == status
    assert record["error_code"] == error
    assert record["validation_code"] == validation
    assert record["eval_failure_stage"] == stage
    assert record["ex"] is expected_ex
    if error == "AGENT_ERROR":
        assert record["infra_error"] is True
    assert thresholds == ["1e18"]
    assert real_settings.get("UC07_COST_THRESHOLD") == "50000"
