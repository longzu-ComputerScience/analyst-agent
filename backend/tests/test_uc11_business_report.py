from contextlib import nullcontext
from datetime import date, datetime, timezone
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from analytics_backend.agents.business_report import execution
from analytics_backend.agents.business_report.events import event_rows_sql, verified_events
from analytics_backend.agents.business_report.html import chart_comment
from analytics_backend.approvals.cost import ApprovalPaused, QueryStore
from analytics_backend.agents.business_report.kpis import coverage_sql, kpi_sql
from analytics_backend.agents.business_report.periods import normalize
from analytics_backend.agents.business_report.report import InsufficientReportData, build_report
from analytics_backend.config import Settings
from analytics_backend.database import repositories
from analytics_backend.schemas.uc01 import AssistantMessage
from analytics_backend.schemas.uc11 import PeriodInput, Window
from analytics_backend.services.errors import ApiError
from analytics_backend.worker import Worker
from analytics_db_tools.contracts import ExecutionResult, PrincipalContext, SchemaInfo, TableInfo, ToolError, ColumnInfo
from analytics_db_tools.validator_tool import ValidateSQLTool
from evals.uc11.offline import fixture_query, options
from evals.uc11.runner import RUN_ID, load_cases, offline, principal

COLUMNS = {
    'orders': ['order_id', 'order_purchase_timestamp', 'order_status', 'region_id', 'refund_amount'],
    'order_items': ['order_id', 'price'],
    'business_events': ['event_id', 'event_date', 'event_name', 'event_description', 'event_type', 'region_id'],
}
SCHEMA = SchemaInfo(tables=[TableInfo(table_name=table,
    columns=[ColumnInfo(name=name, data_type='text') for name in columns]) for table, columns in COLUMNS.items()])
WEEK = Window(start_date='2026-06-29', end_date='2026-07-06', query_end_date='2026-07-06')


@pytest.mark.parametrize('case', load_cases('cases'), ids=lambda case: case['id'])
def test_offline_cases(case):
    checks, _ = offline(case)
    assert all(checks.values()), checks


@pytest.mark.parametrize(('settings', 'uses_order_dates', 'cutoff'), [
    ({}, False, date(2026, 8, 5)),
    ({'UC11_COVERAGE_START': '', 'UC11_DATA_CUTOFF': ''}, False, date(2026, 8, 5)),
    ({'UC11_COVERAGE_START': '', 'UC11_DATA_CUTOFF': ' current '}, True, date(2026, 8, 6)),
    ({'UC11_DATA_CUTOFF': '2026-08-04'}, False, date(2026, 8, 4)),
    ({'UC11_COVERAGE_START': '2025-01-06', 'UC11_DATA_CUTOFF': '2026-08-05'}, False, date(2026, 8, 5)),
])
def test_report_cutoff_from_config_or_latest_order(settings, uses_order_dates, cutoff):
    spec = next(case for case in load_cases('cases') if case['id'] == 'partial')
    days = (cutoff - date.fromisoformat(spec['period']['start_date'])).days + 1
    case = {**spec, 'days': days}
    inputs = options(case)
    _, _, periods = normalize(inputs.period)
    fixture, retrieve = fixture_query(case, periods)
    queries = []

    def query(step, sql):
        queries.append(step)
        if step == 'coverage':
            assert "o.region_id = 'NAM'" in sql
            return [{'first_date': '2025-01-05', 'last_date': '2026-08-07'}]
        return fixture(step, sql)

    report = build_report(RUN_ID, principal(case), inputs, case['id'], query, retrieve,
                          coverage=execution.configured_coverage(Settings(settings)))
    assert ('coverage' in queries) is uses_order_dates
    assert report.data_cutoff == cutoff.isoformat()
    for window in report.windows.values():
        assert (date.fromisoformat(window.query_end_date) - date.fromisoformat(window.start_date)).days == days


@pytest.mark.parametrize('settings', [
    {'UC11_COVERAGE_START': '2025-01-06', 'UC11_DATA_CUTOFF': 'CURRENT'},
    {'UC11_COVERAGE_START': '2025-01-06', 'UC11_DATA_CUTOFF': '2026-02-30'},
    {'UC11_COVERAGE_START': '2026-08-06', 'UC11_DATA_CUTOFF': '2026-08-05'},
])
def test_invalid_report_coverage_has_specific_error(settings):
    with pytest.raises(ToolError) as error:
        execution.configured_coverage(Settings(settings))
    assert error.value.code == 'REPORT_COVERAGE_CONFIG_INVALID'


def test_chart_comments_use_observed_values_and_correct_units():
    trend = chart_comment('line', [('2026-06-29', 12), ('2026-06-30', 20), ('2026-07-01', 8)], 'VND')
    assert '20,00 VND tại 2026-06-30' in trend
    assert '8,00 VND tại 2026-07-01' in trend
    comparison = chart_comment('bar', [('Kỳ này', 0.8), ('Kỳ trước', 0.6), ('Cùng kỳ', 0.8)], '%')
    assert 'cao hơn kỳ trước 0,20 điểm phần trăm' in comparison
    assert 'bằng cùng kỳ' in comparison


@pytest.mark.parametrize(('cutoff', 'current', 'expected'), [
    (date(2026, 6, 28), [], 'bắt đầu ngày 29/06/2026, ngoài khoảng dữ liệu khả dụng'),
    (date(2026, 7, 5), [], 'Không có đơn hàng trong phạm vi đã chọn từ 29/06/2026 đến 05/07/2026'),
    (date(2026, 7, 5), [{'bucket': '2026-07-03', 'orders': 1, 'gmv': 20, 'net_gmv': 20, 'cancelled': 0}],
     'chỉ có đơn hàng trong một ngày (03/07/2026)'),
])
def test_insufficient_report_data_explains_the_cause(cutoff, current, expected):
    case = next(case for case in load_cases('cases') if case['id'] == 'promotion')
    with pytest.raises(InsufficientReportData) as failure:
        build_report(RUN_ID, principal(case), options(case), case['id'],
                     lambda key, _: current if key == 'kpi.current' else [],
                     lambda *_: [], coverage=(date(2025, 1, 6), cutoff))
    assert failure.value.code == 'REPORT_INSUFFICIENT_DATA'
    assert expected in str(failure.value)


def test_iso_year_boundary():
    period = PeriodInput(kind='week', start_date=date(2020, 12, 28), end_date=date(2021, 1, 3))
    _, label, periods = normalize(period)
    assert label == 'Tuần 53/2020'
    assert periods['prev'].start == date(2020, 12, 21)
    assert periods['yoy'] is None
    with pytest.raises(ValueError, match='INVALID_REPORT_PERIOD'):
        normalize(period.model_copy(update={'end_date': date(2021, 1, 4)}))


@pytest.mark.parametrize('role,scope,region', [('marketing_analyst', 'all', None),
                                             ('regional_manager', 'south', 'NAM')])
def test_report_sql_passes_shared_validator(role, scope, region):
    principal = PrincipalContext(actor_id='uc11', role=role, scopes=['data:read', 'business:read'],
                                 assigned_region=region)
    for sql in (coverage_sql(scope), kpi_sql(WEEK, scope, 'week'), event_rows_sql(WEEK, scope)):
        validation = ValidateSQLTool().run(sql, SCHEMA, principal, 'uc11')
        assert validation.is_valid, validation.errors
        assert validation.row_scope_enforced == bool(region)


def test_canonical_events_enforce_date_and_region():
    event = dict(event_id='EV002', event_date='2026-07-01', region_id='NAM',
                 event_type='promotion', event_name='Khuyến mãi', event_description='<b>trích dẫn</b>')
    assert verified_events([event], WEEK, 'south')['EV002'].event_description == '<b>trích dẫn</b>'
    with pytest.raises(ToolError) as denied:
        verified_events([event], WEEK, 'north')
    assert denied.value.code == 'REPORT_EVENT_SCOPE_MISMATCH'
    with pytest.raises(ToolError) as out_of_period:
        verified_events([{**event, 'event_date': '2026-07-06'}], WEEK, 'south')
    assert out_of_period.value.code == 'REPORT_EVENT_SCOPE_MISMATCH'


@pytest.mark.parametrize('decision', ['approve', 'reject'])
def test_query_pauses_before_executing_and_resumes_saved_sql(monkeypatch, tmp_path, decision):
    principal = PrincipalContext(actor_id='uc11', role='regional_manager', scopes=['data:read', 'business:read'],
                                 assigned_region='NAM')
    run = {'id': 'uc11', 'cancel_requested_at': None, 'uc01': {'uc11': {'principal': principal.model_dump()}}}
    worker = SimpleNamespace(db=SimpleNamespace(connect=lambda: nullcontext(None)), settings={},
                             _owned=lambda conn, job: run)
    saved = {}
    executed = []

    class Approvals:
        store = QueryStore(tmp_path)

        def __init__(self, *args, **kwargs):
            pass

        def resume_sql(self, rid, requester, *, fingerprint):
            assert requester == principal
            if not saved.get('decision'):
                return None
            assert fingerprint == saved['fingerprint']
            if saved['decision'] == 'reject':
                raise ToolError('QUERY_REJECTED')
            return saved['source']

        def authorize(self, query, rid, requester, estimate, source):
            assert requester == principal
            if not saved.get('decision'):
                saved.update(source=source, fingerprint=query.fingerprint)
                raise ApprovalPaused()
            assert saved['source'] == source and saved['fingerprint'] == query.fingerprint
            return 'authorized'

        def completed(self, rid, query, result):
            assert result.success

    class Executor:
        def run(self, query, rid, *, masked_columns, authorization):
            if authorization is None:
                return ExecutionResult(error_code='APPROVAL_REQUIRED')
            executed.append(query.source_sql)
            return ExecutionResult(success=True, data=[{'gmv': 100}])

        def explain(self, query, rid):
            return {}

    monkeypatch.setattr(execution, 'ApprovalService', Approvals)
    monkeypatch.setattr(execution, 'event', lambda *args, **kwargs: None)
    monkeypatch.setattr(execution, 'save_state', lambda *args: None)
    monkeypatch.setattr(execution, 'check_owner', lambda *args: None)
    monkeypatch.setattr(execution.checkpoints, 'put', lambda conn, rid, step, rows: rows)
    monkeypatch.setattr(execution.checkpoints, 'get', lambda conn, rows: rows)
    agent = SimpleNamespace(validator=ValidateSQLTool(), schema_tool=SimpleNamespace(run=lambda: SCHEMA),
                            executor=Executor())
    sql = kpi_sql(WEEK, 'south', 'week')
    with pytest.raises(ApprovalPaused):
        execution.ReportQueries(worker, {}, run, principal, agent)('kpi.current', sql)
    assert not executed
    saved['decision'] = decision
    queries = execution.ReportQueries(worker, {}, run, principal, agent)
    with pytest.raises(ToolError) as changed:
        queries('kpi.current', sql.replace('2026-07-06', '2026-07-05'))
    assert changed.value.code == 'REPORT_QUERY_CHANGED'
    if decision == 'reject':
        with pytest.raises(ToolError) as rejected:
            queries('kpi.current', sql)
        assert rejected.value.code == 'QUERY_REJECTED'
        assert not executed
    else:
        assert queries('kpi.current', sql) == [{'gmv': 100}]
        assert queries('kpi.current', sql) == [{'gmv': 100}]
        assert executed == [sql]



def test_revoked_report_does_not_break_chat_in_same_session(monkeypatch):
    now = datetime.now(timezone.utc)
    session = dict(id='session', user_id='requester', title='Mixed session', created_at=now, updated_at=now)
    chat = dict(id='chat', mode='chat', session_id='session', status='succeeded', question='Hello',
                created_at=now, cancel_requested_at=None, error_safe=None, answer=None, uc01={})
    report = dict(chat, id='report', mode='business_report', uc01={
        'options': {'requested_scope': 'south'},
        'uc11': {'principal': {}, 'result_ref': {'thread_id': 'report'}},
    })
    messages = [dict(id=rid, run_id=rid, role='user', content_safe=rid, created_at=now)
                for rid in ('chat', 'report')]
    user = dict(id='requester', role='regional_manager', region_scope='BAC', scopes=['data:read'])
    def execute(sql, params):
        if 'FROM runs' in sql:
            return SimpleNamespace(fetchall=lambda: [chat, report])
        if 'FROM messages' in sql:
            return SimpleNamespace(fetchall=lambda: messages)
        assert 'FROM demo_users' in sql
        return SimpleNamespace(fetchone=lambda: user)
    repo = repositories.Repository(SimpleNamespace(connect=lambda: nullcontext(SimpleNamespace(execute=execute))))
    monkeypatch.setattr(repo, 'owned_session', lambda *_: session)
    monkeypatch.setattr(repositories, 'hydrate_run', lambda conn, row: row)
    with pytest.raises(ApiError) as denied:
        repo.authorized_run_view(SimpleNamespace(execute=execute), report, 'requester', 'test')
    assert denied.value.status == 403
    view = repo.session('requester', 'session', 'test')
    assert [run['run_id'] for run in view['runs']] == ['chat']
    assert [message['run_id'] for message in view['messages']] == ['chat']


@pytest.mark.parametrize('mode', ['chat', 'root_cause', 'business_report'])
def test_worker_routes_each_mode_independently(monkeypatch, mode):
    db = SimpleNamespace(connect=lambda: nullcontext(SimpleNamespace(execute=Mock())))
    answer = AssistantMessage(kind='greeting', answer_text='Hello')
    agent = SimpleNamespace(run=Mock(return_value=(answer, ExecutionResult(), None)))
    worker = Worker(db, {}, agent_factory=lambda: agent)
    run = dict(id='run', mode=mode, requested_by='requester', question='Hello',
               cancel_requested_at=None, uc01={})
    monkeypatch.setattr(worker, 'claim', lambda: {'id': 'job', 'run_id': 'run', 'operation': 'resume'})
    monkeypatch.setattr(worker, '_owned', lambda *_: run)
    monkeypatch.setattr(worker, '_open_mcp_session', lambda _: None)
    monkeypatch.setattr(worker, 'finish', Mock())
    monkeypatch.setattr(worker, '_run_root_cause', Mock())
    monkeypatch.setattr(execution, 'execute_report', Mock())
    monkeypatch.setattr('analytics_backend.worker.IdentityService.user',
                        lambda *_: dict(id='requester', role='marketing_analyst', scopes=['data:read']))
    monkeypatch.setattr('analytics_backend.worker.event', Mock())
    assert worker.run_once()
    assert agent.run.call_count == worker.finish.call_count == int(mode == 'chat')
    assert worker._run_root_cause.call_count == int(mode == 'root_cause')
    assert execution.execute_report.call_count == int(mode == 'business_report')
