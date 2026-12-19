"""Bounded, metadata-only runtime capture and dashboard read models."""
from datetime import datetime, timezone
import logging
import math
import re
from uuid import UUID
from psycopg.types.json import Jsonb

from analytics_db_tools.output_safety import trace_sink

STAGES = frozenset({
    'route_request', 'support_reply', 'semantic_answer', 'parse_intent',
    'generate_sql', 'validate_sql', 'execute_sql', 'format_output', 'compose_answer',
    'compose_support', 'review_answer', 'review_chart', 'restore_query', 'graph',
    'compaction', 'uc04.context', 'uc03_claim', 'uc03_select', 'uc03_report',
    'uc05_error', 'uc05_finished', 'uc05.plan', 'uc11.scope', 'uc11.kpis',
    'uc11.events', 'uc11.verify', 'finished', 'lease_lost', 'worker_error',
    'cancel_not_supported', 'llm.call', 'mcp.tool_call',
    'uc01.empty_result_retry', 'uc06.fanout_probe', 'eval_case',
})
TOOLS = frozenset({'list_tables', 'describe_table', 'validate_query', 'explain_query', 'run_query', 'sample_rows'})
ROLES = frozenset({'regional_manager', 'marketing_analyst', 'hr_staff', 'data_admin'})
SKILLS = frozenset({'text-to-sql', 'pii-safe-query', 'root-cause-analysis', 'sql-review', 'weekly-report'})
STATUSES = frozenset({'queued', 'running', 'waiting_input', 'waiting_approval', 'succeeded', 'failed', 'cancelled'})
ACTIONS = frozenset({'query.estimated', 'query.started', 'query.completed', 'query.failed',
                     'query.timed_out', 'query.blocked', 'approval.requested',
                     'approval.decided', 'approval.cancelled'})
EVENTS = frozenset({'node.started', 'node.completed', 'run.status', 'input.required',
                    'result.ready', 'run.failed', 'approval.required'})
ERRORS = frozenset({'PERMISSION_DENIED', 'SENSITIVE_COLUMN_BLOCKED', 'PII_OUTPUT_BLOCKED',
                    'QUERY_TIMEOUT', 'QUERY_ERROR', 'QUERY_REJECTED', 'DB_CONNECTION_ERROR',
                    'MODEL_OUTPUT_INVALID', 'WORKER_ERROR', 'AGENT_ERROR', 'LOST_LEASE',
                    'NARRATION_FALLBACK', 'SUMMARY_FALLBACK', 'EXPLAIN_FAILED',
                    'MCP_CANCEL_UNSUPPORTED', 'CARTESIAN_JOIN_BLOCKED', 'UC03_PROVIDER_ERROR',
                    'APPROVAL_REQUIRED', 'EVAL_ERROR', 'SQL_PARSE_ERROR', 'UNKNOWN_TABLE',
                    'UNKNOWN_COLUMN', 'REVIEW_REQUEST_CHANGES', 'REVIEW_REJECTED', 'SCOPE_DENIED',
                    'AUDIT_UNAVAILABLE'})


def numeric(value):
    if type(value) in (int, float) and 0 <= value <= 1e15 and math.isfinite(value):
        return value
    return None


def known_stage(value):
    if not isinstance(value, str):
        return 'other'
    value = value.removesuffix('.completed')
    return value if value in STAGES else 'other'


def fingerprint(value):
    return value if isinstance(value, str) and re.fullmatch(r'[0-9a-f]{64}', value) else None


def opaque_id(value):
    if not isinstance(value, (str, UUID)):
        return None
    try:
        return str(UUID(str(value)))
    except ValueError:
        return None


def clean_span(raw):
    """Never persist arbitrary text, SQL, prompt, row data, IDs, or model responses."""
    stage = known_stage(raw.get('stage'))
    out = {'stage': stage}
    for name in ('duration_ms', 'attempts', 'row_count', 'review_round', 'review_findings'):
        value = numeric(raw.get(name))
        if value is not None:
            out[name] = value
    if raw.get('error_code'):
        code = raw['error_code']
        out['error_code'] = code if isinstance(code, str) and code in ERRORS else 'OTHER_ERROR'
    decision = raw.get('policy_decision')
    if isinstance(decision, str):
        if decision.startswith('deny') or decision == 'masking_policy_missing':
            out['policy_decision'] = 'deny'
        elif decision in ('allow', 'allow_masked'):
            out['policy_decision'] = decision
    if raw.get('review_verdict') in ('approve', 'request_changes'):
        out['review_verdict'] = raw['review_verdict']
    if isinstance(raw.get('role'), str) and raw['role'] in ROLES:
        out['role'] = raw['role']
    if isinstance(raw.get('skill'), str) and raw['skill'] in SKILLS:
        out['skill'] = raw['skill']
    if (digest := fingerprint(raw.get('sql_fingerprint'))) is not None:
        out['sql_fingerprint'] = digest
    if type(raw.get('execution_started')) is bool:
        out['execution_started'] = raw['execution_started']
    if isinstance(raw.get('tool'), str) and raw['tool'] in TOOLS:
        out['tool'] = raw['tool']
    if stage == 'llm.call':
        tokens = raw.get('tokens')
        if isinstance(tokens, dict):
            usage = {k: numeric(tokens.get(k)) for k in ('input_tokens', 'output_tokens', 'total_tokens')}
            if (all(type(v) is int for v in usage.values())
                    and usage['input_tokens'] + usage['output_tokens'] == usage['total_tokens']):
                out['tokens'] = usage
    return out


class Capture:
    """One worker job (including resume); buffer in memory to avoid nested DB locks."""
    def __init__(self, limit=512):
        self.limit = limit
        self.spans = []
        self.dropped = 0

    def record(self, raw):
        if len(self.spans) < self.limit:
            self.spans.append((datetime.now(timezone.utc), clean_span(raw)))
        else:
            self.dropped += 1

    def start(self):
        return trace_sink.set(self.record)

    def stop(self, token):
        trace_sink.reset(token)

    def finish(self, token, db, run_id):
        self.stop(token)
        if not self.spans and not self.dropped:
            return
        try:
            with db.connect() as conn:
                for stamp, span in self.spans:
                    conn.execute("""INSERT INTO audit_events(run_id,action,payload_safe,created_at)
                        VALUES(%s,'observability.span',%s,%s)""", (run_id, Jsonb(span), stamp))
                if self.dropped:
                    conn.execute("""INSERT INTO audit_events(run_id,action,payload_safe)
                        VALUES(%s,'observability.truncated',%s)""", (run_id, Jsonb({'dropped': self.dropped})))
        except Exception:
            # Observability is best effort; a telemetry failure must not alter the
            # business run, leak a driver error, or publish fabricated metrics.
            logging.getLogger('analytics.observability').warning('TRACE_PERSIST_FAILED')


def price(settings, key):
    try:
        return numeric(float(settings.get(key, 'nan')))
    except (ValueError, TypeError):
        return None


def usage(spans, settings, truncated=False):
    calls = [s for s in spans if s.get('stage') == 'llm.call']
    observed = [s['tokens'] for s in calls if s.get('tokens') is not None]
    totals = {k: sum(s[k] for s in observed) for k in ('input_tokens', 'output_tokens', 'total_tokens')} if observed else None
    pin = price(settings, 'OBS_INPUT_VND_PER_MILLION')
    pout = price(settings, 'OBS_OUTPUT_VND_PER_MILLION')
    cost = None
    if totals and len(calls) == len(observed) and not truncated and pin is not None and pout is not None:
        cost = (totals['input_tokens'] * pin + totals['output_tokens'] * pout) / 1e6
    return {'calls': len(calls), 'observed_calls': len(observed), 'tokens': totals,
            'estimated_cost_vnd': cost, 'truncated': truncated}


def run_view(row):
    return {'id': str(row['id']), 'mode': row['mode'], 'status': row['status'],
            'created_at': row['created_at'], 'started_at': row['started_at'],
            'finished_at': row['finished_at'], 'latency_ms': row['latency_ms'],
            'session_title': row.get('session_title'),
            'actor_id': str(row['requested_by']) if row.get('requested_by') else None,
            'actor_name': row.get('actor_name')}


RUN_COLUMNS = """r.id,r.mode,r.status,r.created_at,r.started_at,r.finished_at,
    CASE WHEN r.started_at IS NOT NULL AND r.finished_at IS NOT NULL
         THEN EXTRACT(EPOCH FROM (r.finished_at-r.started_at))::float*1000 END AS latency_ms,
    s.title AS session_title,r.requested_by,u.display_name AS actor_name"""


def overview(conn, settings, hours):
    summary = conn.execute("""SELECT count(*) AS total,
        count(*) FILTER (WHERE status='succeeded') AS succeeded,
        count(*) FILTER (WHERE status IN ('succeeded','failed','cancelled')) AS terminal,
        count(*) FILTER (WHERE status='waiting_approval') AS awaiting_approval,
        percentile_cont(0.95) WITHIN GROUP (ORDER BY EXTRACT(EPOCH FROM (finished_at-started_at))*1000)
          FILTER (WHERE started_at IS NOT NULL AND finished_at IS NOT NULL) AS latency_p95_ms
        FROM runs WHERE created_at >= now() - (%s * interval '1 hour')""", (hours,)).fetchone()
    recent = conn.execute(f"""SELECT {RUN_COLUMNS} FROM runs r
        LEFT JOIN sessions s ON s.id = r.session_id
        LEFT JOIN demo_users u ON u.id = r.requested_by
        WHERE r.created_at >= now() - (%s * interval '1 hour')
        ORDER BY r.created_at DESC,r.id DESC LIMIT 100""", (hours,)).fetchall()
    # Only aggregate approved, fixed metadata keys. No question or raw payload.
    error_rows = conn.execute("""SELECT payload_safe->>'tool' AS tool,count(*) AS errors
        FROM audit_events WHERE action='mcp.tool_call'
        AND created_at>=now()-(%s*interval '1 hour')
        AND payload_safe->>'error_code' IS NOT NULL AND payload_safe->>'tool'=ANY(%s)
        GROUP BY payload_safe->>'tool'""", (hours, sorted(TOOLS))).fetchall()
    direct_errors = conn.execute("""SELECT count(*) AS n FROM audit_events
        WHERE action IN ('query.failed','query.timed_out')
        AND created_at>=now()-(%s*interval '1 hour')""", (hours,)).fetchone()['n']
    blocked = conn.execute("""SELECT count(*) AS n FROM audit_events
        WHERE created_at>=now()-(%s*interval '1 hour')
        AND (action='query.blocked' OR
             (action='observability.span' AND payload_safe->>'policy_decision'='deny'))""", (hours,)).fetchone()['n']
    pending = conn.execute("""SELECT count(*) AS n FROM approvals
        WHERE status='pending' AND created_at>=now()-(%s*interval '1 hour')""", (hours,)).fetchone()['n']
    run_ids = [row['id'] for row in recent]
    by_run = {rid: [] for rid in run_ids}
    truncated = set()
    if run_ids:
        spans = conn.execute("""SELECT run_id,action,payload_safe FROM audit_events
            WHERE run_id=ANY(%s) AND action IN ('observability.span','observability.truncated')
            ORDER BY id""", (run_ids,)).fetchall()
        for row in spans:
            if row['action'] == 'observability.truncated':
                truncated.add(row['run_id'])
            else:
                by_run[row['run_id']].append(clean_span(row['payload_safe']))
    errors = [{'tool': 'mcp.' + row['tool'], 'errors': row['errors']} for row in error_rows]
    if direct_errors:
        # Logical query failures may include MCP-backed execution. Do not sum
        # these counts with MCP transport/tool errors.
        errors.append({'tool': 'query.execute (logical)', 'errors': direct_errors})
    errors.sort(key=lambda x: (-x['errors'], x['tool']))
    return {'window_hours': hours, 'total_runs': summary['total'],
            'terminal_runs': summary['terminal'], 'succeeded_runs': summary['succeeded'],
            'success_rate': summary['succeeded']/summary['terminal'] if summary['terminal'] else None,
            'latency_p95_ms': summary['latency_p95_ms'], 'blocked_decisions': blocked,
            'pending_approvals': pending, 'waiting_approval_runs': summary['awaiting_approval'],
            'tool_errors': errors,
            'runs': [{**run_view(r), **usage(by_run[r['id']], settings, r['id'] in truncated)} for r in recent]}


def audit_span(event):
    """Project only fixed audit metadata; no SQL text, argument values or arbitrary messages."""
    action, raw = event['action'], event['payload_safe']
    span = {'stage': action}
    if raw.get('error_code') or action in ('query.failed', 'query.timed_out', 'query.blocked'):
        code = raw.get('error_code')
        span['error_code'] = code if isinstance(code, str) and code in ERRORS else 'OTHER_ERROR'
    if (duration := numeric(raw.get('runtime_ms'))) is not None:
        span['duration_ms'] = duration
    if (digest := fingerprint(raw.get('sql_hash'))) is not None:
        span['sql_fingerprint'] = digest
    for key in ('query_ref', 'approval_id', 'selected_query_ref'):
        if (value := opaque_id(raw.get(key))) is not None:
            span[key] = value
    if (actor := opaque_id(event.get('actor_id'))) is not None:
        span['actor_id'] = actor
    if action == 'approval.decided' and raw.get('decision') in ('approve', 'reject', 'use_alternative'):
        span['decision'] = raw['decision']
    estimate = raw.get('estimate')
    if action == 'query.estimated' and isinstance(estimate, dict):
        for key in ('total_cost', 'estimated_rows'):
            if (value := numeric(estimate.get(key))) is not None:
                span[key] = value
    return span


def detail(conn, settings, rid):
    row = conn.execute(f"""SELECT {RUN_COLUMNS} FROM runs r
        LEFT JOIN sessions s ON s.id = r.session_id
        LEFT JOIN demo_users u ON u.id = r.requested_by
        WHERE r.id=%s""", (rid,)).fetchone()
    if not row:
        return None
    spans = []
    timeline = []
    truncated = False
    for event in conn.execute("""SELECT id,actor_id,action,payload_safe,created_at FROM audit_events
        WHERE run_id=%s AND action=ANY(%s) ORDER BY created_at,id LIMIT 2001""",
        (rid, sorted(ACTIONS | {'observability.span','observability.truncated'}))).fetchall():
        if event['action'] == 'observability.truncated':
            truncated = True
            continue
        raw = event['payload_safe']
        if event['action'] == 'observability.span':
            span = clean_span(raw)
            spans.append(span)
        else:
            span = audit_span(event)
        timeline.append({'timestamp': event['created_at'], 'source': 'audit', **span})
    for event in conn.execute("""SELECT event_id,type,created_at,payload_safe->>'node' AS node,
        payload_safe->'payload_safe'->>'status' AS status FROM run_events
        WHERE run_id=%s AND type=ANY(%s) ORDER BY event_id LIMIT 2001""",
        (rid, sorted(EVENTS))).fetchall():
        item = {'timestamp': event['created_at'], 'source': 'run_event', 'stage': event['type']}
        if event['node']:
            item['node'] = known_stage(event['node'])
        if event['status'] in STATUSES:
            item['status'] = event['status']
        timeline.append(item)
    timeline.sort(key=lambda x: x['timestamp'])
    truncated |= len(timeline) > 2000
    return {**run_view(row), **usage(spans, settings, truncated), 'timeline': timeline[:2000]}
