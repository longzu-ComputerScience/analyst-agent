from contextlib import contextmanager
import psycopg
from psycopg.rows import dict_row

# Enforced by PostgreSQL, so a client that dies or hangs cannot hold a connection
# open past this. Kept in one place because a test needs to lower them.
STATEMENT_TIMEOUT = '30s'
LOCK_TIMEOUT = '5s'


class ReadOnlyDatabase:
    def __init__(self, **kwargs):
        # Pop the test-only overrides before psycopg sees them as connection params.
        self.statement_timeout = kwargs.pop('statement_timeout', STATEMENT_TIMEOUT)
        self.lock_timeout = kwargs.pop('lock_timeout', LOCK_TIMEOUT)
        self.kwargs = kwargs

    @contextmanager
    def connect(self):
        with psycopg.connect(**self.kwargs, row_factory=dict_row, connect_timeout=5) as conn:
            conn.execute('SET TRANSACTION READ ONLY')
            # set_config takes a parameter, unlike SET LOCAL, so the value can be
            # injected without quoting it into the statement.
            conn.execute("SELECT set_config('statement_timeout', %s, true)", (self.statement_timeout,))
            conn.execute("SELECT set_config('lock_timeout', %s, true)", (self.lock_timeout,))
            conn.execute('SET LOCAL search_path = public, pg_catalog')
            yield conn
