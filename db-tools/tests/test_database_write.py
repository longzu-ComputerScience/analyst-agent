import psycopg
import pytest

from analytics_db_tools.database.connection import ReadOnlyDatabase
from analytics_db_tools.database.write import WriteDatabase


class RecordingConnection:
    def __init__(self, statements):
        self.statements = statements

    def execute(self, sql, params=None):
        self.statements.append(sql if params is None else f'{sql} {params}')
        return self


@pytest.fixture
def fake_connect(monkeypatch):
    statements = []

    def fake(*args, **kwargs):
        from contextlib import contextmanager

        @contextmanager
        def ctx():
            yield RecordingConnection(statements)

        return ctx()

    monkeypatch.setattr(psycopg, 'connect', fake)
    return statements


def test_read_only_connection_forbids_writes(fake_connect):
    with ReadOnlyDatabase(host='x').connect() as conn:
        conn.execute('SELECT 1')
    assert 'SET TRANSACTION READ ONLY' in fake_connect[0]


def test_write_connection_does_not_force_read_only(fake_connect):
    # McpAudit inserts through this connection; forcing READ ONLY here would make
    # every call report AUDIT_UNAVAILABLE while the trace log looked healthy.
    with WriteDatabase(host='x').connect() as conn:
        conn.execute('INSERT INTO audit_events(action) VALUES (%s)')
    joined = ' '.join(fake_connect)
    assert 'READ ONLY' not in joined
    assert "INSERT INTO audit_events" in joined


def test_write_connection_bounds_the_statement(fake_connect):
    with WriteDatabase(host='x').connect():
        pass
    assert any('statement_timeout' in statement for statement in fake_connect)
    assert any('lock_timeout' in statement for statement in fake_connect)
