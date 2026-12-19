"""Connection helpers for the MCP server (UC-09).

The server needs two different kinds of connection to analytics_app:

  - identity lookup: SELECT on demo_users, safe to run read-only
  - audit insert:    INSERT on audit_events, must NOT force READ ONLY

ReadOnlyDatabase hardcodes SET TRANSACTION READ ONLY, so wrapping the audit
connection in it makes every INSERT fail; that fail is silent at the SQL level
and only surfaces to the client as AUDIT_UNAVAILABLE. They are kept separate
here so the distinction is explicit rather than accidental.
"""
from contextlib import contextmanager

import psycopg
from psycopg.rows import dict_row


class WriteDatabase:
    """Connection for writes to analytics_app. Role must hold the INSERT grants."""

    def __init__(self, **kwargs):
        self.kwargs = kwargs

    @contextmanager
    def connect(self):
        with psycopg.connect(**self.kwargs, row_factory=dict_row, connect_timeout=5) as conn:
            conn.execute("SET LOCAL statement_timeout = '5s'")
            conn.execute("SET LOCAL lock_timeout = '2s'")
            yield conn
