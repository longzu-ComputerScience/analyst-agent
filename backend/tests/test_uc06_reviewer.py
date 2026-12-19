"""UC-06 safety, evidence, and LangGraph integration tests (no provider needed)."""
import json
import pytest
from pydantic import ValidationError
from analytics_backend.agents.reviewer.reviewer import SqlReviewer
from analytics_backend.agents.reviewer.rules import redact_sql, structural_findings
from analytics_backend.agents.reviewer.schemas import ReviewFinding, ReviewReport
from analytics_backend.agents.text_to_sql.graph import UC01Agent
from analytics_backend.schemas.uc01 import IntentSpec, NaturalAnswer, RouteDecision, SQLGenerationOutput
from analytics_db_tools.contracts import ColumnInfo, ExecutionResult, PrincipalContext, SchemaInfo, TableInfo
from analytics_db_tools.validator_tool import ValidateSQLTool


class FakeModel:
    def __init__(self, candidates=None):
        self.candidates = iter(candidates or ["SELECT COUNT(*) AS n FROM orders"] * 3)
        self.generated = []
        self.output_repairs = 0

    def route_request(self, question):
        return RouteDecision(kind="analytics")

    def parse_intent(self, question, metadata):
        return IntentSpec(metric="order_count")

    def generate_sql(self, **kwargs):
        self.generated.append(kwargs)
        return SQLGenerationOutput(query_plan_summary="Count", tables_used=["orders"],
                                   sql_query=next(self.candidates))

    def compose_answer(self, **kwargs):
        return NaturalAnswer(answer_text="Có [[v1]] đơn hàng [[context]].")


class FakeSchema:
    def run(self):
        return SchemaInfo(tables=[TableInfo(table_name="orders",
            columns=[ColumnInfo(name="order_id", data_type="text")])])


class FakeExecutor:
    def __init__(self):
        self.calls = 0

    def run(self, validated, request_id, masked_columns=None):
        self.calls += 1
        assert validated.verify(request_id)
        return ExecutionResult(success=True, data=[{"n": 12}], row_count=1)


def outcome(verdict):
    if verdict == "approve":
        return ReviewReport(verdict="approve", summary="Số liệu nhất quán.")
    return ReviewReport(verdict="request_changes", summary="Có lỗi nghiệp vụ.",
        findings=[ReviewFinding(category="wrong_metric",
            evidence="Aggregation does not match the requested metric.",
            suggestion="Change the SQL metric and validate again.")])


class ScriptedReviewer:
    def __init__(self, outcomes):
        self.outcomes = iter(outcomes)
        self.calls = []

    def review(self, payload):
        self.calls.append(payload)
        return next(self.outcomes)


P = PrincipalContext(actor_id="test", role="marketing_analyst", scopes=["business:read"])


def agent_with(outcomes):
    model, executor, reviewer_model = FakeModel(), FakeExecutor(), ScriptedReviewer(outcomes)
    return UC01Agent(model, FakeSchema(), ValidateSQLTool(), executor,
                     reviewer=SqlReviewer(reviewer_model)), model, executor, reviewer_model


def test_unknown_table_repair_uses_schema_before_query_execution_and_review():
    model = FakeModel(['SELECT COUNT(*) AS n FROM missing_source', 'SELECT COUNT(*) AS n FROM orders'])
    executor = FakeExecutor()
    reviewer = ScriptedReviewer([outcome('approve')])
    agent = UC01Agent(model, FakeSchema(), ValidateSQLTool(), executor, reviewer=SqlReviewer(reviewer))

    answer, _, state = agent.run('Đếm đơn?', P, 'uc06-table-repair')

    assert answer.status == 'ok'
    assert 'repair_instruction' not in model.generated[0]['error_context']
    repair = model.generated[1]['error_context']
    assert repair['code'] == 'UNKNOWN_TABLE'
    assert 'schema_context' in repair['repair_instruction']
    assert 'giữ nguyên chỉ số, bộ lọc, thời gian' in repair['repair_instruction']
    assert executor.calls == len(reviewer.calls) == state['review_rounds'] == 1


def test_approve_review_visible_in_state_and_answer():
    agent, model, executor, reviewer = agent_with([outcome("approve")])
    answer, _, state = agent.run("Đếm đơn?", P, "uc06-a")
    assert answer.status == "ok"
    assert answer.review_report["verdict"] == "approve"
    assert answer.review_report["status"] == "approved"
    assert state["review_summary"]["verdict"] == "approve"
    assert state["review_rounds"] == 1
    assert len(reviewer.calls) == executor.calls == len(model.generated) == 1
    assert reviewer.calls[0]["result_table"] == [{"n": 12}]


def test_reviewer_receives_full_result_and_checks_claims_against_every_row():
    from analytics_backend.agents.reviewer.model import SYSTEM

    rows = [{"date": f"2026-04-{day:02}", "cancel_rate": day / 10} for day in range(1, 8)]
    scripted = ScriptedReviewer([outcome("approve")])
    execution = ExecutionResult(success=True, data=rows, row_count=7)
    draft = "The highest rate was on 2026-04-07. " + ("More context. " * 120)
    report = SqlReviewer(scripted).review(
        "Find the highest daily cancellation rate.",
        "SELECT date, cancel_rate FROM daily_rates ORDER BY date",
        {"metric": "cancel_rate"},
        execution,
        draft,
    )

    assert report.verdict == "approve"
    assert scripted.calls[0]["result_table"] == rows
    assert scripted.calls[0]["draft_answer"] == draft
    assert "Compare every date, metric and numerical claim" in SYSTEM
    assert "Recompute requested" in SYSTEM
    assert "all returned rows" in SYSTEM
    assert "Charts are rendered downstream after approval" in SYSTEM


@pytest.mark.parametrize("row", [
    {"email": "customer@example.com"},
    {"description": "x" * (64 * 1024 + 1)},
])
def test_reviewer_uses_local_safe_fallback_when_full_table_cannot_be_sent(row):
    from analytics_backend.agents.result_data import result_table_fallback

    scripted = ScriptedReviewer([])
    execution = ExecutionResult(success=True, data=[row], row_count=1)
    report = SqlReviewer(scripted).review(
        "Summarize results", "SELECT value FROM data", {},
        execution, result_table_fallback(1),
    )

    assert report.verdict == "approve"
    assert report.source == "rules_only"
    assert scripted.calls == []
    assert report.findings[0].severity == "warning"


def test_reviewer_withholds_restricted_columns_even_when_aliased():
    from analytics_backend.agents.result_data import result_table_fallback

    scripted = ScriptedReviewer([])
    execution = ExecutionResult(success=True, data=[{"person": "Employee"}], row_count=1)
    report = SqlReviewer(scripted).review(
        "List employees", "SELECT employee_name AS person FROM employees", {},
        execution, result_table_fallback(1),
    )

    assert report.verdict == "approve"
    assert report.source == "rules_only"
    assert scripted.calls == []


def test_request_changes_runs_full_validate_execute_again():
    agent, model, executor, reviewer = agent_with([outcome("request_changes"), outcome("approve")])
    answer, _, state = agent.run("Đếm đơn?", P, "uc06-b")
    assert answer.status == "ok" and answer.attempts == 2
    assert executor.calls == 2 and len(reviewer.calls) == 2
    assert state["review_rounds"] == 2
    assert model.generated[1]["error_context"]["code"] == "REVIEW_REQUEST_CHANGES"
    assert model.generated[1]["error_context"]["review_findings"][0]["category"] == "wrong_metric"


@pytest.mark.parametrize(('revision_limit', 'expected_limit'), [
    ('', 50), (' LIMIT 1000', 50), (' LIMIT 25', 25),
])
def test_review_revision_keeps_user_requested_row_ceiling(revision_limit, expected_limit):
    from sqlglot import parse_one

    sql = 'SELECT COUNT(*) AS n FROM orders'
    model = FakeModel([f'{sql} LIMIT 50', sql + revision_limit])
    executor = FakeExecutor()
    reviewer = ScriptedReviewer([outcome('request_changes'), outcome('approve')])
    agent = UC01Agent(model, FakeSchema(), ValidateSQLTool(), executor, reviewer=SqlReviewer(reviewer))

    answer, _, state = agent.run('Đếm đơn hàng, tối đa 50 dòng.', P, 'uc06-keep-row-cap')

    assert answer.status == 'ok'
    assert executor.calls == 2 and len(reviewer.calls) == 2
    assert 'giới hạn số dòng' in model.generated[1]['error_context']['repair_instruction']
    revised = parse_one(state['candidate'].sql_query, read='postgres')
    assert int(revised.args['limit'].expression.this) == expected_limit


def test_row_cap_preservation_leaves_multiple_statements_for_validator():
    from analytics_backend.agents.text_to_sql.nodes import _preserve_review_row_cap

    revised = 'SELECT 1; SELECT 2'
    assert _preserve_review_row_cap('Tối đa 50 dòng.', 'SELECT 1 LIMIT 50', revised) == revised


@pytest.mark.parametrize('verdict,action', [('approve', 'approve'), ('request_changes', 'halt')])
def test_review_uses_selected_preview_and_never_expands_it(verdict, action):
    from analytics_backend.agents.text_to_sql.nodes import Nodes
    from analytics_backend.schemas.uc01 import SQLAnswer

    agent, model, executor, reviewer = agent_with([outcome(verdict)])
    nodes = Nodes(model, agent.schema_tool, agent.validator, executor, P, 'req', None,
                  reviewer=agent.reviewer)
    projection = 'SELECT order_id FROM orders LIMIT 100'
    state = {
        'question': 'List up to 500 orders.',
        'execution': ExecutionResult(success=True, row_count=100, truncated=True, approved_preview=True),
        'validation': agent.validator.run(projection, FakeSchema().run(), P, 'req'),
        'answer': SQLAnswer(intent=IntentSpec(), status='ok', sql=projection, result_preview=[{'order_id': 'demo'}], answer_text='', attempts=1),
    }
    state.update(nodes.compose_answer(state))
    assert '100' in state['answer'].answer_text
    assert nodes.review_answer(state)['review_action'] == action
    assert reviewer.calls[0]['approved_preview'] is True
    assert executor.calls == 0


def test_two_corrections_max_fails_closed():
    agent, model, executor, reviewer = agent_with([outcome("request_changes")] * 3)
    answer, execution, state = agent.run("Đếm đơn?", P, "uc06-c")
    assert answer.status == "cannot_answer" and answer.sql is None
    assert answer.result_preview == []
    assert answer.attempts == 3 and len(model.generated) == 3
    assert executor.calls == len(reviewer.calls) == 3
    assert state["review_rounds"] == 3 and state["review_action"] == "halt"
    assert execution.error_code == "REVIEW_REJECTED"


@pytest.mark.parametrize("reason,expected", [
    ("Secret provider token", "không khả dụng"),
    ("503: [429] The usage limit has been reached", "chạm giới hạn sử dụng"),
])
def test_review_model_unavailable_does_not_publish_result(reason, expected):
    class Broken:
        def review(self, payload):
            raise RuntimeError(reason)
    model, executor = FakeModel(), FakeExecutor()
    agent = UC01Agent(model, FakeSchema(), ValidateSQLTool(), executor, reviewer=SqlReviewer(Broken()))
    answer, _, state = agent.run("Đếm đơn?", P, "uc06-d")
    assert answer.status == "cannot_answer" and answer.sql is None
    assert "Secret" not in answer.answer_text
    assert expected in answer.answer_text
    assert answer.review_report["source"] == "unavailable"
    assert state["review_rounds"] == 1 and len(model.generated) == 1


@pytest.mark.parametrize("findings", [{}, {"findings": []}], ids=["missing", "empty"])
def test_invalid_structured_review_fails_closed(findings):
    agent, model, executor, reviewer = agent_with([
        {"verdict": "request_changes", "summary": "Missing evidence", **findings},
    ])
    answer, execution, state = agent.run("Count orders", P, "uc06-invalid-review")

    assert answer.review_report["source"] == "unavailable"
    assert answer.review_report["verdict"] == "request_changes"
    assert answer.status == "cannot_answer" and answer.sql is None and answer.result_preview == []
    assert execution.error_code == "REVIEW_REJECTED"
    assert state["review_action"] == "halt"
    assert len(model.generated) == executor.calls == len(reviewer.calls) == 1


def test_greeting_bypasses_reviewer():
    model, executor = FakeModel(), FakeExecutor()
    model.route_request = lambda question: RouteDecision(kind="greeting")
    class Forbidden:
        def review(self, payload): pytest.fail("Reviewer must not see greetings")
    agent = UC01Agent(model, FakeSchema(), ValidateSQLTool(), executor, reviewer=SqlReviewer(Forbidden()))
    answer, _, state = agent.run("Chào", P, "uc06-greet")
    assert answer.kind == "greeting" and executor.calls == 0 and state["attempts"] == 0


def test_validator_still_rejects_unsafe_sql_before_reviewer():
    class Forbidden:
        def review(self, payload): pytest.fail("Reviewer must not see DML")
    model, executor = FakeModel(["DELETE FROM orders"]), FakeExecutor()
    agent = UC01Agent(model, FakeSchema(), ValidateSQLTool(), executor, reviewer=SqlReviewer(Forbidden()))
    answer, _, _ = agent.run("Xóa đơn", P, "uc06-bad")
    assert answer.status == "error" and executor.calls == 0


@pytest.mark.parametrize("sql,intent,category", [
    ("SELECT SUM(i.price) FROM order_items i JOIN payments p ON i.order_id=p.order_id", {"metric":"gmv"}, "join_fanout"),
    ("SELECT SUM(i.price) FROM order_items i JOIN reviews r ON i.order_id=r.order_id", {"metric":"gmv"}, "join_fanout"),
    ("SELECT SUM(i.price) FROM orders o JOIN order_items i ON i.order_id=o.order_id", {"metric":"gmv"}, "missing_filter"),
    ("SELECT SUM(i.price) FROM orders o JOIN order_items i ON i.order_id=o.order_id WHERE o.order_status='delivered'", {"metric":"net_gmv"}, "wrong_metric"),
    ("SELECT COUNT(*) FROM orders", {"metric":"order_count","time_range":{"start":"2025-01-01","end":"2026-01-01"}}, "time_range"),
])
def test_structural_categories(sql, intent, category):
    assert category in {f.category for f in structural_findings(sql, intent)}


def test_preaggregated_payment_join_does_not_trigger_fanout():
    sql = "SELECT SUM(i.price) FROM order_items i JOIN (SELECT DISTINCT order_id FROM payments) p ON i.order_id=p.order_id"
    assert not any(f.category=="join_fanout" for f in structural_findings(sql, {"metric":"order_count"}))


@pytest.mark.parametrize(('mode', 'expected_count', 'expected_finding'), [
    ('fanout', 1, 'error'),
    ('equal', 1, None),
    ('timeout', 1, 'warning'),
    ('cost', 1, 'warning'),
    ('denied', 0, 'warning'),
    ('preview', 0, None),
    ('unsupported', 0, None),
    ('answer_only', 1, None),
])
def test_order_payments_fanout_probe_is_bounded_and_preserves_review_flow(mode, expected_count, expected_finding):
    class RefundSchema:
        def run(self):
            return SchemaInfo(tables=[
                TableInfo(table_name='orders', columns=[
                    ColumnInfo(name='order_id', data_type='text'),
                    ColumnInfo(name='refund_amount', data_type='bigint'),
                ]),
                TableInfo(table_name='payments', columns=[
                    ColumnInfo(name='order_id', data_type='text'),
                    ColumnInfo(name='payment_type', data_type='text'),
                ]),
            ])

    class RefundValidator(ValidateSQLTool):
        def run(self, sql, schema, principal, request_id, max_rows=1000):
            assert principal == P
            if mode == 'denied' and max_rows == 1:
                from analytics_db_tools.contracts import ValidationIssue, ValidationResult
                return ValidationResult(errors=[ValidationIssue(code='ROW_SCOPE_DENIED', message='denied')])
            return super().run(sql, schema, principal, request_id, max_rows)

    class RefundExecutor(FakeExecutor):
        def run(self, query, request_id, masked_columns=None):
            result = super().run(query, request_id, masked_columns)
            return result.model_copy(update={'approved_preview': mode == 'preview'})

        def run_review_probe(self, query, request_id):
            probes.append(query)
            assert query.verify(request_id)
            assert query.max_rows == 1
            assert 'COUNT(DISTINCT o.order_id)' in query.source_sql
            assert "p.payment_type = 'card'" in query.source_sql
            if mode in ('timeout', 'cost'):
                return ExecutionResult(error_code='QUERY_TIMEOUT' if mode == 'timeout' else 'APPROVAL_REQUIRED')
            return ExecutionResult(success=True, row_count=1, data=[
                {'joined_rows': 2, 'distinct_orders': 1 if mode == 'fanout' else 2},
            ])

    probes = []
    sql = ("SELECT SUM(o.refund_amount) AS n FROM orders o "
           "JOIN payments p ON o.order_id = p.order_id WHERE p.payment_type = 'card'")
    if mode == 'unsupported':
        sql = sql.replace('JOIN payments', 'LEFT JOIN payments')
    second_sql = 'SELECT SUM(refund_amount) AS n FROM orders'
    responses = [outcome('approve')]
    if mode == 'fanout':
        responses += [outcome('approve')]
    if mode == 'answer_only':
        responses = [ReviewReport(verdict='request_changes', summary='Sửa diễn giải.',
            findings=[ReviewFinding(category='unsupported_claim', repair_target='answer',
                evidence='A claim does not match the result.', suggestion='Use the existing result.')]),
            outcome('approve')]
    reviewer, executor = ScriptedReviewer(responses), RefundExecutor()
    agent = UC01Agent(FakeModel([sql, second_sql]), RefundSchema(), RefundValidator(), executor,
                      reviewer=SqlReviewer(reviewer))
    answer, _, state = agent.run('Tổng tiền hoàn?', P, 'bounded-fanout')
    assert answer.status == 'ok'
    assert len(probes) == expected_count
    assert executor.calls == (2 if mode == 'fanout' else 1)
    findings = [f for f in reviewer.calls[0]['structural_evidence'] if f['category'] == 'join_fanout']
    assert [f['severity'] for f in findings] == ([expected_finding] if expected_finding else [])
    counts = reviewer.calls[0].get('fanout_counts')
    if mode in ('fanout', 'equal', 'answer_only'):
        assert counts == {'joined_rows': 2, 'distinct_orders': 1 if mode == 'fanout' else 2}
    else:
        assert counts is None
    if mode == 'fanout':
        assert 'produced 2 rows. The distinct order count was 1.' in state['review_feedback'][0]['evidence']
    if mode == 'answer_only':
        assert reviewer.calls[1]['fanout_counts'] == counts


def test_sql_literal_redaction_keeps_dates():
    safe = redact_sql("SELECT COUNT(*) FROM orders WHERE order_id='private-customer-id' AND order_purchase_timestamp>='2025-01-01'")
    assert "private-customer-id" not in safe
    assert "2025-01-01" in safe


def test_question_contact_is_redacted_before_review_model():
    scripted = ScriptedReviewer([outcome("approve")])
    data = ExecutionResult(success=True, data=[{"n":12}], row_count=1)
    result = SqlReviewer(scripted).review("Đếm đơn theo alice@example.com",
        "SELECT COUNT(*) FROM orders", {}, data, "Có 12 đơn.")
    assert result.verdict == "approve"
    assert "alice@example.com" not in json.dumps(scripted.calls)


def test_schema_cannot_approve_blocking_finding():
    with pytest.raises(ValidationError):
        ReviewReport(verdict="approve", summary="Invalid approval.",
            findings=[ReviewFinding(category="other",
                evidence="Business metric is not consistent with the stated definition.",
                suggestion="Recalculate the aggregate.")])


def test_repository_exposes_review_in_existing_frontend_contract():
    from datetime import datetime, timezone
    from uuid import uuid4
    from analytics_backend.database.repositories import run_view
    from analytics_backend.schemas.uc01 import SQLAnswer

    report = outcome("approve").presentation()
    answer = SQLAnswer(intent=IntentSpec(metric="order_count"), sql="SELECT COUNT(*) n FROM orders",
                       status="ok", answer_text="Có 12 đơn.", result_preview=[{"n": 12}],
                       review_report=report)
    row = {
        "id": uuid4(), "session_id": uuid4(), "answer": answer.model_dump(), "mode": "chat",
        "status": "succeeded", "question": "Có bao nhiêu đơn?",
        "uc01": {"graph": {"node": "review_answer.completed"}},
        "created_at": datetime.now(timezone.utc), "cancel_requested_at": None,
        "error_safe": None,
    }
    rendered = run_view(row, "req")
    assert rendered["result"]["review_report"]["status"] == "approved"
    assert rendered["result"]["sql_answer"]["status"] == "ok"


def test_trace_emits_verdict_but_no_raw_sql_or_free_text(caplog):
    import logging
    agent, _, _, _ = agent_with([outcome("request_changes"), outcome("approve")])
    with caplog.at_level(logging.INFO, logger="analytics.trace"):
        agent.run("Đếm đơn của khách alice@example.com?", P, "uc06-trace")
    records = [r.message for r in caplog.records if r.name == "analytics.trace"]
    review_records = [json.loads(x) for x in records if "review_verdict" in x]
    assert len(review_records) == 2
    assert [r["review_verdict"] for r in review_records] == ["request_changes", "approve"]
    assert all(r["skill"] == "sql-review" for r in review_records)
    assert all("alice@example.com" not in x and "SELECT COUNT" not in x for x in records)


def test_uc07_approval_is_rechecked_for_every_reviewer_revised_sql(monkeypatch):
    """Do not reuse cost approval from candidate 1 for Reviewer-produced candidate 2."""
    from analytics_backend.agents.text_to_sql import nodes
    from analytics_db_tools.contracts import CostAuthorization

    class StubExplain:
        def __init__(self, database):
            pass

        def run(self, query, request_id):
            return {"total_cost": 1.0, "estimated_rows": 1, "has_cartesian_join": False}

    class CountingApprovals:
        cost_threshold = 999.0

        def __init__(self):
            self.authorizations = []
            self.completed_queries = []

        def resume_sql(self, request_id, principal):
            return None

        def authorize(self, query, request_id, principal, estimate, source_sql, alternatives):
            self.authorizations.append(query.fingerprint)
            return CostAuthorization.issue(query)

        def completed(self, request_id, query, execution):
            self.completed_queries.append(query.fingerprint)

    class ApprovalExecutor(FakeExecutor):
        database = object()

        def explain(self, query, request_id):
            # nodes asks the executor for the estimate, so the stub belongs here.
            return StubExplain(self.database).run(query, request_id)

        def run(self, validated, request_id, masked_columns=None, authorization=None):
            assert authorization is not None
            return super().run(validated, request_id, masked_columns=masked_columns)

    model = FakeModel([
        "SELECT COUNT(*) AS n FROM orders",
        "SELECT COUNT(order_id) AS n FROM orders",
    ])
    executor = ApprovalExecutor()
    approvals = CountingApprovals()
    scripted = ScriptedReviewer([outcome("request_changes"), outcome("approve")])
    agent = UC01Agent(model, FakeSchema(), ValidateSQLTool(), executor,
                      approvals=approvals, reviewer=SqlReviewer(scripted))

    answer, _, state = agent.run("Đếm đơn?", P, "uc06-uc07")
    assert answer.status == "ok"
    assert state["review_rounds"] == 2
    assert len(approvals.authorizations) == 2
    assert len(set(approvals.authorizations)) == 2
    assert approvals.completed_queries == approvals.authorizations
    assert executor.calls == 2


def test_uc07_pausing_before_execution_never_calls_uc06_reviewer(monkeypatch):
    """UC-07 interruption remains a WorkerControl, not a generic agent error."""
    from analytics_backend.agents.text_to_sql import nodes
    from analytics_backend.approvals.cost import ApprovalPaused

    class StubExplain:
        def __init__(self, database):
            pass

        def run(self, query, request_id):
            return {"total_cost": 123.0, "estimated_rows": 10, "has_cartesian_join": False}

    class PausingApprovals:
        cost_threshold = 1.0

        def resume_sql(self, request_id, principal):
            return None

        def authorize(self, *args, **kwargs):
            raise ApprovalPaused()

    class ApprovalExecutor(FakeExecutor):
        database = object()

        def explain(self, query, request_id):
            return StubExplain(self.database).run(query, request_id)

    model, executor = FakeModel(), ApprovalExecutor()
    scripted = ScriptedReviewer([outcome("approve")])
    agent = UC01Agent(model, FakeSchema(), ValidateSQLTool(), executor,
                      approvals=PausingApprovals(), reviewer=SqlReviewer(scripted))
    with pytest.raises(ApprovalPaused):
        agent.run("Đếm đơn?", P, "uc06-paused")
    assert executor.calls == 0
    assert scripted.calls == []
def test_reviewer_preserves_interval_offsets_only_in_interval_context():
    sql = "SELECT INTERVAL '6 months', INTERVAL '3 months', INTERVAL '3 months', '123456'"
    safe = redact_sql(sql)
    assert safe.count("INTERVAL '6 MONTHS'") == 1
    assert safe.count("INTERVAL '3 MONTHS'") == 2
    assert "123456" not in safe


def test_one_progress_start_per_sql_attempt_and_reason_for_revision():
    from analytics_backend.agents import progress

    agent, _, _, _ = agent_with([outcome("request_changes"), outcome("approve")])
    starts = []

    def capture(state, node):
        if node in ("generate_sql", "execute_sql"):
            starts.append((node, state.copy()))

    agent.run("Đếm đơn?", P, "uc06-progress", checkpoint=capture)
    assert [node for node, _ in starts] == ["generate_sql", "execute_sql"] * 2
    lines = [progress.step_message(progress.STEP_MESSAGES, node, state) for node, state in starts]
    assert all("số đơn hàng" in line for line in lines)
    assert "cách tính chỉ số" in lines[2]
    assert "lần 2" in lines[3]


@pytest.mark.parametrize("final_verdict", ["approve", "request_changes", "unavailable"])
def test_uc6_reviews_uc3_chart_against_same_approved_rows(final_verdict):
    from analytics_backend.worker import Worker

    agent, model, executor, reviewer = agent_with([outcome("approve")])
    rows = [{"day": "2026-04-02", "cancel_rate": 3}, {"day": "2026-04-01", "cancel_rate": 1}]
    def execute(query, request_id, masked_columns=None):
        executor.calls += 1
        return ExecutionResult(success=True, data=rows, row_count=2)

    executor.run = execute
    model.propose_insights = lambda payload: {"chart": {"type": "table"}, "claims": []}
    stages, charts = [], []
    def review_chart(payload):
        charts.append(payload["chart_spec"])
        assert payload["result_table"] == rows
        if final_verdict == "unavailable":
            raise RuntimeError("unavailable")
        if len(charts) == 1:
            return {**outcome("request_changes").model_dump(),
                    "replacement": {"type": "line", "x": "day", "y": "cancel_rate"}}
        return outcome(final_verdict).model_dump()

    reviewer.review_chart = review_chart
    question = "Vẽ biểu đồ thể hiện tỷ lệ hủy đơn theo ngày."
    answer, execution, _ = agent.run(question, P, "chart-run", checkpoint=lambda s, n: stages.append(n))
    worker = Worker(None, {})
    worker.checkpoint = lambda job, state, node, progress=None: stages.append(node)
    plan = worker.prepare_reviewed_chart({"run_id": "chart-run"}, agent, answer, execution, question)
    assert stages.index("review_answer.completed") < stages.index("prepare_chart") < stages.index("review_chart")
    assert answer.review_report["verdict"] == "approve"
    assert answer.review_report["chart_review"]["passed"] == (final_verdict == "approve")
    assert plan["chart"]["type"] == ("line" if final_verdict == "approve" else "table")
    assert len(reviewer.calls) == executor.calls == len(model.generated) == 1
    if final_verdict != "unavailable":
        assert charts[1]["data"][0]["x"] == ["2026-04-01", "2026-04-02"]
        assert charts[1]["data"][0]["y"] == [1, 3]


def test_daily_maximum_is_in_draft_before_review_even_after_first_three_rows():
    from analytics_backend.agents.text_to_sql.nodes import Nodes
    from analytics_backend.schemas.uc01 import SQLAnswer

    agent, _, _, _ = agent_with([outcome("approve")])
    nodes = Nodes(agent.model, agent.schema_tool, agent.validator, agent.executor, P, "daily-max", None)
    rows = [{"day": f"2026-04-{day:02}", "cancel_rate_pct": 0.81 if day in (6, 7) else 0}
            for day in range(1, 8)]
    answer = SQLAnswer(intent=IntentSpec(metric="cancel_rate", dimensions=["day"]),
                       sql="SELECT day, cancel_rate_pct FROM daily_rates", tables_used=["daily_rates"],
                       status="ok", result_preview=rows[:3], answer_text="Bản tóm tắt chỉ có ba dòng đầu.")
    state = {"question": "Ngày nào có tỷ lệ hủy cao nhất? Vẽ biểu đồ đường.",
             "execution": ExecutionResult(success=True, data=rows, row_count=len(rows)),
             "answer": answer}
    draft = nodes.compose_answer(state)["answer"].answer_text
    assert "0,81%" in draft
    assert "06/04/2026, 07/04/2026" in draft
    assert "cao nhất trong dữ liệu truy vấn" in draft

    state["execution"].truncated = True
    assert "cao nhất" not in nodes.compose_answer(state)["answer"].answer_text


@pytest.mark.parametrize('final_verdict', ['approve', 'request_changes', 'unavailable'])
def test_answer_only_review_corrects_draft_without_regenerating_sql(final_verdict):
    finding = ReviewFinding(category='unsupported_claim', repair_target='answer',
                            evidence='The draft omits the returned count.',
                            suggestion='Insert the count from the approved result table.')
    rejected = ReviewReport(verdict='request_changes', summary='Thiếu số đơn.', findings=[finding])
    final_review = outcome('approve') if final_verdict == 'approve' else rejected
    agent, model, executor, reviewer = agent_with([rejected, final_review])
    if final_verdict == 'unavailable':
        review = reviewer.review

        def review_once(payload):
            if reviewer.calls:
                raise RuntimeError('unavailable')
            return review(payload)

        reviewer.review = review_once
    drafts = []

    def compose_answer(**payload):
        drafts.append(payload)
        if 'review_feedback' in payload:
            return NaturalAnswer(answer_text='Tổng cộng có [[v1]] đơn hàng [[context]].')
        return NaturalAnswer(answer_text='Có [[v1]] đơn hàng [[context]].')

    model.compose_answer = compose_answer
    answer, execution, state = agent.run('Đếm đơn?', P, 'uc06-answer-only')

    assert len(model.generated) == executor.calls == 1
    assert state['review_rounds'] == 2
    assert drafts[1]['review_feedback'][0]['suggestion'] == finding.suggestion
    assert drafts[1]['previous_draft'] == reviewer.calls[0]['draft_answer']
    assert drafts[1]['result_table'] == drafts[0]['result_table']
    assert state['answer_repairs'] == 1
    if final_verdict == 'approve':
        assert answer.status == 'ok'
        assert 'Tổng cộng' in answer.answer_text
    else:
        assert answer.status == 'ok'
        assert answer.result_preview == execution.data == [{'n': 12}]
        assert answer.review_report['status'] == 'data_verified'
        assert answer.review_report['data_verified'] is True
        assert 'chưa được xác nhận' in answer.answer_text
        assert 'Tổng cộng' not in answer.answer_text
        assert state['review_action'] == 'publish_data'


def test_warning_or_answer_targeted_time_range_finding_recomposes_without_rejecting_verified_sql():
    warn_finding = ReviewFinding(category='unsupported_claim', severity='warning', repair_target='answer',
                                 evidence='Draft wording is slightly imprecise.',
                                 suggestion='Clarify the wording without changing SQL.')
    time_finding = ReviewFinding(category='time_range', severity='error', repair_target='answer',
                                 evidence='Draft omitted the half-open date boundary phrasing.',
                                 suggestion='Mention Q3 2026 clearly in the answer text.')
    r1 = ReviewReport(verdict='request_changes', summary='Cảnh báo diễn đạt.', findings=[warn_finding])
    r2 = ReviewReport(verdict='request_changes', summary='Thiếu mô tả khoảng thời gian.', findings=[time_finding])
    agent, model, executor, _ = agent_with([r1, r2])
    answer, execution, state = agent.run('Đếm đơn?', P, 'uc06-answer-warning')

    assert len(model.generated) == executor.calls == 1
    assert state['answer_repairs'] == 1
    assert answer.status == 'ok'
    assert answer.result_preview == execution.data == [{'n': 12}]
    assert answer.review_report['data_verified'] is True
    assert state['review_action'] == 'publish_data'
