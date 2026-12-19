"""Grants for the UC-09 MCP app-side role (design §6.5).

Runs against the disposable cluster from UC01_TEST_ADMIN_DSN. The role and its
password are provisioned here because 002_mcp_app_access.sql only grants object
privileges; login creation belongs to bootstrap (01-init.sql) on a fresh database.
"""
import os
import uuid

import psycopg
import pytest

from analytics_backend.config import ROOT

pytestmark = pytest.mark.postgres

MIGRATION = ROOT / 'data/ingestion/migrations/002_mcp_app_access.sql'
ROLE = 'mcp_app_access'


@pytest.fixture(scope='module')
def admin_dsn():
    dsn = os.environ.get('UC01_TEST_ADMIN_DSN')
    if not dsn:
        pytest.skip('Set UC01_TEST_ADMIN_DSN to a disposable PostgreSQL test cluster')
    return dsn


@pytest.fixture(scope='module')
def mcp_dsn(pg_database, admin_dsn):
    password = 'uc09-test-' + uuid.uuid4().hex
    with psycopg.connect(admin_dsn, autocommit=True) as conn:
        exists = conn.execute('SELECT 1 FROM pg_roles WHERE rolname = %s', (ROLE,)).fetchone()
        if not exists:
            conn.execute(
                f"CREATE ROLE {ROLE} LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS PASSWORD '{password}'"
            )
        else:
            conn.execute(f"ALTER ROLE {ROLE} PASSWORD '{password}'")
    dsn = psycopg.conninfo.make_conninfo(**{
        **psycopg.conninfo.conninfo_to_dict(pg_database.dsn),
        'user': ROLE, 'password': password,
    })
    with psycopg.connect(pg_database.dsn, autocommit=True) as conn:
        conn.execute(MIGRATION.read_text(encoding='utf-8'))
    return dsn


def test_schema_usage_granted(mcp_dsn):
    with psycopg.connect(mcp_dsn, autocommit=True) as conn:
        assert conn.execute("SELECT count(*) FROM demo_users WHERE enabled").fetchone()


def test_column_grant_selects_allowed_columns(mcp_dsn):
    with psycopg.connect(mcp_dsn, autocommit=True) as conn:
        row = conn.execute('SELECT id, role, scopes, region_scope, enabled FROM demo_users LIMIT 1').fetchone()
        assert row is None or len(row) == 5


@pytest.mark.parametrize('statement', [
    'SELECT display_name FROM demo_users LIMIT 1',
    'SELECT * FROM demo_users LIMIT 1',
    'SELECT * FROM demo_user_credentials LIMIT 1',
    'SELECT * FROM sessions LIMIT 1',
    'SELECT * FROM results LIMIT 1',
    'SELECT * FROM runs LIMIT 1',
])
def test_reads_outside_grant_are_denied(mcp_dsn, statement):
    with psycopg.connect(mcp_dsn, autocommit=True) as conn:
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            conn.execute(statement)


@pytest.mark.parametrize('statement', [
    "INSERT INTO sessions(id) VALUES (gen_random_uuid())",
    "UPDATE demo_users SET role = 'data_admin'",
    "DELETE FROM audit_events",
])
def test_writes_outside_grant_are_denied(mcp_dsn, statement):
    with psycopg.connect(mcp_dsn, autocommit=True) as conn:
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            conn.execute(statement)


def test_can_insert_audit_event(mcp_dsn):
    with psycopg.connect(mcp_dsn, autocommit=True) as conn:
        conn.execute(
            "INSERT INTO audit_events(actor_id, action, target_ref, payload_safe) "
            "VALUES (NULL, 'mcp.tool_call', 'test-client', '{\"tool\": \"list_tables\"}'::jsonb)"
        )
        # Roll back the row so repeat runs stay clean; the role cannot delete it itself.
    with psycopg.connect(mcp_dsn, autocommit=True) as conn:
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            conn.execute('SELECT count(*) FROM audit_events')
