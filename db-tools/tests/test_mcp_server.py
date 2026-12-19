import json

import pytest

from analytics_db_tools.contracts import ColumnInfo, PrincipalContext, SchemaInfo, TableInfo, ToolError
from analytics_db_tools.mcp_errors import PUBLISHED_CODES, public_code
from analytics_db_tools.mcp_server import SERVER_NAME, create_server
from analytics_db_tools.mcp_tools import SchemaTools
from analytics_db_tools.policy import load_policy


@pytest.fixture
def anyio_backend():
    return 'asyncio'


class FakeSchemaTool:
    def __init__(self, policy, error=None):
        self.policy = policy
        self.error = error
        self.calls = 0

    def run(self, table_names=None, schema_name='public'):
        self.calls += 1
        if self.error:
            raise ToolError(self.error)
        tables = [_table('orders'), _table('customers')]
        if table_names is not None:
            tables = [table for table in tables if table.table_name in table_names]
        return SchemaInfo(tables=tables)


def _table(name):
    return TableInfo(
        table_name=name, comment=f'{name} table',
        columns=[ColumnInfo(name='id', data_type='text', postgres_type='text', nullable=False,
                            ordinal_position=1, comment=None)],
        primary_key=['id'], foreign_keys=[],
    )


def make_tools(error=None):
    policy = load_policy()
    fake = FakeSchemaTool(policy, error=error)
    tools = SchemaTools.__new__(SchemaTools)
    tools.policy = policy
    tools.schema_tool = fake
    return tools, fake


def make_server(role='marketing_analyst', scopes=('data:read',), error=None):
    tools, fake = make_tools(error)
    principal = PrincipalContext(actor_id='test', role=role, scopes=list(scopes))
    return create_server(tools, lambda: principal), fake


def part(result):
    """Handlers return CallToolResult on error; FastMCP wraps success output in a list."""
    return result if hasattr(result, 'isError') else (result[0] if isinstance(result, tuple) else result)


def text_of(result):
    content = result.content if hasattr(result, 'content') else part(result)
    return content[0].text


def payload_of(result):
    return json.loads(text_of(result))


@pytest.mark.anyio
async def test_server_name():
    server, _ = make_server()
    assert server.name == SERVER_NAME


@pytest.mark.anyio
async def test_published_tools_are_registered():
    server, _ = make_server()
    tools = await server.list_tools()
    assert {tool.name for tool in tools} == {'list_tables', 'describe_table'}


@pytest.mark.anyio
async def test_ping_is_gone():
    server, _ = make_server()
    assert 'ping' not in {tool.name for tool in await server.list_tools()}


@pytest.mark.anyio
async def test_describe_table_exposes_required_string_argument():
    server, _ = make_server()
    schemas = {tool.name: tool.inputSchema for tool in await server.list_tools()}
    schema = schemas['describe_table']
    assert schema['properties']['table_name']['type'] == 'string'
    assert schema['required'] == ['table_name']
    assert schemas['list_tables'].get('properties', {}) == {}


@pytest.mark.anyio
async def test_list_tables_through_protocol():
    server, fake = make_server()
    payload = payload_of(await server.call_tool('list_tables', {}))
    assert [table['table_name'] for table in payload['tables']] == ['customers', 'orders']
    assert fake.calls == 1


@pytest.mark.anyio
async def test_describe_table_through_protocol():
    server, _ = make_server()
    payload = payload_of(await server.call_tool('describe_table', {'table_name': 'orders'}))
    assert payload['table_name'] == 'orders'
    assert payload['primary_key'] == ['id']


@pytest.mark.anyio
async def test_metadata_allowed_with_schema_read_only():
    # schema:read alone is enough for metadata tools (interface Â§6.1).
    server, _ = make_server(role='data_admin', scopes=('schema:read',))
    assert len(payload_of(await server.call_tool('list_tables', {}))['tables']) == 2


@pytest.mark.anyio
async def test_unknown_table_is_reported():
    server, _ = make_server()
    result = await server.call_tool('describe_table', {'table_name': 'no_such_table'})
    assert part(result).isError is True
    assert json.loads(text_of(result))['error_code'] == 'UNKNOWN_TABLE'


@pytest.mark.parametrize('arguments', [{}, {'table_name': 123}, {'table_name': ''}])
@pytest.mark.anyio
async def test_invalid_parameters_do_not_kill_the_server(arguments):
    server, _ = make_server()
    try:
        result = await server.call_tool('describe_table', arguments)
    except Exception:
        # FastMCP rejects a schema violation before the handler runs; that is
        # still a client error, and the server must survive it.
        pass
    else:
        assert part(result).isError is True
    assert payload_of(await server.call_tool('list_tables', {}))['tables']


@pytest.mark.anyio
async def test_scope_denied_when_role_has_no_mapping():
    server, fake = make_server(role='unknown_role', scopes=())
    result = await server.call_tool('list_tables', {})
    assert part(result).isError is True
    assert json.loads(text_of(result))['error_code'] == 'SCOPE_DENIED'
    assert fake.calls == 0


@pytest.mark.anyio
async def test_internal_error_is_mapped_not_leaked():
    server, _ = make_server(error='SCHEMA_NOT_FOUND')
    result = await server.call_tool('list_tables', {})
    assert json.loads(text_of(result))['error_code'] == 'UNKNOWN_TABLE'
    assert 'schema' not in text_of(result).lower()


@pytest.mark.anyio
async def test_unexpected_exception_becomes_generic_code():
    tools, fake = make_tools()
    fake.run = lambda *a, **k: (_ for _ in ()).throw(RuntimeError('password=hunter2 host=secret'))
    principal = PrincipalContext(actor_id='test', role='marketing_analyst', scopes=['data:read'])
    server = create_server(tools, lambda: principal)
    result = await server.call_tool('list_tables', {})
    body = text_of(result)
    assert json.loads(body)['error_code'] == 'QUERY_ERROR'
    assert 'hunter2' not in body and 'host=' not in body


def test_every_published_code_is_closed_list():
    assert public_code('SCHEMA_NOT_FOUND') == 'UNKNOWN_TABLE'
    assert public_code('SOMETHING_NEW') == 'QUERY_ERROR'
    assert public_code('SCOPE_DENIED') in PUBLISHED_CODES


@pytest.mark.parametrize('code', ['APPROVAL_REQUIRED', 'CARTESIAN_JOIN_BLOCKED', 'EXPLAIN_FAILED'])
def test_cost_gate_codes_reach_the_client_unchanged(code):
    # UC-07's cost gate returns these from ExecuteSQLTool; mapping them to
    # QUERY_ERROR would hide the fact that a human must approve the query.
    assert public_code(code) == code
    assert code in PUBLISHED_CODES


def test_published_codes_match_the_executor_and_explain_modules():
    from analytics_db_tools.explain_tool import cost_action
    blocked = cost_action({'has_cartesian_join': True, 'total_cost': 0, 'max_scan_rows': 0}, 1, 1)
    assert blocked == 'block'
    assert 'CARTESIAN_JOIN_BLOCKED' in PUBLISHED_CODES


class StubQueryTools:
    """Stands in for QueryTools so the protocol tests need no database."""

    def __init__(self, body=None, code=None):
        self.body, self.code = body, code

    def run_query(self, principal, sql, max_rows=1000, approval=None):
        if self.code:
            raise ToolError(self.code)
        return {'success': True, 'data': [{'n': 1}], 'columns': [{'name': 'n', 'type': '23'}],
                'row_count': 1, 'execution_time_ms': 1.0, 'truncated': False,
                'masked_columns': [], 'error_code': None, 'error_message': None,
                'echo': {'sql': sql, 'max_rows': max_rows, 'approval': approval}}

    def explain_query(self, principal, sql):
        return {'valid': True, 'estimated_rows': 1, 'total_cost': 1.0, 'plan_summary': 'x'}


def make_full_server(role='marketing_analyst', scopes=('data:read',), **kwargs):
    tools, _ = make_tools()
    principal = PrincipalContext(actor_id='test', role=role, scopes=list(scopes))
    return create_server(tools, lambda: principal, StubQueryTools(**kwargs))


@pytest.mark.anyio
async def test_all_five_tools_register_when_query_tools_present():
    server = make_full_server()
    names = {tool.name for tool in await server.list_tools()}
    assert names == {'list_tables', 'describe_table', 'run_query', 'explain_query', 'sample_rows'}


@pytest.mark.anyio
async def test_run_query_defaults_and_caps_max_rows():
    server = make_full_server()
    schemas = {tool.name: tool.inputSchema for tool in await server.list_tools()}
    prop = schemas['run_query']['properties']['max_rows']
    assert prop['default'] == 1000
    assert prop['minimum'] == 1
    assert prop['maximum'] == 1000


@pytest.mark.anyio
async def test_run_query_through_protocol():
    server = make_full_server()
    body = payload_of(await server.call_tool('run_query', {'sql': 'SELECT 1', 'max_rows': 5}))
    assert body['echo'] == {'sql': 'SELECT 1', 'max_rows': 5, 'approval': None}
    assert body['success'] is True


@pytest.mark.anyio
async def test_run_query_error_is_published_not_raised():
    server = make_full_server(code='NON_READ_ONLY')
    result = await server.call_tool('run_query', {'sql': 'DELETE FROM orders'})
    assert part(result).isError is True
    assert json.loads(text_of(result))['error_code'] == 'NON_READ_ONLY'


@pytest.mark.anyio
async def test_missing_sql_argument_is_rejected():
    server = make_full_server()
    try:
        result = await server.call_tool('run_query', {})
    except Exception:
        return  # FastMCP schema validation; still a client error.
    assert part(result).isError is True


class RecordingAudit:
    """Captures the tool name and outcome instead of writing to a database."""

    def __init__(self, fail=False):
        self.calls = []
        self.fail = fail

    def record(self, tool, principal=None, sql=None):
        from contextlib import contextmanager
        audit = self

        @contextmanager
        def ctx():
            entry = {'error_code': None}
            try:
                yield entry
            except Exception as exc:
                from analytics_db_tools.mcp_audit import AuditUnavailable
                if isinstance(exc, AuditUnavailable):
                    raise
                entry['error_code'] = getattr(exc, 'code', None) or 'QUERY_ERROR'
                raise
            finally:
                audit.calls.append({'tool': tool, 'sql': sql, 'entry': dict(entry)})
                if audit.fail:
                    from analytics_db_tools.mcp_audit import AuditUnavailable
                    raise AuditUnavailable('AUDIT_UNAVAILABLE')

        return ctx()


@pytest.mark.anyio
async def test_every_tool_call_is_audited():
    tools, _ = make_tools()
    principal = PrincipalContext(actor_id='test', role='marketing_analyst', scopes=['data:read'])
    audit = RecordingAudit()
    server = create_server(tools, lambda: principal, StubQueryTools(), audit)

    await server.call_tool('list_tables', {})
    await server.call_tool('describe_table', {'table_name': 'orders'})
    await server.call_tool('run_query', {'sql': 'SELECT 1'})
    await server.call_tool('explain_query', {'sql': 'SELECT 1'})

    assert [call['tool'] for call in audit.calls] == [
        'list_tables', 'describe_table', 'run_query', 'explain_query']


@pytest.mark.anyio
async def test_rejected_call_is_still_audited():
    tools, _ = make_tools()
    principal = PrincipalContext(actor_id='test', role='marketing_analyst', scopes=['data:read'])
    audit = RecordingAudit()
    server = create_server(tools, lambda: principal, StubQueryTools(code='NON_READ_ONLY'), audit)

    result = await server.call_tool('run_query', {'sql': 'DELETE FROM orders'})
    assert part(result).isError is True
    assert len(audit.calls) == 1
    assert audit.calls[0]['entry']['error_code'] == 'NON_READ_ONLY'


@pytest.mark.anyio
async def test_invalid_input_and_identity_failure_each_write_one_safe_event():
    tools, _ = make_tools()
    audit = RecordingAudit()
    principal = PrincipalContext(actor_id='test', role='marketing_analyst', scopes=['data:read'])
    server = create_server(tools, lambda: principal, StubQueryTools(), audit)
    result = await server.call_tool('run_query', {'sql': 'private text', 'max_rows': True})
    assert payload_of(result) == {'error_code': 'INVALID_PARAMS'}
    assert len(audit.calls) == 1 and audit.calls[0]['sql'] is None
    assert audit.calls[0]['entry']['error_code'] == 'INVALID_PARAMS'

    def denied():
        raise ToolError('SCOPE_DENIED')

    server = create_server(tools, denied, resources=StubResources(), audit=audit)
    contents = await server.read_resource('dictionary://tables')
    assert json.loads(contents[0].content) == {'error_code': 'SCOPE_DENIED'}
    assert len(audit.calls) == 2
    assert audit.calls[-1]['entry']['error_code'] == 'SCOPE_DENIED'


@pytest.mark.anyio
async def test_audit_failure_fails_closed():
    tools, _ = make_tools()
    principal = PrincipalContext(actor_id='test', role='marketing_analyst', scopes=['data:read'])
    server = create_server(tools, lambda: principal, StubQueryTools(), RecordingAudit(fail=True))

    result = await server.call_tool('list_tables', {})
    assert part(result).isError is True
    assert json.loads(text_of(result))['error_code'] == 'AUDIT_UNAVAILABLE'


class StubResources:
    def __init__(self, code=None):
        self.code = code

    def dictionary(self, principal):
        if self.code:
            raise ToolError(self.code)
        return {'source': 'catalog', 'tables': [{'table_name': 'orders', 'columns': []}]}

    def metrics(self, principal):
        return {'source': 'semantic_layer', 'metrics': []}


@pytest.mark.anyio
async def test_resources_are_published_with_published_uris():
    tools, _ = make_tools()
    principal = PrincipalContext(actor_id='test', role='marketing_analyst', scopes=['data:read'])
    server = create_server(tools, lambda: principal, resources=StubResources())

    uris = {str(item.uri) for item in await server.list_resources()}
    assert uris == {'dictionary://tables', 'metrics://definitions'}


@pytest.mark.anyio
async def test_dictionary_resource_reads():
    tools, _ = make_tools()
    principal = PrincipalContext(actor_id='test', role='marketing_analyst', scopes=['data:read'])
    server = create_server(tools, lambda: principal, resources=StubResources())

    contents = await server.read_resource('dictionary://tables')
    body = json.loads(contents[0].content)
    assert body['source'] == 'catalog'


@pytest.mark.anyio
async def test_resource_failure_returns_safe_body_not_an_exception():
    tools, _ = make_tools()
    principal = PrincipalContext(actor_id='test', role='marketing_analyst', scopes=['data:read'])
    server = create_server(tools, lambda: principal, resources=StubResources(code='SCHEMA_NOT_FOUND'))

    contents = await server.read_resource('dictionary://tables')
    assert json.loads(contents[0].content)['error_code'] == 'UNKNOWN_TABLE'
