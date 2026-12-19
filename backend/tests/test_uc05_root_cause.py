"""UC-05 offline tests: arithmetic, branching, limits, retry, resume and SQL safety.

A fake executor answers by inspecting the step's (dimension, focus) rather than
the SQL text, so no database is needed. SQL itself is checked separately against
the real validator (sqlglot) for every metric × dimension combination.
"""
import re
import pytest
from analytics_db_tools.contracts import (ColumnInfo, ExecutionResult, PrincipalContext, SchemaInfo, TableInfo)
from analytics_db_tools.validator_tool import ValidateSQLTool
from analytics_backend.agents.root_cause import contribution as C
from analytics_backend.agents.root_cause.dimensions import DIMENSIONS
from analytics_backend.agents.root_cause.engine import RootCauseEngine, SimulatedCrash, new_plan
from analytics_backend.agents.root_cause.intent import parse
from analytics_backend.agents.root_cause.metrics import METRICS
from analytics_backend.agents.root_cause.plan import Plan, PlanError, allowed_dimensions, apply_patch
from analytics_backend.agents.root_cause.report import build_result
from analytics_backend.agents.root_cause.runner import StepQueryRunner
from analytics_backend.agents.root_cause.sql_builder import Period, breakdown_sql, totals_sql

MA = PrincipalContext(actor_id='m', role='marketing_analyst', scopes=['business:read'])
RM = PrincipalContext(actor_id='t', role='regional_manager', scopes=['business:read'], assigned_region='TRUNG')
B, CUR = Period.of(['2026-05-01', '2026-06-01']), Period.of(['2026-06-01', '2026-07-01'])

COLUMNS = {
    'orders': ['order_id', 'customer_id', 'order_status', 'order_purchase_timestamp', 'channel_id', 'province_id',
               'region_id', 'refund_amount'],
    'order_items': ['order_id', 'order_item_id', 'product_id', 'seller_id', 'price', 'freight_value'],
    'products': ['product_id', 'category_id', 'product_category_name_vietnamese', 'product_name'],
    'order_promotions': ['order_id', 'promotion_id', 'attribution_type'],
    'promotions': ['promotion_id', 'promotion_name', 'discount_rate'],
    'business_events': ['event_id', 'event_date', 'event_name', 'event_type', 'region_id', 'channel_id', 'promotion_id'],
    'channels': ['channel_id', 'channel_name'],
    'regions': ['region_id', 'region_name'],
}


def schema():
    tables = [TableInfo(table_name=name, columns=[ColumnInfo(name=c, data_type='text') for c in cols])
              for name, cols in COLUMNS.items()]
    for t in tables:
        if t.table_name == 'channels':
            t.value_catalog = [{'channel_id': 'CH001', 'channel_name': 'Shopee Việt Kết'},
                               {'channel_id': 'CH002', 'channel_name': 'Lazada Việt Kết'},
                               {'channel_id': 'CH003', 'channel_name': 'Web Việt Kết'}]
    return SchemaInfo(tables=tables)


# Scenario S1 in miniature: Trung × Shopee × Đồ gia dụng is the injected drop.
WORLD = {
    'totals': {0: 8802, 1: 8191},
    ('channel', ()): [('CH001', 4440, 3995), ('CH002', 2606, 2533), ('CH003', 1756, 1663)],
    ('promotion', ('CH001',)): [('NONE', 4440, 3995)],
    ('category', ('CH001',)): [('Đồng hồ và quà tặng', 592, 381, 4000, 3052), ('Đồ gia dụng', 240, 73, 4690, 4458),
                               ('Máy tính', 329, 220, 3000, 2680), ('Khác', 3279, 3321, 30000, 30000)],
    ('product', ('CH001', 'Đồ gia dụng')): [('p1', 60, 20), ('p2', 60, 18), ('p3', 60, 17), ('p4', 60, 18)],
}


class FakeExecutor:
    """Answers totals/breakdown queries from WORLD; can fail N times for one dimension."""
    def __init__(self, fail=None, fail_times=0, code='QUERY_TIMEOUT'):
        self.calls, self.fail, self.fail_times, self.code = [], fail, fail_times, code

    def _focus(self, sql):
        found = []
        if "COALESCE(o.channel_id, 'UNKNOWN') = 'CH001'" in sql:
            found.append('CH001')
        if "= 'Đồ gia dụng'" in sql:
            found.append('Đồ gia dụng')
        return tuple(found)

    def run(self, query, request_id, masked_columns=None, authorization=None):
        sql = query.source_sql or query.sql   # the template text, before validator normalization
        assert query.verify(request_id)
        if 'business_events' in sql or 'FROM promotions' in sql:
            self.calls.append(('ctx', query.fingerprint))
            return ExecutionResult(success=True, data=[])
        if 'AS v0' not in sql:
            self.calls.append(('totals', query.fingerprint))
            data = [{'is_current': k, 'orders': v, 'value': v} for k, v in WORLD['totals'].items()]
            return ExecutionResult(success=True, data=data, row_count=2)
        dimension = next(d for d, spec in DIMENSIONS.items()
                         if re.search(re.escape(spec.order_sql) + r' AS segment', sql))
        self.calls.append((dimension, query.fingerprint))
        if dimension == self.fail and self.fail_times:
            self.fail_times -= 1
            return ExecutionResult(error_code=self.code)
        rows = WORLD.get((dimension, self._focus(sql)), [])
        data = [{'segment': r[0], 'v0': r[1], 'v1': r[2], 'p0': r[3] if len(r) > 3 else 0,
                 'p1': r[4] if len(r) > 4 else 0, 'n0': r[1], 'n1': r[2]} for r in rows]
        return ExecutionResult(success=True, data=data, row_count=len(data))


class Saver:
    def __init__(self):
        self.snapshots = []

    def __call__(self, plan):
        self.snapshots.append(plan.model_dump())


def engine(executor, principal=RM, saver=None, **kwargs):
    runner = StepQueryRunner(ValidateSQLTool(), executor, schema(), principal, 'run-1', sleep=lambda s: None)
    return RootCauseEngine(runner, saver or Saver(), **kwargs)


def plan_for(question='Vì sao số đơn tháng 6/2026 giảm so với tháng 5?', principal=RM, **options):
    return new_plan(question, principal, 'run-1', schema(), options)


# -- arithmetic ---------------------------------------------------------------
def test_shapley_split_is_exact():
    parts = C.shapley_product(100, 80, 50.0, 55.0)
    assert parts['count_effect'] + parts['average_effect'] == pytest.approx(80 * 55 - 100 * 50)


def test_excess_uses_peer_growth_and_branch_rule_finds_abnormal_segment():
    rows = [{'segment': s, 'v0': a, 'v1': b, 'p0': c, 'p1': d}
            for s, a, b, c, d in WORLD[('category', ('CH001',))]]
    stats, parent = C.segment_stats(rows)
    decision = C.decide(stats, parent)
    # Raw share alone would not drill (largest is 211/445 < 50%); the peer-adjusted rule picks the seeded one.
    assert max(s['share'] for s in stats) < 0.5
    assert decision.action == 'drill' and decision.segment == 'Đồ gia dụng'


def test_segment_holding_everything_is_not_a_cause():
    stats, parent = C.segment_stats([{'segment': 'NONE', 'v0': 100, 'v1': 80, 'n0': 100, 'n1': 80}])
    assert C.decide(stats, parent).rule == 'non_discriminating'


def test_reconcile_flags_gap_above_five_percent():
    assert C.reconcile([-60, -40], -100)['passed']
    assert not C.reconcile([-60, -30], -100)['passed']


# -- intent ---------------------------------------------------------------------
def test_parse_question_periods_direction_scope():
    intent = parse('Vì sao giá trị giao dịch thuần miền Bắc tháng 8/2026 giảm so với tháng 7?',
                   {'channel': {'CH002': 'Lazada Việt Kết'}})
    assert intent.metric == 'net_gmv' and intent.direction == 'decrease'
    assert intent.current.as_list() == ['2026-08-01', '2026-09-01']
    assert intent.baseline.as_list() == ['2026-07-01', '2026-08-01']
    assert intent.scope == [{'dimension': 'region', 'value': 'BAC'}]
    assert parse('Vì sao số đơn Shopee tháng 1/2026 tăng?', {'channel': {'CH001': 'Shopee Việt Kết'}}).baseline.as_list() \
        == ['2025-12-01', '2026-01-01']


def test_missing_metric_needs_clarification():
    from analytics_backend.agents.root_cause.engine import NeedsClarification
    with pytest.raises(NeedsClarification):
        plan_for('Vì sao tháng 6/2026 kém vậy?')


# -- SQL safety -------------------------------------------------------------------
@pytest.mark.parametrize('principal', [MA, RM])
@pytest.mark.parametrize('metric', list(METRICS))
def test_every_template_passes_the_real_validator(metric, principal):
    validator = ValidateSQLTool()
    focus = [{'dimension': 'region', 'value': 'TRUNG'}, {'dimension': 'channel', 'value': "CH'001"}]
    sqls = [totals_sql(metric, focus, B, CUR)] + [
        breakdown_sql(metric, d, focus, B, CUR) for d in DIMENSIONS if d not in METRICS[metric].blocked_dimensions]
    for sql in sqls:
        result = validator.run(sql, schema(), principal, 'r')
        assert result.is_valid, (sql, result.errors)
        if principal is RM:
            assert result.row_scope_enforced
    assert "'CH''001'" in sqls[0]   # literals are escaped, never spliced


def test_regional_manager_cannot_target_another_region():
    sql = totals_sql('order_count', [{'dimension': 'region', 'value': 'NAM'}], B, CUR)
    result = ValidateSQLTool().run(sql, schema(), RM, 'r')
    assert not result.is_valid and result.policy_reason_code == 'ROW_SCOPE_DENIED'


def test_sql_is_deterministic_for_resume():
    focus = [{'dimension': 'channel', 'value': 'CH001'}]
    assert breakdown_sql('gmv', 'category', focus, B, CUR) == breakdown_sql('gmv', 'category', focus, B, CUR)


# -- workflow ---------------------------------------------------------------------
def test_s1_finds_seeded_combination_and_reconciles():
    executor = FakeExecutor()
    plan = engine(executor, auto_approve=True).run(plan_for(), RM.role)
    result = build_result(plan)
    assert result['status'] == 'completed'
    assert [(c['dimension'], c['value']) for c in result['causal_path']] == [('channel', 'CH001'), ('category', 'Đồ gia dụng')]
    assert result['reconciliation']['passed'] and result['reconciliation']['gap_percent'] <= 5
    assert sum(r['change'] for r in result['contribution_rows']) == pytest.approx(-611)
    statuses = {s['dimension']: s['status'] for s in result['steps']}
    assert statuses == {'channel': 'done', 'promotion': 'done', 'category': 'done', 'product': 'done'}
    assert all(s['status'] in ('todo', 'doing', 'done', 'skipped', 'failed') for s in result['plan']['steps'])


def test_result_context_separates_scope_from_metric_rule_and_reports_query_time():
    class Timed(FakeExecutor):
        def run(self, query, request_id, masked_columns=None, authorization=None):
            result = super().run(query, request_id, masked_columns, authorization)
            result.execution_time_ms = 12.5
            return result
    plan = engine(Timed(), auto_approve=True).run(plan_for(), RM.role)
    result = build_result(plan)
    assert result['context']['scope'] == 'Miền Trung'
    assert result['context']['normalization'] == 'Đơn ở mọi trạng thái, theo ngày đặt hàng'
    executed = sum(1 for q in plan.query_log if q['ok'])
    assert result['query_latency_ms'] == pytest.approx(12.5 * executed)


def test_false_premise_stops_after_one_query():
    WORLD_UP = dict(WORLD, totals={0: 8191, 1: 9625})
    executor = FakeExecutor()
    import analytics_backend.agents.root_cause  # noqa: F401
    globals()['WORLD'], old = WORLD_UP, WORLD
    try:
        plan = engine(executor).run(plan_for(), RM.role)
    finally:
        globals()['WORLD'] = old
    result = build_result(plan)
    assert result['status'] == 'premise_false' and result['steps'] == [] and result['causal_path'] == []
    assert 'Tiền đề chưa đúng' in result['summary'] and len(executor.calls) == 1


def test_plan_waits_for_review_then_user_edit_is_applied():
    saver = Saver()
    plan = engine(FakeExecutor(), saver=saver).run(plan_for(), RM.role)
    assert plan.status == 'awaiting_review' and plan.steps and all(s.status == 'todo' for s in plan.steps)
    allowed = allowed_dimensions(plan.metric, RM.role, plan.scope)
    assert 'region' not in allowed               # fixed by the regional manager's scope
    with pytest.raises(PlanError):
        apply_patch(plan, ['region', 'channel'], allowed)
    apply_patch(plan, ['channel', 'category'], allowed)
    executor = FakeExecutor()
    plan = engine(executor).run(Plan.model_validate(plan.model_dump()), RM.role)
    assert plan.edited_by_user and [s.dimension for s in plan.steps] == ['channel', 'category']
    assert not any(d == 'promotion' for d, _ in executor.calls)


def test_failed_step_retries_then_continues_other_branch():
    executor = FakeExecutor(fail='promotion', fail_times=3)
    plan = engine(executor, auto_approve=True).run(plan_for(), RM.role)
    promo = next(s for s in plan.steps if s.dimension == 'promotion')
    assert promo.status == 'failed' and promo.attempts == 3 and promo.error_safe
    assert [d for d, _ in executor.calls].count('promotion') == 3
    assert plan.outcome == 'completed' and plan.focus_path[-1]['value'] == 'Đồ gia dụng'
    assert any('thất bại' in c for c in build_result(plan)['caveats'])


def test_policy_denial_is_not_retried():
    runner = StepQueryRunner(ValidateSQLTool(), FakeExecutor(), schema(), RM, 'run-1', sleep=lambda s: None)
    sql = totals_sql('order_count', [{'dimension': 'region', 'value': 'NAM'}], B, CUR)
    used = []
    outcome = runner.run(sql, lambda: used.append(1) or True)
    assert not outcome.success and outcome.error_code == 'ROW_SCOPE_DENIED' and used == []


def test_query_limit_stops_and_reports_unanalyzed():
    executor = FakeExecutor()
    plan = engine(executor, auto_approve=True).run(plan_for(max_queries=3), RM.role)
    result = build_result(plan)
    assert result['status'] == 'limit_reached' and plan.queries_used <= 3
    assert {u['dimension'] for u in result['unanalyzed']} == {'category', 'product'}
    assert 'chưa phân tích' in result['summary']


def test_depth_limit_stops_drilling():
    plan = engine(FakeExecutor(), auto_approve=True).run(plan_for(max_depth=1), RM.role)
    assert plan.depth == 1 and plan.outcome == 'limit_reached'
    assert any(s.skip_reason == 'depth_limit' for s in plan.steps)


def test_crash_after_step_two_resumes_without_rerunning_done_queries():
    saver = Saver()
    first = FakeExecutor()
    with pytest.raises(SimulatedCrash):
        engine(first, saver=saver, auto_approve=True, crash_after_step=2).run(plan_for(), RM.role)
    saved = Plan.model_validate(saver.snapshots[-1])
    assert [s.status for s in saved.steps] == ['done', 'done', 'todo', 'todo']
    done_before = {s.sql_fingerprint for s in saved.steps if s.status == 'done'}
    assert len(done_before) == 2
    second = FakeExecutor()
    plan = engine(second, auto_approve=True).run(saved, RM.role)
    assert not done_before & {fp for _, fp in second.calls}
    assert [d for d, _ in second.calls if d in DIMENSIONS] == ['category', 'product']
    uninterrupted = engine(FakeExecutor(), auto_approve=True).run(plan_for(), RM.role)
    assert plan.focus_path == uninterrupted.focus_path


def test_interrupted_doing_step_is_rerun():
    saver = Saver()
    plan = plan_for()
    plan = engine(FakeExecutor(), saver=saver, auto_approve=True).run(plan, RM.role)
    snapshot = Plan.model_validate(next(s for s in saver.snapshots
                                        if any(st['status'] == 'doing' for st in s['steps'])))
    snapshot.recover()
    assert all(s.status != 'doing' for s in snapshot.steps)


def test_invalid_transition_is_rejected():
    plan = plan_for()
    plan.steps = [*__import__('analytics_backend.agents.root_cause.plan', fromlist=['build_steps']).build_steps('order_count', ['channel'])]
    with pytest.raises(PlanError):
        plan.move(plan.steps[0], 'done')
