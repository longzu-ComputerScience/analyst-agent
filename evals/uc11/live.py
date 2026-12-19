"""Adapters for the real API, MCP executor and published event index."""
import json
from time import monotonic, sleep
from uuid import uuid4

import httpx
import psycopg
from openai import APIConnectionError
from psycopg.rows import dict_row

from analytics_backend.agents.business_report.events import event_rows_sql, verified_events, retrieve_events
from analytics_backend.agents.business_report.execution import configured_coverage
from analytics_backend.agents.business_report.kpis import summarize
from analytics_backend.agents.business_report.policy import authorize, REGIONS
from analytics_backend.approvals.cost import QueryStore
from analytics_backend.config import Settings
from analytics_backend.database.connection import AppDatabase
from analytics_backend.database.run_state import load_state
from analytics_backend.mcp_client import McpExecutorTool, McpSchemaTool, SyncSession
from analytics_backend.retrieval.semantic_layer import SemanticLayer
from analytics_backend.schemas.uc11 import Window, sql_reference
from analytics_db_tools.contracts import PrincipalContext, ToolError
from analytics_db_tools.executor_tool import ExecuteSQLTool
from analytics_db_tools.database.connection import ReadOnlyDatabase
from analytics_db_tools.schema_tool import GetTableSchemaTool
from analytics_db_tools.validator_tool import ValidateSQLTool

from .scoring import FIELDS, recall_at_5, score_report


class Blocked(Exception):
    pass


def execute(validator, schema, executor, sql, principal, request_id, expected_fingerprint=None):
    validation = validator.run(sql, schema, principal, request_id)
    if not validation.is_valid:
        raise ToolError(validation.errors[0].code)
    if expected_fingerprint is not None and validation.validated_query.fingerprint != expected_fingerprint:
        raise ToolError('REPORT_QUERY_CHANGED')
    result = executor.run(validation.validated_query, request_id, masked_columns=validation.masked_columns)
    if result.error_code in ('APPROVAL_REQUIRED', 'DB_CONNECTION_ERROR', 'QUERY_TIMEOUT'):
        raise Blocked(result.error_code)
    if not result.success or result.truncated:
        raise ToolError(result.error_code or 'REPORT_QUERY_TRUNCATED')
    return result.data


def retrieval(snapshot):
    settings = Settings.read()
    business = ReadOnlyDatabase(**settings.db_kwargs(business=True))
    scope_validator = ValidateSQLTool()
    executor = ExecuteSQLTool(business, cost_settings=settings.values)

    def run(case):
        rid = str(uuid4())
        scope = case['scope']
        actor = PrincipalContext(actor_id='uc11-retrieval', role='marketing_analyst',
                                 scopes=['data:read', 'business:read'])
        authorize(actor, scope)
        window = Window(start_date=case['start'], end_date=case['end'], query_end_date=case['end'])
        try:
            schema = GetTableSchemaTool(business).run()
            rows = execute(scope_validator, schema, executor, event_rows_sql(window, scope), actor, rid)
            canonical = verified_events(rows, window, scope)
            if canonical:
                def connect():
                    return psycopg.connect(**settings.rag_db_kwargs(), row_factory=dict_row, connect_timeout=3)
                with connect() as conn:
                    release = conn.execute("SELECT version FROM knowledge_releases WHERE state='published'").fetchone()
                if not release or release['version'] != snapshot:
                    raise Blocked('EVENT_RELEASE_MISMATCH')
                events = retrieve_events(SemanticLayer(connect, settings), case['query'], window, scope, canonical)
            else:
                events = []
        except APIConnectionError:
            raise Blocked('EMBEDDING_API_UNAVAILABLE') from None
        except psycopg.OperationalError:
            raise Blocked('POSTGRES_UNAVAILABLE') from None
        except ToolError as exc:
            if exc.code in ('DB_CONNECTION_ERROR', 'REPORT_EVENT_INDEX_UNAVAILABLE', 'REPORT_EVENT_INDEX_INCOMPLETE'):
                raise Blocked(exc.code) from None
            raise
        ids = [event.event_id for event in events]
        recall = recall_at_5(ids, case['gold'])
        return {'recall': recall >= 0.8 if recall is not None else not ids}, {'recall_at_5': recall, 'retrieved': ids}

    return run


def integrated(api_url, snapshot, path, *, settings=None, db=None):
    settings = settings or Settings.read()
    gold = json.loads(path.read_text(encoding='utf-8'))
    db = db or AppDatabase(settings)
    client = httpx.Client(base_url=api_url.rstrip('/') + '/', timeout=10, trust_env=False)
    validator = ValidateSQLTool()
    store = QueryStore()

    def request(method, path, actor=None, **kwargs):
        headers = {'X-Demo-User-Id': actor, 'Idempotency-Key': str(uuid4())} if actor else {}
        try:
            return client.request(method, path, headers=headers, **kwargs)
        except httpx.RequestError:
            raise Blocked('REPORT_API_UNAVAILABLE') from None

    def start(actor, case):
        session = request('POST', 'sessions', actor, json={'title': f'UC11 eval · {case["id"]}'})
        session.raise_for_status()
        return request('POST', f'sessions/{session.json()["session_id"]}/runs', actor,
                       json={'mode': 'business_report', 'question': 'Báo cáo kinh doanh và sự kiện vận hành, khuyến mãi, giao vận',
                             'options': {'period': case['period'], 'requested_scope': case['scope']}})

    def run(spec):
        if gold['snapshot'] != snapshot:
            raise Blocked('GOLD_SNAPSHOT_MISMATCH')
        if not settings.mcp_executor_enabled:
            raise Blocked('MCP_EXECUTOR_DISABLED')
        coverage = configured_coverage(settings)
        if coverage is None or [day.isoformat() for day in coverage] != gold['coverage']:
            raise Blocked('SNAPSHOT_COVERAGE_MISMATCH')
        case = {**gold['cases'][spec['id']], 'id': spec['id']}
        response = request('GET', 'demo-users')
        if response.status_code == 503:
            raise Blocked('APP_DB_UNAVAILABLE')
        response.raise_for_status()
        users = response.json()['items']
        actor = next((u for u in users if u['enabled'] and u['role'] == spec['role']
                      and 'data:read' in u['scopes']
                      and (spec['role'] == 'marketing_analyst' or u['region_scope'] == case['scope'])), None)
        if not actor:
            raise Blocked('REPORT_REQUESTER_MISSING')
        aid = actor['id']
        created = start(aid, case)
        created.raise_for_status()
        rid = created.json()['run_id']
        deadline = monotonic() + 120
        while monotonic() < deadline:
            response = request('GET', f'runs/{rid}', aid)
            response.raise_for_status()
            view = response.json()
            if view['status'] == 'waiting_approval':
                raise Blocked('WAITING_APPROVAL')
            if view['status'] in ('succeeded', 'cancelled', 'failed'):
                break
            sleep(1)
        else:
            raise Blocked('WORKER_TIMEOUT')
        if view['status'] != 'succeeded':
            code = (view.get('error') or {}).get('code') or 'REPORT_NOT_READY'
            if code in ('REPORT_EVENT_INDEX_UNAVAILABLE', 'REPORT_EVENT_INDEX_INCOMPLETE',
                        'DB_CONNECTION_ERROR', 'WORKER_ERROR'):
                raise Blocked(code)
            raise ToolError(code)
        report = view['result']['business_report']
        with db.connect() as conn:
            state = load_state(conn, rid)['uc11']
        if state.get('coverage') != gold['coverage'] or report['data_cutoff'] != gold['coverage'][1]:
            raise Blocked('WORKER_SNAPSHOT_COVERAGE_MISMATCH')
        p = PrincipalContext.model_validate(state['principal'])
        refs_match = all(k['sql_ref'] == sql_reference(rid, k['name']) for k in report['kpis'])
        datasets = {}
        with SyncSession(aid, run_id=rid, timeout=settings.mcp_session_timeout) as mcp:
            schema = McpSchemaTool(mcp).run()
            executor = McpExecutorTool(mcp, run_id=rid)
            for step, saved in state['queries'].items():
                if step.startswith('kpi.'):
                    datasets[step.removeprefix('kpi.')] = execute(validator, schema, executor,
                        store.get(saved['sql']), p, rid, saved['fingerprint'])
        if report['windows']['yoy'] == report['windows']['prev'] and 'prev' in datasets:
            datasets.setdefault('yoy', datasets['prev'])
        replayed = {k.name: [getattr(k, field) for field in FIELDS] for k in summarize(rid, datasets)}
        checks = score_report(report, replayed, case)
        checks['sql_ref'] = refs_match
        checks['mcp'] = state.get('transport') == 'stdio'
        html = request('GET', f'reports/{rid}/html', aid)
        checks['html'] = (html.status_code == 200 and html.text.count('<svg ') == len(report['charts'])
                          and all(event in html.text for event in case['events']))
        outside = next((u for u in users if u['enabled'] and u['id'] != aid), None)
        checks['html_forbidden'] = bool(outside and request('GET', f'reports/{rid}/html', outside['id']).status_code == 404)
        if spec['role'] == 'regional_manager':
            other = next(scope for scope in REGIONS if scope != actor['region_scope'])
            checks['outside_scope'] = start(aid, {**case, 'scope': other}).status_code == 403
        usage = state.get('usage')
        checks['model_usage'] = bool(usage and usage['requests'] > 0)
        input_rate = settings.get('UC11_INPUT_USD_PER_MILLION')
        output_rate = settings.get('UC11_OUTPUT_USD_PER_MILLION')
        cost = None
        if usage and usage['observations'] == usage['requests'] and input_rate and output_rate:
            tokens = usage['tokens']
            cost = (tokens['input_tokens'] * float(input_rate) + tokens['output_tokens'] * float(output_rate)) / 1_000_000
        return checks, {'run_id': rid, 'usage': usage, 'cost_usd': cost,
                        'data_cutoff': report['data_cutoff'], 'windows': report['windows'],
                        'output_repairs': report['output_repairs']}

    return run

