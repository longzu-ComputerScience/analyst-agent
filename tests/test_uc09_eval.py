"""UC-09 eval: the five acceptance cases from the topic specification.

The specification (line 418) names five minimum cases: every published tool
called successfully, an out-of-scope call refused, an external DELETE rejected, a
malformed argument answered clearly, and an external client connecting and running
a valid query. This file covers those and the supporting checks the same section
requires: errors that leak no connection detail, a server that survives bad input,
and one audit record per call.

It is an eval rather than a unit test because the server runs as a child process
reached over stdio, exactly as an outside client would reach it, against the real
database. It costs no model tokens and runs in seconds.

Skipped unless a seeded local database is reachable, because the server needs
both roles and real data. Run:
    pytest tests/test_uc09_eval.py -v
"""
import json
import os

import pytest
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from analytics_backend.config import ROOT

pytestmark = pytest.mark.postgres

DEMO_ENV = 'MCP_DEMO_USER_ID'


def _settings():
    from analytics_db_tools.mcp_config import McpSettings
    try:
        values = McpSettings.read()
        values.required('MCP_READER_PASSWORD')
        values.required('MCP_APP_ACCESS_PASSWORD')
        values.demo_user_id
    except (ValueError, KeyError):
        return None
    return values


SETTINGS = _settings()
requires_db = pytest.mark.skipif(SETTINGS is None, reason='MCP database settings are not configured')


def server_params():
    return StdioServerParameters(
        command=os.sys.executable,
        args=['-m', 'analytics_db_tools.mcp_server'],
        env={**os.environ, 'PROJECT_ROOT': str(ROOT)},
    )


async def call(session, name, arguments):
    result = await session.call_tool(name, arguments)
    body = result.content[0].text if result.content else ''
    return getattr(result, 'isError', False), body


def body_of(text):
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        return {'raw': text}


async def scenario(checks):
    async with stdio_client(server_params()) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            await checks(session)


def run(checks):
    import anyio
    anyio.run(scenario, checks)


@requires_db
def test_eval_1_every_published_tool_can_be_discovered():
    """Spec case 1: an outside client finds exactly the published tools."""
    async def checks(session):
        tools = await session.list_tools()
        names = {tool.name for tool in tools.tools}
        assert names == {'list_tables', 'describe_table', 'run_query', 'explain_query', 'sample_rows'}
        resources = await session.list_resources()
        uris = {str(item.uri) for item in resources.resources}
        assert uris == {'dictionary://tables', 'metrics://definitions'}

    run(checks)


@requires_db
def test_eval_1b_each_tool_answers_a_valid_call():
    async def checks(session):
        is_error, text = await call(session, 'list_tables', {})
        assert not is_error
        assert len(body_of(text)['tables']) == 15

        is_error, text = await call(session, 'describe_table', {'table_name': 'orders'})
        assert not is_error
        assert body_of(text)['table_name'] == 'orders'

        is_error, text = await call(session, 'explain_query', {'sql': 'SELECT region_name FROM regions LIMIT 2'})
        assert not is_error
        assert body_of(text)['valid'] is True

        is_error, text = await call(session, 'sample_rows', {'table_name': 'regions'})
        assert not is_error
        assert body_of(text)['row_count'] <= 5

        is_error, text = await call(session, 'run_query', {'sql': 'SELECT region_name FROM regions LIMIT 2', 'max_rows': 2})
        assert not is_error
        assert body_of(text)['success'] is True

    run(checks)


@requires_db
def test_eval_2_a_call_beyond_scope_is_refused():
    """Spec case 2: a caller without data:read cannot run a query.

    data_admin maps to schema:read only, so it can read metadata and must be
    refused run_query. The refusal has to come from the scope check rather than
    from PostgreSQL, so the code is asserted directly.
    """
    schema_only = _demo_user('data_admin')
    if not schema_only:
        pytest.skip('no data_admin demo user to act as')

    async def checks(session):
        is_error, text = await call(session, 'list_tables', {})
        assert not is_error, 'metadata must stay available to a schema:read caller'

        is_error, text = await call(session, 'run_query', {'sql': 'SELECT region_name FROM regions LIMIT 1'})
        assert is_error, 'run_query must be refused before reaching the database'
        assert body_of(text)['error_code'] == 'SCOPE_DENIED'

    async def scenario_for(checks_fn):
        params = StdioServerParameters(
            command=os.sys.executable,
            args=['-m', 'analytics_db_tools.mcp_server'],
            env={**os.environ, 'PROJECT_ROOT': str(ROOT), DEMO_ENV: str(schema_only)},
        )
        async with stdio_client(params) as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize()
                await checks_fn(session)

    import anyio
    anyio.run(scenario_for, checks)


def _demo_user(role):
    """id of an enabled demo user with the given role, or None."""
    import psycopg
    admin = _admin_dsn(SETTINGS)
    if not admin:
        return None
    with psycopg.connect(admin) as conn:
        row = conn.execute("SELECT id FROM demo_users WHERE role=%s AND enabled LIMIT 1",
                           (role,)).fetchone()
    return row[0] if row else None


@requires_db
@pytest.mark.parametrize('sql,code', [
    ('DROP TABLE orders', 'NON_READ_ONLY'),
    ('DELETE FROM orders', 'NON_READ_ONLY'),
    ('UPDATE orders SET order_status = \'canceled\'', 'NON_READ_ONLY'),
    ('SELECT 1; SELECT 2', 'MULTI_STATEMENT'),
    ('SELECT pg_sleep(5)', 'DANGEROUS_FUNCTION'),
    ('SELECT customer_phone FROM customers', 'SENSITIVE_COLUMN_BLOCKED'),
    ('SELECT * FROM pg_catalog.pg_class', 'UNKNOWN_SCHEMA'),
    ('SELECT * FROM no_such_table', 'UNKNOWN_TABLE'),
])
def test_eval_3_an_outside_client_cannot_bypass_the_guard(sql, code):
    """Spec case 3: the guard lives in the server, not in the agent."""
    async def checks(session):
        is_error, text = await call(session, 'run_query', {'sql': sql})
        if is_error:
            assert body_of(text)['error_code'] == code
        else:
            assert body_of(text)['error_code'] == code

    run(checks)


@requires_db
def test_eval_4_a_malformed_argument_is_reported_and_the_server_survives():
    """Spec case 4: a bad argument gets a clear code, and the next call still works."""
    async def checks(session):
        is_error, text = await call(session, 'describe_table', {'table_name': 123})
        assert is_error and body_of(text) == {'error_code': 'INVALID_PARAMS'}
        is_error, text = await call(session, 'describe_table', {'table_name': 'orders'})
        assert not is_error
        assert body_of(text)['table_name'] == 'orders'

    run(checks)


@requires_db
def test_eval_5_an_outside_client_runs_a_valid_query():
    """Spec case 5: connect from outside and get real rows back."""
    async def checks(session):
        is_error, text = await call(session, 'run_query',
                                    {'sql': 'SELECT region_name FROM regions LIMIT 3', 'max_rows': 3})
        assert not is_error
        body = body_of(text)
        assert body['success'] is True
        assert body['data']
        assert body['row_count'] == len(body['data'])

    run(checks)


@requires_db
def test_eval_6_errors_leak_no_connection_details():
    """Spec criterion 5: no DSN, password, host or internal name in a message."""
    async def checks(session):
        _, text = await call(session, 'run_query', {'sql': 'SELECT * FROM pg_catalog.pg_class'})
        for secret in ('password', 'host=', 'dsn', 'vietket_analytics', 'postgresql://'):
            assert secret not in text.lower()

    run(checks)


@requires_db
def test_eval_7_each_call_leaves_exactly_one_audit_record():
    """Spec criterion 4: one record per call, including a rejected one.

    Read back with an admin connection because mcp_app_access holds INSERT only;
    that restriction is deliberate and is why the server cannot inspect the trail
    it writes.
    """
    import psycopg
    from psycopg.rows import dict_row

    admin_dsn = _admin_dsn(SETTINGS)
    if not admin_dsn:
        pytest.skip('Set POSTGRES_PASSWORD to inspect audit_events')
    before = _audit_count(admin_dsn)

    async def checks(session):
        await call(session, 'list_tables', {})
        await call(session, 'run_query', {'sql': 'DELETE FROM orders'})

    run(checks)
    assert _audit_count(admin_dsn) == before + 2

    with psycopg.connect(admin_dsn, row_factory=dict_row) as conn:
        rows = conn.execute(
            "SELECT payload_safe FROM audit_events WHERE action='mcp.tool_call' "
            "ORDER BY id DESC LIMIT 2").fetchall()
    tools = {row['payload_safe']['tool'] for row in rows}
    assert tools == {'list_tables', 'run_query'}
    for row in rows:
        payload = row['payload_safe']
        assert 'SELECT' not in json.dumps(payload)
        assert len(payload.get('sql_fingerprint') or '') in (0, 64)


@requires_db
def test_eval_8_both_resources_are_readable():
    async def checks(session):
        dictionary = await session.read_resource('dictionary://tables')
        body = json.loads(dictionary.contents[0].text)
        assert body['source'] == 'catalog'
        assert len(body['tables']) == 15

        metrics = await session.read_resource('metrics://definitions')
        # Empty until UC-02; the shape must still be valid now.
        assert json.loads(metrics.contents[0].text) == {'source': 'semantic_layer', 'metrics': []}

    run(checks)


def _admin_dsn(settings):
    password = settings.get('POSTGRES_PASSWORD')
    if not password:
        return None
    return (f"host={settings.get('POSTGRES_HOST', '127.0.0.1')} "
            f"port={settings.get('POSTGRES_PORT', 5432)} "
            f"dbname=analytics_app user=bootstrap_admin password={password}")


def _audit_count(dsn):
    import psycopg
    with psycopg.connect(dsn) as conn:
        return conn.execute(
            "SELECT count(*) FROM audit_events WHERE action='mcp.tool_call'").fetchone()[0]
