import pytest

from analytics_db_tools.contracts import (
    ColumnInfo, ExecutionResult, PrincipalContext, SchemaInfo, TableInfo, ToolError,
)
from analytics_db_tools.mcp_tools import QueryTools


@pytest.fixture
def anyio_backend():
    return 'asyncio'


class FakeSchemaTool:
    def __init__(self, policy):
        self.policy = policy
        self.calls = 0

    def run(self, table_names=None, schema_name='public'):
        self.calls += 1
        return SchemaInfo(tables=[TableInfo(
            table_name='orders', comment='orders',
            columns=[ColumnInfo(name='order_id', data_type='text', postgres_type='text',
                                nullable=False, ordinal_position=1, comment=None),
                     ColumnInfo(name='region_id', data_type='text', postgres_type='text',
                                nullable=True, ordinal_position=2, comment=None)],
            primary_key=['order_id'], foreign_keys=[])])


class FakeValidator:
    def __init__(self, valid=True, code=None, masked=()):
        self.valid, self.code, self.masked = valid, code, list(masked)
        self.calls = []

    def run(self, sql, schema, principal, request_id, max_rows=1000):
        self.calls.append({'sql': sql, 'request_id': request_id, 'max_rows': max_rows})

        class Result:
            is_valid = self.valid
            validated_query = type('Q', (), {'sql': sql})()
            masked_columns = self.masked
            errors = [type('E', (), {'code': self.code})()] if self.code else []

        return Result()


class FakeExecutor:
    def __init__(self, result=None):
        self.result = result
        self.calls = []

    def run(self, validated_query, request_id, masked_columns=None, authorization=None):
        self.calls.append({'sql': validated_query.sql, 'request_id': request_id,
                           'masked': masked_columns, 'authorization': authorization})
        if self.result is not None:
            return self.result
        # Mirror ExecuteSQLTool: the caller's masked_columns come back unchanged.
        return ExecutionResult(success=True, data=[{'n': 1}],
                               columns=[{'name': 'n', 'type': '23'}], row_count=1,
                               masked_columns=masked_columns or [])


def make_tools(policy, valid=True, code=None, executor_result=None, masked=()):
    validator = FakeValidator(valid=valid, code=code, masked=masked)
    executor = FakeExecutor(executor_result)
    tools = QueryTools.__new__(QueryTools)
    tools.database = object()
    tools.policy = policy
    tools.schema_tool = FakeSchemaTool(policy)
    tools.validator = validator
    tools.executor = executor
    tools._request_id = iter(['req-1', 'req-2', 'req-3']).__next__
    return tools, validator, executor


@pytest.fixture
def policy():
    from analytics_db_tools.policy import load_policy
    return load_policy()


def principal(role='marketing_analyst', scopes=('data:read',)):
    return PrincipalContext(actor_id='t', role=role, scopes=list(scopes))


def test_run_query_passes_max_rows_to_the_validator(policy):
    tools, validator, _ = make_tools(policy)
    tools.run_query(principal(), 'SELECT COUNT(*) FROM orders', max_rows=10)
    # Without this the executor would silently fetch 1000 rows.
    assert validator.calls[0]['max_rows'] == 10


def test_run_query_generates_a_fresh_request_id(policy):
    tools, validator, executor = make_tools(policy)
    tools.run_query(principal(), 'SELECT 1')
    tools.run_query(principal(), 'SELECT 2')
    assert validator.calls[0]['request_id'] != validator.calls[1]['request_id']
    assert executor.calls[0]['request_id'] == validator.calls[0]['request_id']


@pytest.mark.parametrize('max_rows', [0, 1001, -5, True, '10', None])
def test_run_query_rejects_out_of_range_max_rows(policy, max_rows):
    tools, validator, _ = make_tools(policy)
    with pytest.raises(ToolError) as exc:
        tools.run_query(principal(), 'SELECT 1', max_rows=max_rows)
    assert exc.value.code == 'INVALID_PARAMS'
    assert validator.calls == []


def test_run_query_denied_before_any_database_work(policy):
    tools, validator, _ = make_tools(policy)
    with pytest.raises(ToolError) as exc:
        tools.run_query(PrincipalContext(actor_id='t', role='data_admin', scopes=['schema:read']), 'SELECT 1')
    assert exc.value.code == 'SCOPE_DENIED'
    assert validator.calls == []
    assert tools.schema_tool.calls == 0


def test_run_query_surfaces_validation_code(policy):
    tools, _, executor = make_tools(policy, valid=False, code='NON_READ_ONLY')
    with pytest.raises(ToolError) as exc:
        tools.run_query(principal(), 'DELETE FROM orders')
    assert exc.value.code == 'NON_READ_ONLY'
    assert executor.calls == []


@pytest.mark.parametrize('sql', ['', '   ', None, 123])
def test_run_query_rejects_empty_or_non_string_sql(policy, sql):
    tools, validator, _ = make_tools(policy)
    with pytest.raises(ToolError) as exc:
        tools.run_query(principal(), sql)
    assert exc.value.code == 'INVALID_PARAMS'
    assert validator.calls == []


def test_run_query_success_shape(policy):
    tools, _, _ = make_tools(policy, masked=['customers.customer_phone'])
    body = tools.run_query(principal(), 'SELECT COUNT(*) FROM orders')
    assert body['success'] is True
    assert body['data'] == [{'n': 1}]
    assert body['error_code'] is None
    assert body['error_message'] is None
    assert body['masked_columns'] == ['customers.customer_phone']


@pytest.mark.parametrize('code', ['APPROVAL_REQUIRED', 'CARTESIAN_JOIN_BLOCKED', 'QUERY_TIMEOUT'])
def test_run_query_gate_rejection_returns_body_not_error(policy, code):
    # Contract 3.4: executor rejections keep data=null inside a normal result.
    result = ExecutionResult(success=False, error_code=code)
    tools, _, _ = make_tools(policy, executor_result=result)
    body = tools.run_query(principal(), 'SELECT 1')
    assert body['success'] is False
    assert body['data'] is None
    assert body['error_code'] == code
    assert body['error_message'] == code


def test_run_query_schema_failure_is_not_leaked(policy):
    tools, validator, _ = make_tools(policy)
    tools.schema_tool.run = lambda *a, **k: (_ for _ in ()).throw(ToolError('SCHEMA_NOT_FOUND'))
    with pytest.raises(ToolError) as exc:
        tools.run_query(principal(), 'SELECT 1')
    assert exc.value.code == 'UNKNOWN_TABLE'
    assert validator.calls == []


def test_explain_query_requires_data_read(policy):
    tools, _, _ = make_tools(policy)
    with pytest.raises(ToolError) as exc:
        tools.explain_query(PrincipalContext(actor_id='t', role='data_admin', scopes=['schema:read']), 'SELECT 1')
    assert exc.value.code == 'SCOPE_DENIED'


def test_explain_query_shape(policy, monkeypatch):
    tools, _, _ = make_tools(policy)
    import analytics_db_tools.mcp_tools as module

    class FakeExplain:
        def __init__(self, database):
            pass

        def run(self, query, request_id):
            return {'total_cost': 12.5, 'estimated_rows': 3, 'max_scan_rows': 3,
                    'max_join_rows': 0, 'has_cartesian_join': False}

    monkeypatch.setattr(module, 'ExplainQueryTool', FakeExplain)
    body = tools.explain_query(principal(), 'SELECT COUNT(*) FROM orders')
    assert body['valid'] is True
    assert body['total_cost'] == 12.5
    assert body['estimated_rows'] == 3
    assert 'cartesian_join=false' in body['plan_summary']


def test_explain_query_rejects_invalid_sql(policy):
    tools, _, _ = make_tools(policy, valid=False, code='DANGEROUS_FUNCTION')
    with pytest.raises(ToolError) as exc:
        tools.explain_query(principal(), 'SELECT pg_sleep(10)')
    assert exc.value.code == 'DANGEROUS_FUNCTION'


def test_sample_rows_builds_its_own_statement(policy):
    tools, validator, executor = make_tools(policy)
    tools.run_query = tools.run_query  # keep the same object graph
    tools.sample_rows(principal(), 'orders')
    # The statement must come from the allowlist, not from a client string.
    assert validator.calls[0]['sql'].startswith('SELECT order_id, region_id FROM public.orders LIMIT 5')


def test_sample_rows_honours_requested_columns(policy):
    tools, validator, _ = make_tools(policy)
    tools.sample_rows(principal(), 'orders', ['region_id'])
    assert validator.calls[0]['sql'] == 'SELECT region_id FROM public.orders LIMIT 5'


def test_sample_rows_limit_is_fixed(policy):
    from analytics_db_tools.mcp_tools import SAMPLE_LIMIT
    assert SAMPLE_LIMIT == 5


@pytest.mark.parametrize('table', ['no_such_table', 'pg_catalog', '', None, 123])
def test_sample_rows_rejects_tables_outside_the_allowlist(policy, table):
    tools, validator, _ = make_tools(policy)
    with pytest.raises(ToolError) as exc:
        tools.sample_rows(principal(), table)
    assert exc.value.code in {'UNKNOWN_TABLE', 'INVALID_PARAMS'}
    assert validator.calls == []


def test_sample_rows_rejects_unknown_column(policy):
    tools, validator, _ = make_tools(policy)
    with pytest.raises(ToolError) as exc:
        tools.sample_rows(principal(), 'orders', ['no_column'])
    assert exc.value.code == 'UNKNOWN_COLUMN'
    assert validator.calls == []


@pytest.mark.parametrize('columns', [[], ['x'] * 51, ['ok', 1], 'order_id'])
def test_sample_rows_rejects_bad_columns_argument(policy, columns):
    tools, validator, _ = make_tools(policy)
    with pytest.raises(ToolError) as exc:
        tools.sample_rows(principal(), 'orders', columns)
    assert exc.value.code == 'INVALID_PARAMS'
    assert validator.calls == []


def test_sample_rows_requires_data_read(policy):
    tools, validator, _ = make_tools(policy)
    with pytest.raises(ToolError) as exc:
        tools.sample_rows(PrincipalContext(actor_id='t', role='data_admin', scopes=['schema:read']), 'orders')
    assert exc.value.code == 'SCOPE_DENIED'
    assert validator.calls == []


def test_sample_rows_returns_validator_code_for_blocked_column(policy):
    tools, _, _ = make_tools(policy, valid=False, code='SENSITIVE_COLUMN_BLOCKED')
    with pytest.raises(ToolError) as exc:
        tools.sample_rows(principal(), 'orders', ['region_id'])
    assert exc.value.code == 'SENSITIVE_COLUMN_BLOCKED'


def test_sample_rows_shape(policy):
    tools, _, _ = make_tools(policy)
    body = tools.sample_rows(principal(), 'orders')
    assert body['success'] is True
    assert body['truncated'] is False
    assert body['row_count'] <= 5


def test_sample_rows_without_columns_selects_every_column(policy):
    # Documented consequence: a regional_manager on orders trips over customer_id
    # because the implicit column list includes it. The validator decides, not us.
    tools, validator, _ = make_tools(policy, valid=False, code='SENSITIVE_COLUMN_BLOCKED')
    with pytest.raises(ToolError) as exc:
        tools.sample_rows(
            PrincipalContext(actor_id='t', role='regional_manager', scopes=['data:read'],
                             assigned_region='BAC'),
            'orders')
    assert exc.value.code == 'SENSITIVE_COLUMN_BLOCKED'
    assert validator.calls[0]['sql'] == 'SELECT order_id, region_id FROM public.orders LIMIT 5'
