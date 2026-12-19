from contextlib import contextmanager
import pytest
from analytics_db_tools.contracts import ValidatedQuery, ToolError
from analytics_db_tools.executor_tool import ExecuteSQLTool


class Database:
    def __init__(self, cost=90000, rows=2000000):
        self.cost, self.rows, self.calls = cost, rows, []

    @contextmanager
    def connect(self):
        yield self

    def execute(self, sql):
        self.calls.append(sql)
        return self

    def fetchone(self):
        return {'QUERY PLAN': [{'Plan': {'Node Type': 'Limit', 'Total Cost': self.cost,
            'Startup Cost': 0, 'Plan Rows': 1001, 'Plans': [
                {'Node Type': 'Seq Scan', 'Total Cost': self.cost, 'Plan Rows': self.rows}]}}]}


def test_direct_executor_does_not_bypass_cost_gate():
    db = Database()
    result = ExecuteSQLTool(db).run(ValidatedQuery.issue('SELECT COUNT(*) FROM orders LIMIT 1001', 'r'), 'r')
    assert result.error_code == 'APPROVAL_REQUIRED'
    assert not any(sql.startswith('SELECT') for sql in db.calls)


def test_explain_requires_validated_query_and_never_analyzes():
    from analytics_db_tools.explain_tool import ExplainQueryTool
    db = Database()
    with pytest.raises(ToolError):
        ExplainQueryTool(db).run('SELECT pg_sleep(1)', 'r')
    assert db.calls == []
    estimate = ExplainQueryTool(db).run(ValidatedQuery.issue('SELECT COUNT(*) FROM orders LIMIT 1001', 'r'), 'r')
    assert estimate['max_scan_rows'] == 2000000
    assert estimate['total_cost'] == 90000
    assert any(sql.startswith('EXPLAIN (FORMAT JSON)') for sql in db.calls)
    assert not any('ANALYZE' in sql for sql in db.calls)


@pytest.mark.parametrize('cost', [float('nan'), float('inf'), -1])
def test_invalid_estimate_fails_closed(cost):
    from analytics_db_tools.explain_tool import ExplainQueryTool
    with pytest.raises(ToolError):
        ExplainQueryTool(Database(cost=cost)).run(ValidatedQuery.issue('SELECT 1', 'r'), 'r')


def test_cartesian_join_below_root_limit_is_blocked():
    from analytics_db_tools.explain_tool import summarize_plan, cost_action
    plan = {'Node Type': 'Limit', 'Total Cost': 5, 'Plan Rows': 1, 'Plans': [
        {'Node Type': 'Nested Loop', 'Total Cost': 999999, 'Plan Rows': 20000000}]}
    estimate = summarize_plan([{'Plan': plan}], 'SELECT COUNT(*) FROM orders CROSS JOIN customers LIMIT 1')
    assert cost_action(estimate, 50000, 1000000) == 'block'


@pytest.mark.parametrize('condition', ['1=1', 'orders.order_id = orders.order_id', 'TRUE OR orders.order_id = customers.customer_id'])
def test_tautological_join_below_limit_never_auto_runs(condition):
    from analytics_db_tools.explain_tool import summarize_plan, cost_action
    plan = {'Node Type': 'Limit', 'Total Cost': 1, 'Plan Rows': 1, 'Plans': [
        {'Node Type': 'Nested Loop', 'Total Cost': 999999, 'Plan Rows': 20000000}]}
    estimate = summarize_plan([{'Plan': plan}],
        'SELECT COUNT(*) FROM orders JOIN customers ON ' + condition + ' LIMIT 1')
    assert cost_action(estimate, 50000, 1000000) == 'block'


def test_direct_executor_respects_deployed_threshold(monkeypatch):
    monkeypatch.setenv('UC07_COST_THRESHOLD', '100')
    monkeypatch.setenv('UC07_SCAN_ROWS_THRESHOLD', '1000000')
    db = Database(cost=1000, rows=100)
    result = ExecuteSQLTool(db).run(ValidatedQuery.issue('SELECT COUNT(*) FROM orders LIMIT 1001', 'r'), 'r')
    assert result.error_code == 'APPROVAL_REQUIRED'
    assert not any(sql.startswith('SELECT') for sql in db.calls)


def test_parallel_scan_estimate_includes_gather_workers():
    from analytics_db_tools.explain_tool import summarize_plan
    plan = {'Node Type': 'Gather', 'Total Cost': 100, 'Plan Rows': 1, 'Workers Planned': 2, 'Plans': [
        {'Node Type': 'Seq Scan', 'Parallel Aware': True, 'Total Cost': 90, 'Plan Rows': 500000}]}
    estimate = summarize_plan([{'Plan': plan}], 'SELECT COUNT(*) FROM orders')
    assert estimate['max_scan_rows'] == 1500000
