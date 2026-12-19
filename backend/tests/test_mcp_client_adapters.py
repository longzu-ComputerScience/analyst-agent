import json
from types import SimpleNamespace

import pytest

from analytics_backend.mcp_client.executor_adapter import McpExecutorTool
from analytics_backend.mcp_client.schema_adapter import McpSchemaTool
from analytics_db_tools.contracts import (
    ColumnInfo, ExecutionResult, PrincipalContext, SchemaInfo, TableInfo, ToolError, ValidatedQuery,
)
from analytics_db_tools.validator_tool import ValidateSQLTool


def ok(payload):
    return SimpleNamespace(isError=False,
                           content=[SimpleNamespace(text=json.dumps(payload))])


def err(code):
    return SimpleNamespace(isError=True,
                           content=[SimpleNamespace(text=json.dumps({'error_code': code}))])


def table(name, columns=('id',), catalog=None, complete=False):
    return {'table_name': name, 'comment': f'{name} comment',
            'columns': [{'name': c, 'data_type': 'text', 'postgres_type': 'text',
                         'nullable': False, 'ordinal_position': i + 1, 'comment': None,
                         'sensitivity': None, 'policy_tags': []}
                        for i, c in enumerate(columns)],
            'primary_key': [columns[0]], 'foreign_keys': [],
            'value_catalog': catalog or [], 'value_catalog_complete': complete}


class FakeSession:
    """Answers list_tables and describe_table from a fixed catalogue."""

    def __init__(self, tables=None, fail=None):
        self.tables = {t['table_name']: t for t in (tables or [table('orders'), table('regions')])}
        self.fail = fail
        self.calls = []

    def call(self, name, arguments):
        self.calls.append((name, arguments))
        if self.fail:
            raise self.fail
        if name == 'list_tables':
            return ok({'tables': [{'table_name': n} for n in self.tables]})
        if name == 'describe_table':
            wanted = arguments['table_name']
            if wanted not in self.tables:
                return err('UNKNOWN_TABLE')
            return ok(self.tables[wanted])
        raise AssertionError(f'unexpected tool {name}')


def test_schema_is_assembled_from_the_server():
    session = FakeSession()
    schema = McpSchemaTool(session).run()
    assert [t.table_name for t in schema.tables] == ['orders', 'regions']
    assert [name for name, _ in session.calls] == ['list_tables', 'describe_table', 'describe_table']


def test_value_catalog_survives_the_round_trip():
    rows = [{'region_id': 'BAC', 'region_name': 'Bắc'}]
    session = FakeSession([table('regions', ('region_id', 'region_name'), rows, True)])
    described = McpSchemaTool(session).run().tables[0]
    assert described.value_catalog == rows
    assert described.value_catalog_complete is True


def test_second_read_is_cached():
    session = FakeSession()
    tool = McpSchemaTool(session, ttl_seconds=300)
    tool.run()
    before = len(session.calls)
    tool.run()
    assert len(session.calls) == before


def test_cache_expires():
    clock = [100.0]
    session = FakeSession()
    tool = McpSchemaTool(session, ttl_seconds=300, clock=lambda: clock[0])
    tool.run()
    before = len(session.calls)
    clock[0] += 301
    tool.run()
    assert len(session.calls) > before


def test_each_instance_starts_without_a_cache():
    first, second = FakeSession(), FakeSession()
    McpSchemaTool(first).run()
    McpSchemaTool(second).run()
    # A per-run adapter must not inherit another run's schema.
    assert len(first.calls) == 3
    assert len(second.calls) == 3


def test_single_table_read_is_filtered_not_refetched():
    session = FakeSession()
    tool = McpSchemaTool(session)
    tool.run()
    before = len(session.calls)
    schema = tool.run(table_names=['regions'])
    assert [t.table_name for t in schema.tables] == ['regions']
    assert len(session.calls) == before


def test_unknown_table_raises_like_the_direct_tool():
    tool = McpSchemaTool(FakeSession())
    with pytest.raises(ToolError) as exc:
        tool.run(table_names=['nope'])
    assert exc.value.code == 'SCHEMA_NOT_FOUND'


def test_non_public_schema_is_rejected_without_a_call():
    session = FakeSession()
    with pytest.raises(ToolError) as exc:
        McpSchemaTool(session).run(schema_name='other')
    assert exc.value.code == 'SCHEMA_NOT_FOUND'
    assert session.calls == []


def test_transport_failure_is_reported_not_raised_raw():
    with pytest.raises(ToolError) as exc:
        McpSchemaTool(FakeSession(fail=RuntimeError('pipe closed'))).run()
    assert exc.value.code == 'DB_CONNECTION_ERROR'


QUERY = ValidatedQuery.issue('SELECT 1', 'req-1')


def test_run_returns_the_execution_result():
    class Session:
        def call(self, name, arguments):
            assert name == 'run_query'
            assert arguments == {'sql': 'SELECT 1', 'max_rows': 1000}
            return ok({'success': True, 'data': [{'n': 1}], 'columns': [{'name': 'n', 'type': '23'}],
                       'row_count': 1, 'execution_time_ms': 1.0, 'truncated': False,
                       'masked_columns': [], 'error_code': None, 'error_message': None})

    result = McpExecutorTool(Session()).run(QUERY, 'req-1')
    assert isinstance(result, ExecutionResult)
    assert result.success is True and result.data == [{'n': 1}]


def test_only_sql_crosses_the_boundary():
    seen = {}

    class Session:
        def call(self, name, arguments):
            seen.update(arguments)
            return ok({'success': False, 'error_code': 'QUERY_ERROR'})

    McpExecutorTool(Session()).run(QUERY, 'req-1')
    # The signature cannot be verified in another process, so it must not be sent.
    assert set(seen) == {'sql', 'max_rows'}
    assert 'signature' not in json.dumps(seen)


def test_approval_is_sent_only_with_a_run_id():
    seen = {}

    class Session:
        def call(self, name, arguments):
            seen.update(arguments)
            return ok({'success': True, 'data': [], 'columns': [], 'row_count': 0,
                       'execution_time_ms': 0, 'truncated': False, 'masked_columns': [],
                       'error_code': None, 'error_message': None})

    authorization = object()
    McpExecutorTool(Session(), run_id='run-9').run(QUERY, 'req-1', authorization=authorization)
    assert seen['approval'] == {'run_id': 'run-9'}

    seen.clear()
    McpExecutorTool(Session()).run(QUERY, 'req-1', authorization=authorization)
    assert 'approval' not in seen


def test_server_revalidates_original_projection_before_masking():
    source = 'SELECT employee_email FROM employees'
    schema = SchemaInfo(tables=[TableInfo(table_name='employees', columns=[
        ColumnInfo(name='employee_email', data_type='text')])])
    hr = PrincipalContext(actor_id='test-hr', role='hr_staff', scopes=['hr:read', 'hr:contact:read'])
    validator = ValidateSQLTool()
    query = validator.run(source, schema, hr, 'req-1').validated_query
    assert query and 'SPLIT_PART' in query.sql.upper()

    class Session:
        def call(self, name, arguments):
            checked = validator.run(arguments['sql'], schema, hr, 'server-request')
            assert checked.is_valid and checked.validated_query.sql == query.sql
            if name == 'explain_query':
                return ok({'valid': True, 'estimated_rows': 1, 'total_cost': 3,
                           'plan_summary': 'max_scan_rows=41 max_join_rows=0 cartesian_join=false'})
            return ok({'success': True, 'masked_columns': checked.masked_columns})

    tool = McpExecutorTool(Session())
    assert tool.explain(query, 'req-1')['max_scan_rows'] == 41
    assert tool.run(query, 'req-1').masked_columns == ['employees.employee_email']
    assert 'source_sql' not in query.model_dump()
    assert not query.model_copy(update={'source_sql': 'SELECT 2'}).verify('req-1')


def test_gate_rejection_comes_back_in_the_body():
    class Session:
        def call(self, name, arguments):
            return ok({'success': False, 'data': None, 'columns': [], 'row_count': 0,
                       'execution_time_ms': 0, 'truncated': False, 'masked_columns': [],
                       'error_code': 'APPROVAL_REQUIRED', 'error_message': 'APPROVAL_REQUIRED'})

    result = McpExecutorTool(Session()).run(QUERY, 'req-1')
    assert result.success is False
    assert result.error_code == 'APPROVAL_REQUIRED'


def test_missing_required_mask_discards_the_result():
    class Session:
        def call(self, name, arguments):
            return ok({'success': True, 'data': [{'value': 'canary'}], 'masked_columns': []})

    result = McpExecutorTool(Session()).run(QUERY, 'req-1', masked_columns=['employees.employee_email'])
    assert result.error_code == 'PII_OUTPUT_BLOCKED' and result.data == []


def test_error_result_becomes_a_code():
    class Session:
        def call(self, name, arguments):
            return err('NON_READ_ONLY')

    result = McpExecutorTool(Session()).run(QUERY, 'req-1')
    assert result.success is False and result.error_code == 'NON_READ_ONLY'


def test_unvalidated_query_never_reaches_the_server():
    calls = []

    class Session:
        def call(self, name, arguments):
            calls.append(name)
            return ok({})

    result = McpExecutorTool(Session()).run('SELECT 1', 'req-1')
    assert result.error_code == 'PERMISSION_DENIED'
    assert calls == []


def test_explain_reads_the_summary_back():
    class Session:
        def call(self, name, arguments):
            assert name == 'explain_query'
            return ok({'valid': True, 'estimated_rows': 7, 'total_cost': 12.5,
                       'plan_summary': 'max_scan_rows=7 max_join_rows=0 cartesian_join=true'})

    estimate = McpExecutorTool(Session()).explain(QUERY, 'req-1')
    assert estimate == {'total_cost': 12.5, 'estimated_rows': 7, 'max_scan_rows': 7, 'max_join_rows': 0, 'has_cartesian_join': True}


def test_explain_failure_raises_a_tool_error():
    class Session:
        def call(self, name, arguments):
            return err('DANGEROUS_FUNCTION')

    with pytest.raises(ToolError) as exc:
        McpExecutorTool(Session()).explain(QUERY, 'req-1')
    assert exc.value.code == 'DANGEROUS_FUNCTION'


def test_cancel_is_traced_not_silent(caplog):
    import logging
    with caplog.at_level(logging.INFO, logger='analytics.trace'):
        McpExecutorTool(object()).cancel()
    assert 'cancel_not_supported' in caplog.text
