"""Timeout enforcement is by PostgreSQL, not by the application (UC-09).

The issue requires the server to apply scope, timeout and a row limit. Scope and
the row limit are unit tested; the timeout lived only in a SET LOCAL string, so
nothing proved a slow query is actually stopped or that the failure reaches the
client as QUERY_TIMEOUT rather than a generic error.

These run against the real database with a deliberately tiny statement_timeout.
Skipped when no business database is configured.
"""
import pytest

from analytics_db_tools.contracts import CostAuthorization, PrincipalContext
from analytics_db_tools.database.connection import ReadOnlyDatabase
from analytics_db_tools.executor_tool import ExecuteSQLTool
from analytics_db_tools.mcp_config import McpSettings
from analytics_db_tools.schema_tool import GetTableSchemaTool
from analytics_db_tools.validator_tool import ValidateSQLTool

pytestmark = pytest.mark.postgres


def _settings():
    try:
        values = McpSettings.read()
        values.required('MCP_READER_PASSWORD')
    except (ValueError, KeyError):
        return None
    return values


SETTINGS = _settings()
requires_db = pytest.mark.skipif(SETTINGS is None, reason='business database is not configured')

# Scanning order_items takes well over a millisecond; one is enough to trip the
# timeout without making the suite slow.
HEAVY = 'SELECT COUNT(*) AS n FROM order_items'
PRINCIPAL = PrincipalContext(actor_id='timeout-test', role='marketing_analyst',
                             scopes=['business:read', 'data:read'])


def _database(statement_timeout):
    return ReadOnlyDatabase(**SETTINGS.business_kwargs(), statement_timeout=statement_timeout)


def _validated(request_id, database=None):
    """A validated heavy query. The schema is read on a normal connection because a
    1ms limit would expire during the catalog read, not during the query under test."""
    schema = GetTableSchemaTool(database or _database('30s')).run()
    validation = ValidateSQLTool().run(HEAVY, schema, PRINCIPAL, request_id, max_rows=10)
    assert validation.is_valid, 'the statement must pass the guard so the timeout is what fails'
    return validation


def _executor(database):
    return ExecuteSQLTool(database)


def _run(database, validation, request_id):
    """Execute past the cost gate, which is a different concern.

    The statement scans order_items and would otherwise stop at APPROVAL_REQUIRED
    before PostgreSQL sees it; a pre-issued authorization skips only that step, so
    the timeout remains the thing under test.
    """
    authorization = CostAuthorization.issue(validation.validated_query)
    return _executor(database).run(validation.validated_query, request_id,
                                   authorization=authorization)


@requires_db
def test_slow_query_is_stopped_and_reported_as_query_timeout():
    validation = _validated('timeout-1')

    result = _run(_database('1ms'), validation, 'timeout-1')

    assert result.success is False
    assert result.error_code == 'QUERY_TIMEOUT'
    assert result.data == []


@requires_db
def test_generous_timeout_lets_the_same_query_finish():
    # The same statement and guard pass, so the failure above is the timeout and
    # not the query itself. This is the control that makes the test meaningful.
    validation = _validated('timeout-2')

    result = _run(_database('30s'), validation, 'timeout-2')

    assert result.success is True
    assert result.row_count == 1


@requires_db
def test_timeout_message_is_clean():
    validation = _validated('timeout-3')

    result = _run(_database('1ms'), validation, 'timeout-3')

    message = (result.error_message or '')
    for secret in ('password', 'host=', 'dsn', 'order_items', 'canceling statement'):
        assert secret not in message.lower()


def test_default_limits_are_unchanged():
    # Introducing the override must not move the production values.
    from analytics_db_tools.database.connection import LOCK_TIMEOUT, STATEMENT_TIMEOUT
    database = ReadOnlyDatabase(host='x')
    assert database.statement_timeout == STATEMENT_TIMEOUT == '30s'
    assert database.lock_timeout == LOCK_TIMEOUT == '5s'


def test_override_does_not_reach_the_driver():
    # statement_timeout and lock_timeout are not libpq parameters; passing them
    # through would fail at connect time.
    database = ReadOnlyDatabase(host='x', statement_timeout='2s', lock_timeout='1s')
    assert 'statement_timeout' not in database.kwargs
    assert 'lock_timeout' not in database.kwargs
    assert database.statement_timeout == '2s'
