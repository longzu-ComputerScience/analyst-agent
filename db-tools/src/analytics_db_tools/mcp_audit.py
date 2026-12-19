"""Audit trail for MCP tool calls (UC-09).

Interface §5 and §7 require one record per call, including rejected calls, and
fail-closed behaviour: when the audit write fails the server must not return
business data.

Each call writes to two sinks:
  - analytics_app.audit_events, the queryable record (mcp_app_access holds
    column-level INSERT on actor_id, action, target_ref, payload_safe)
  - analytics.trace via safe_trace, so runtime logs show MCP activity next to
    UC-01 node traces

Raw SQL never reaches either sink; only a SHA-256 fingerprint, per TRACE_SCHEMA.md.
"""
import hashlib
from contextlib import contextmanager
from time import perf_counter

import psycopg
from psycopg.types.json import Jsonb

from .output_safety import safe_trace, scan_output

AUDIT_ACTION = 'mcp.tool_call'

# Fields allowed into payload_safe. A fixed set stops a future caller storing SQL,
# result rows or credentials by mistake.
SAFE_PAYLOAD_FIELDS = frozenset({
    'tool', 'scope', 'client_id', 'transport', 'sql_fingerprint', 'row_count',
    'duration_ms', 'error_code', 'table_name', 'max_rows', 'truncated', 'masked_columns',
})


def sql_fingerprint(sql):
    """Stable identifier for a statement without retaining its text."""
    if not isinstance(sql, str):
        return None
    return hashlib.sha256(sql.encode('utf-8')).hexdigest()


def safe_payload(**fields):
    """Keep declared fields only; drop anything carrying contact details."""
    payload = {key: value for key, value in fields.items()
               if key in SAFE_PAYLOAD_FIELDS and value is not None}
    scan_output(payload)
    return payload


class AuditUnavailable(Exception):
    """Raised when the audit sink cannot accept a record (fail closed)."""


class McpAudit:
    """Writes one audit record per tool call for both sinks."""

    def __init__(self, app_database, client_id, transport='stdio'):
        self.database = app_database
        self.client_id = client_id
        self.transport = transport

    @contextmanager
    def record(self, tool, client_id=None, principal=None, sql=None):
        """Time one tool call and write exactly one record, whatever the outcome.

        The caller fills ``entry`` with row_count/error_code before returning.
        """
        started = perf_counter()
        entry = {'error_code': None}
        try:
            yield entry
        except Exception as exc:
            entry['error_code'] = getattr(exc, 'code', None) or 'QUERY_ERROR'
            raise
        finally:
            self.write(tool=tool, client_id=client_id or self.client_id, principal=principal,
                       sql=sql, duration_ms=(perf_counter() - started) * 1000, **entry)

    def write(self, tool, duration_ms, client_id, principal=None, sql=None,
              row_count=None, error_code=None, **extra):
        payload = safe_payload(
            tool=tool, client_id=client_id, transport=self.transport,
            scope=self._scope(principal), sql_fingerprint=sql_fingerprint(sql),
            row_count=row_count, duration_ms=round(duration_ms, 3),
            error_code=error_code, **extra)

        try:
            with self.database.connect() as conn:
                conn.execute(
                    'INSERT INTO audit_events(actor_id, action, target_ref, payload_safe) '
                    'VALUES (%s, %s, %s, %s)',
                    (self._actor(principal), AUDIT_ACTION, client_id, Jsonb(payload)))
        except psycopg.Error:
            # Driver messages can carry host or credentials; never surface them.
            error_code = 'AUDIT_UNAVAILABLE'
            raise AuditUnavailable(error_code) from None
        finally:
            safe_trace(stage=AUDIT_ACTION, tool=tool, client_id=client_id,
                       scope=payload.get('scope'), transport=self.transport,
                       duration_ms=payload['duration_ms'], row_count=row_count,
                       error_code=error_code, sql_fingerprint=payload.get('sql_fingerprint'))

    @staticmethod
    def _actor(principal):
        # actor_id is a FK to demo_users; a non-user client leaves it NULL.
        return getattr(principal, 'actor_id', None) or None

    @staticmethod
    def _scope(principal):
        scopes = sorted(getattr(principal, 'scopes', None) or [])
        return ','.join(scopes) if scopes else None
