import os
from contextlib import contextmanager
from uuid import uuid4
import psycopg
from psycopg import sql
from psycopg.rows import dict_row
import pytest
from analytics_backend.config import ROOT


class TestDatabase:
    def __init__(self, dsn):
        self.dsn = dsn

    @contextmanager
    def connect(self):
        with psycopg.connect(self.dsn, row_factory=dict_row) as conn:
            yield conn

    def close(self):
        pass


@contextmanager
def disposable_app_database():
    dsn = os.environ.get('UC01_TEST_ADMIN_DSN')
    if not dsn:
        pytest.skip('Set UC01_TEST_ADMIN_DSN to a disposable PostgreSQL test cluster')
    name = 'uc01_test_' + uuid4().hex
    with psycopg.connect(dsn, autocommit=True) as conn:
        conn.execute(sql.SQL('CREATE DATABASE {}').format(sql.Identifier(name)))
    kwargs = psycopg.conninfo.conninfo_to_dict(dsn)
    kwargs['dbname'] = name
    db = TestDatabase(psycopg.conninfo.make_conninfo(**kwargs))
    try:
        with db.connect() as conn:
            source = (ROOT / 'data/sql/analytics_app.sql').read_text(encoding='utf-8')
            conn.execute(source[source.index('BEGIN;'):])
            for migration in sorted((ROOT / 'data/ingestion/migrations').glob('*.sql')):
                conn.execute(migration.read_text(encoding='utf-8'))
        from analytics_backend.database.setup_memory import setup_checkpointer
        with psycopg.connect(db.dsn, autocommit=True, row_factory=dict_row) as conn:
            setup_checkpointer(conn, grant_runtime=False)
        yield db
    finally:
        with psycopg.connect(dsn, autocommit=True) as conn:
            # Only this fixture's randomly named database is removed.
            conn.execute(sql.SQL('DROP DATABASE {} WITH (FORCE)').format(sql.Identifier(name)))


@pytest.fixture(scope='session')
def pg_database():
    with disposable_app_database() as db:
        yield db


@pytest.fixture
def isolated_pg_database():
    with disposable_app_database() as db:
        yield db


@pytest.fixture
def users(pg_database):
    from argon2 import PasswordHasher
    from psycopg.types.json import Jsonb
    ids = [str(uuid4()), str(uuid4())]
    with pg_database.connect() as conn:
        for uid in ids:
            conn.execute("INSERT INTO demo_users(id,display_name,role,scopes) VALUES(%s,'Test marketing','marketing_analyst',%s)", (uid, Jsonb(['data:read'])))
            conn.execute('INSERT INTO demo_user_credentials(user_id,username,password_hash) VALUES(%s,%s,%s)', (uid, uid+'@example.test', PasswordHasher().hash('test-only-password')))
    return ids
