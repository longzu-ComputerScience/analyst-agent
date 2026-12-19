"""UC-11 queue, exact approval resume and scoped report access with a disposable app DB."""
from datetime import date, timedelta
import re
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from psycopg.types.json import Jsonb

from analytics_backend.agents.business_report.kpis import kpi_sql
from analytics_backend.config import Settings
from analytics_backend.main import create_app
from analytics_backend.schemas.uc11 import Window
from analytics_backend.worker import Worker
from analytics_db_tools.contracts import ExecutionResult, ValidatedQuery
from analytics_db_tools.validator_tool import ValidateSQLTool
from backend.tests.test_uc11_business_report import SCHEMA

CURRENT_START = date(2026, 6, 8)


class Executor:
    approved_sql = None

    def __init__(self):
        self.executed = []

    def explain(self, query, request_id):
        return {'total_cost': 90000, 'estimated_rows': 2, 'max_scan_rows': 2000000,
                'max_join_rows': 0, 'has_cartesian_join': False}

    def run(self, query, request_id, masked_columns=None, authorization=None):
        sql = query.source_sql
        if 'business_events' in sql:
            return ExecutionResult(success=True, data=[])
        period_start = re.search(r"o\.order_purchase_timestamp >= '(\d{4}-\d{2}-\d{2})'", sql)
        assert period_start is not None
        day = date.fromisoformat(period_start[1])
        if day == CURRENT_START:
            if authorization is None:
                self.approved_sql = sql
                return ExecutionResult(error_code='APPROVAL_REQUIRED')
            assert self.approved_sql == sql and authorization.verify(query)
        self.executed.append(sql)
        return ExecutionResult(success=True, data=[
            dict(bucket=day.isoformat(), gmv=100, net_gmv=90, orders=2, cancelled=1),
            dict(bucket=(day + timedelta(days=1)).isoformat(), gmv=200, net_gmv=180, orders=4, cancelled=1),
        ])

    def cancel(self):
        pass


class Agent:
    def __init__(self):
        self.schema_tool = type('Schema', (), {'run': staticmethod(lambda: SCHEMA)})()
        self.validator = ValidateSQLTool()
        self.executor = Executor()


def headers(actor):
    return {'X-Demo-User-Id': actor, 'Idempotency-Key': str(uuid4())}


def start(client, actor, scope):
    sid = client.post('/api/v1/sessions', headers=headers(actor), json={'title': 'UC11'}).json()['session_id']
    return client.post(f'/api/v1/sessions/{sid}/runs', headers=headers(actor), json={
        'question': 'Báo cáo tuần 24', 'mode': 'business_report',
        'options': {'period': {'kind': 'week', 'start_date': '2026-06-08', 'end_date': '2026-06-14'},
                    'requested_scope': scope},
    })


def test_fake_approval_applies_to_current_window_only():
    executor = Executor()
    previous = Window(start_date='2026-06-01', end_date='2026-06-08', query_end_date='2026-06-08')
    current = Window(start_date='2026-06-08', end_date='2026-06-15', query_end_date='2026-06-15')
    for window, expected in ((previous, None), (current, 'APPROVAL_REQUIRED')):
        sql = kpi_sql(window, 'south', 'week')
        query = ValidatedQuery.issue(sql, 'fixture-test', source_sql=sql)
        assert executor.run(query, 'fixture-test').error_code == expected


@pytest.mark.postgres
@pytest.mark.parametrize('decision', ['approve', 'reject'])
def test_report_approval_and_access(isolated_pg_database, tmp_path, monkeypatch, decision):
    pg_database = isolated_pg_database
    monkeypatch.setenv('UC07_QUERY_STORE', str(tmp_path))
    settings = Settings({'UC11_COVERAGE_START': '2025-01-06', 'UC11_DATA_CUTOFF': '2026-08-05',
                         'UC11_NARRATION': 'deterministic'})
    manager, admin = str(uuid4()), str(uuid4())
    with pg_database.connect() as conn:
        conn.execute("""INSERT INTO demo_users(id,display_name,role,region_scope,scopes)
            VALUES(%s,'Manager','regional_manager','NAM',%s),(%s,'Admin','data_admin',NULL,%s)""",
            (manager, Jsonb(['data:read']), admin, Jsonb(['approval:decide'])))
    client = TestClient(create_app(settings, pg_database))
    assert start(client, manager, 'north').status_code == 403
    assert start(client, admin, 'all').status_code == 403
    created = start(client, manager, 'south')
    assert created.status_code == 202, created.text
    rid = created.json()['run_id']
    agent = Agent()
    worker = Worker(pg_database, settings, agent_factory=lambda: agent)
    assert worker.run_once()
    poll = f'/api/v1/runs/{rid}'
    download = f'/api/v1/reports/{rid}/html'
    pending = client.get(poll, headers=headers(manager)).json()
    assert pending['status'] == 'waiting_approval', pending
    assert not agent.executor.executed
    assert client.get(download, headers=headers(manager)).status_code == 404
    aid = pending['interaction']['payload']['approval_id']
    assert client.post(f'/api/v1/approvals/{aid}/decision', headers=headers(admin),
                       json={'decision': decision, 'reason': 'UC11 approval test'}).status_code == 202
    assert worker.run_once()
    finished = client.get(poll, headers=headers(manager)).json()
    if decision == 'reject':
        assert finished['status'] == 'failed', finished
        assert finished['error']['code'] == 'QUERY_REJECTED' and finished['result'] is None
        assert not agent.executor.executed
        assert client.get(download, headers=headers(manager)).status_code == 404
    else:
        assert finished['status'] == 'succeeded', finished
        assert finished['result']['business_report']['kpis'][0]['value'] == 300
        assert len(agent.executor.executed) == 3
        assert agent.executor.executed.count(agent.executor.approved_sql) == 1
        html = client.get(download, headers=headers(manager))
        assert html.status_code == 200 and '<svg' in html.text
        assert client.get(download, headers=headers(admin)).status_code == 404
        with pg_database.connect() as conn:
            conn.execute("UPDATE demo_users SET region_scope='BAC' WHERE id=%s", (manager,))
        assert client.get(download, headers=headers(manager)).status_code == 403
        assert client.get(poll, headers=headers(manager)).status_code == 403

