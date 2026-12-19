import logging

import psycopg
import pytest

from analytics_db_tools.contracts import PrincipalContext, ToolError
from analytics_db_tools.mcp_audit import (
    AUDIT_ACTION, AuditUnavailable, McpAudit, SAFE_PAYLOAD_FIELDS, safe_payload, sql_fingerprint,
)

DEMO_ID = '11111111-1111-1111-1111-111111111111'


class FakeAppDatabase:
    """Records every INSERT so tests can inspect the stored payload."""

    def __init__(self, error=None):
        self.error = error
        self.rows = []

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
                db.rows.append({'sql': sql, 'params': params})
                return self

        return Session()


@pytest.fixture
def principal():
    return PrincipalContext(actor_id=DEMO_ID, role='marketing_analyst',
                            scopes=['business:read', 'data:read'])


def audit_for(db, client='cli-1'):
    return McpAudit(db, client)


def stored_payload(db):
    actor, action, target_ref, payload = db.rows[0]['params']
    assert action == AUDIT_ACTION
    # psycopg wraps a dict in Jsonb before sending; unwrap to inspect it here.
    return actor, target_ref, getattr(payload, 'obj', payload)


def test_one_record_on_success(principal):
    db = FakeAppDatabase()
    with audit_for(db).record('list_tables', principal=principal) as entry:
        entry['row_count'] = 15
    assert len(db.rows) == 1
    actor, target_ref, payload = stored_payload(db)
    assert actor == DEMO_ID
    assert target_ref == 'cli-1'
    assert payload['tool'] == 'list_tables'
    assert payload['row_count'] == 15
    # Success omits the key entirely rather than storing null.
    assert 'error_code' not in payload
    assert payload['scope'] == 'business:read,data:read'
    assert payload['transport'] == 'stdio'


def test_one_record_on_failure(principal):
    db = FakeAppDatabase()
    with pytest.raises(ToolError):
        with audit_for(db).record('run_query', principal=principal) as entry:
            entry['max_rows'] = 100
            raise ToolError('NON_READ_ONLY')
    assert len(db.rows) == 1
    _, _, payload = stored_payload(db)
    assert payload['error_code'] == 'NON_READ_ONLY'
    assert payload['max_rows'] == 100


def test_one_record_on_unexpected_exception(principal):
    db = FakeAppDatabase()
    with pytest.raises(RuntimeError):
        with audit_for(db).record('list_tables', principal=principal):
            raise RuntimeError('boom')
    _, _, payload = stored_payload(db)
    assert payload['error_code'] == 'QUERY_ERROR'


def test_raw_sql_is_never_stored(principal):
    db = FakeAppDatabase()
    secret_sql = "SELECT customer_phone FROM customers WHERE customer_id = 'c-42'"
    with audit_for(db).record('run_query', principal=principal, sql=secret_sql):
        pass
    _, _, payload = stored_payload(db)
    assert 'SELECT' not in repr(payload)
    assert 'customer_phone' not in repr(payload)
    assert payload['sql_fingerprint'] == sql_fingerprint(secret_sql)
    assert len(payload['sql_fingerprint']) == 64


def test_duration_is_recorded(principal):
    db = FakeAppDatabase()
    with audit_for(db).record('list_tables', principal=principal):
        pass
    _, _, payload = stored_payload(db)
    assert isinstance(payload['duration_ms'], float)
    assert payload['duration_ms'] >= 0


def test_trace_written_even_when_database_fails(principal, caplog):
    db = FakeAppDatabase(error=psycopg.OperationalError('host=secret password=hunter2'))
    with caplog.at_level(logging.INFO, logger='analytics.trace'):
        with pytest.raises(AuditUnavailable) as exc:
            with audit_for(db).record('run_query', principal=principal, sql='SELECT 1'):
                pass
    assert exc.value.args[0] == 'AUDIT_UNAVAILABLE'
    assert 'mcp.tool_call' in caplog.text
    assert 'hunter2' not in caplog.text
    assert 'host=' not in caplog.text


def test_database_failure_does_not_leak_driver_message(principal):
    db = FakeAppDatabase(error=psycopg.OperationalError('password=hunter2'))
    with pytest.raises(AuditUnavailable) as exc:
        with audit_for(db).record('list_tables', principal=principal):
            pass
    assert 'hunter2' not in str(exc.value)


def test_unknown_fields_are_dropped():
    # A future caller must not be able to smuggle SQL or rows into the payload.
    assert safe_payload(tool='x', sql='SELECT 1', data=[{'email': 'a@b.test'}], foo='bar') == {'tool': 'x'}


def test_contact_details_are_rejected():
    with pytest.raises(ValueError) as exc:
        safe_payload(client_id='someone@example.test')
    assert 'PII_OUTPUT_BLOCKED' in str(exc.value)


def test_none_values_are_omitted():
    assert safe_payload(tool='x', row_count=None) == {'tool': 'x'}


def test_transport_is_configurable(monkeypatch):
    db = FakeAppDatabase()
    McpAudit(db, 'cli-1', transport='http').write(tool='list_tables', duration_ms=1.0, client_id='cli-1')
    _, _, payload = stored_payload(db)
    assert payload['transport'] == 'http'


def test_payload_field_set_is_closed():
    # Guards against someone adding a data-carrying field to the allowlist later.
    for forbidden in ('sql', 'data', 'result', 'rows', 'payload', 'answer_text'):
        assert forbidden not in SAFE_PAYLOAD_FIELDS


def test_actor_is_null_without_a_principal():
    db = FakeAppDatabase()
    with audit_for(db).record('list_tables'):
        pass
    actor, _, _ = stored_payload(db)
    assert actor is None
