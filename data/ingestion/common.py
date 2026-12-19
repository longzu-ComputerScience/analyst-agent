from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
import hashlib
import json
import os

from dotenv import dotenv_values
import psycopg

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_SOURCE = ROOT / '_local/data-v2/processed'
DATABASES = {'business': 'vietket_analytics', 'app': 'analytics_app', 'rag': 'analytics_rag'}
ROLES = {
    'business': ('analytics_migrator', 'ANALYTICS_MIGRATOR_PASSWORD'),
    'app': ('app_migrator', 'APP_MIGRATOR_PASSWORD'),
    'loader': ('data_loader', 'LOADER_PASSWORD'),
    'rag': ('rag_migrator', 'RAG_MIGRATOR_PASSWORD'),
    'admin': ('bootstrap_admin', 'POSTGRES_PASSWORD'),
}


class IngestionError(Exception):
    """A safe error message that contains no row values or credentials."""


def emit(event, **fields):
    print(json.dumps({'event': event, **fields}, ensure_ascii=False), flush=True)


def digest(path):
    h = hashlib.sha256()
    with Path(path).open('rb') as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b''):
            h.update(chunk)
    return h.hexdigest()


@dataclass
class Config:
    values: dict = field(repr=False)

    @classmethod
    def read(cls, path):
        values = dict(dotenv_values(path, interpolate=False))
        values.update({k: v for k, v in os.environ.items()
                       if k == 'ALL_PASSWORD' or k.startswith(('POSTGRES_', 'ANALYTICS_', 'APP_', 'RAG_', 'LOADER_', 'DEMO_', 'INGESTION_'))})
        return cls(values)

    def source_path(self, override=None):
        path = Path(override if override is not None else (self.values.get('INGESTION_SOURCE') or DEFAULT_SOURCE))
        return (path if path.is_absolute() else ROOT / path).resolve()

    def workers(self, override=None):
        return override if override is not None else self.values.get('INGESTION_WORKERS') or 'auto'

    def mode(self, override=None):
        mode = override if override is not None else self.values.get('INGESTION_MODE') or 'auto'
        if mode not in ('auto', 'new', 'resume'):
            raise IngestionError('INGESTION_MODE must be auto/new/resume; reload requires an explicit CLI command')
        return mode

    def demo_password(self, key):
        value = self.values.get('ALL_PASSWORD') or self.values.get(key)
        if not value:
            raise IngestionError(f'Missing demo password: set ALL_PASSWORD or {key}')
        return value

    def connect(self, role, database, *, autocommit=True):
        username, key = ROLES[role]
        password = self.values.get(key)
        if not password:
            raise IngestionError(f'Missing setting: {key}')
        conn = psycopg.connect(
            host=self.values.get('POSTGRES_HOST', '127.0.0.1'),
            port=int(self.values.get('POSTGRES_PORT', '5432')),
            dbname=database, user=username, password=password,
            connect_timeout=10, application_name='vietket-ingestion',
            autocommit=autocommit,
        )
        actual = conn.execute('SELECT current_database()').fetchone()[0]
        if actual != database:
            conn.close()
            raise IngestionError('Connected to an unexpected database')
        return conn

    def state_path(self, database):
        endpoint = f"{self.values.get('POSTGRES_HOST', '127.0.0.1')}:{self.values.get('POSTGRES_PORT', '5432')}:{database}"
        key = hashlib.sha256(endpoint.encode()).hexdigest()[:16]
        return ROOT / '_local/ingestion' / f'{database}-{key}.json'


@contextmanager
def ingestion_lock(conn):
    acquired = conn.execute("SELECT pg_try_advisory_lock(hashtext('vietket-ingestion-v1'))").fetchone()[0]
    if not acquired:
        raise IngestionError('Another ingestion command holds the database lock')
    try:
        yield
    finally:
        conn.execute("SELECT pg_advisory_unlock(hashtext('vietket-ingestion-v1'))")


def safe_error(exc):
    if isinstance(exc, IngestionError):
        return str(exc)
    if isinstance(exc, psycopg.Error):
        # PostgreSQL DETAIL may contain PII from the offending CSV row.
        return f'Database error ({exc.sqlstate or type(exc).__name__}); inspect connection settings or schema/constraints. Row details are hidden.'
    return f'{type(exc).__name__}; stopped without printing row values or credentials'
