import psycopg
import pytest

from analytics_db_tools.contracts import ToolError
from analytics_db_tools.mcp_auth import IDENTITY_QUERY, make_resolver


class FakeAppDatabase:
    def __init__(self, row, error=None):
        self.row = row
        self.error = error
        self.queries = []

    def connect(self):
        db = self

        class Session:
            def __enter__(self):
                if db.error:
                    raise db.error
                return self

            def __exit__(self, *args):
                return False

            def execute(self, sql, params):
                db.queries.append((sql, params))
                return self

            def fetchone(self):
                return db.row

        return Session()


DEMO_ID = '11111111-1111-1111-1111-111111111111'


def test_resolver_reads_the_configured_user():
    db = FakeAppDatabase({'id': DEMO_ID, 'role': 'regional_manager', 'scopes': ['data:read'],
                          'region_scope': 'NAM', 'enabled': True})
    principal = make_resolver(db, DEMO_ID)()
    assert principal.role == 'regional_manager'
    assert principal.assigned_region == 'NAM'
    assert 'business:read' in principal.scopes
    assert db.queries[0][1] == (DEMO_ID,)


def test_query_filters_disabled_users_in_sql():
    # enabled must be in the query itself, not only checked in Python.
    assert 'enabled' in IDENTITY_QUERY
    assert 'WHERE id = %s' in IDENTITY_QUERY


@pytest.mark.parametrize('row', [None, {'id': DEMO_ID, 'role': 'hr_staff', 'scopes': [], 'region_scope': None, 'enabled': False}])
def test_missing_or_disabled_user_is_scope_denied(row):
    with pytest.raises(ToolError) as exc:
        make_resolver(FakeAppDatabase(row), DEMO_ID)()
    assert exc.value.code == 'SCOPE_DENIED'


def test_database_failure_is_scope_denied_not_a_leak():
    db = FakeAppDatabase(None, error=psycopg.OperationalError('host=secret password=hunter2'))
    with pytest.raises(ToolError) as exc:
        make_resolver(db, DEMO_ID)()
    assert exc.value.code == 'SCOPE_DENIED'
    assert 'hunter2' not in str(exc.value)


def test_resolver_requires_a_configured_user():
    with pytest.raises(ValueError):
        make_resolver(FakeAppDatabase(None), '')
