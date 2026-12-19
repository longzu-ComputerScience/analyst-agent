from analytics_backend.services.errors import ApiError
import hashlib
import json
from psycopg.types.json import Jsonb
from langgraph.types import Command
from analytics_backend.database.run_state import hydrate_run, load_state, save_state
from analytics_backend.database.repositories import event, safe_text
from analytics_db_tools.contracts import ToolError, CostAuthorization
from analytics_db_tools.executor_tool import json_value
from analytics_db_tools.explain_tool import cost_action, cost_limits
from analytics_db_tools.policy import load_policy
from .audit import audit
from .cost import QueryStore, display_sql, approval_graph, ApprovalPaused
from .checkpoints import EventCheckpointer


def require_approver(user):
    if user['role'] != 'data_admin' or 'approval:decide' not in user['scopes']:
        raise ApiError(403, 'FORBIDDEN', 'Tài khoản không có quyền phê duyệt.')


class ApprovalService:
    def __init__(self, db, settings, store=None, guard=None):
        self.db, self.settings, self.store, self.guard = db, settings, store or QueryStore(), guard
        self.cost_threshold, self.scan_threshold = cost_limits(settings.values)
        self.policy_version = hashlib.sha256(json.dumps(load_policy(), sort_keys=True).encode()).hexdigest()
        self.resume_bindings = {}

    def _run(self, conn, rid):
        if self.guard:
            self.guard(conn)
        row = conn.execute('SELECT * FROM runs WHERE id=%s FOR UPDATE', (rid,)).fetchone()
        if not row or row['cancel_requested_at'] or row['status'] not in ('running', 'queued'):
            raise ToolError('RUN_NOT_EXECUTABLE')
        return row

    def resume_sql(self, rid, principal, *, fingerprint=None):
        with self.db.connect() as conn:
            row = conn.execute('''SELECT a.*, q.explain_summary, q.protected_sql_ref
                FROM approvals a JOIN query_executions q ON q.id::text=a.query_ref AND q.run_id=a.run_id
                WHERE a.run_id=%s AND (%s::text IS NULL OR a.sql_hash=%s)
                ORDER BY a.created_at DESC LIMIT 1''', (rid, fingerprint, fingerprint)).fetchone()
            if not row:
                # A crash after claiming an execution must never regenerate and rerun it.
                if conn.execute("SELECT 1 FROM query_executions WHERE run_id=%s AND status='running'", (rid,)).fetchone():
                    raise ToolError('EXECUTION_UNCERTAIN')
                return None
            if row['versions'].get('principal') != principal.model_dump():
                raise ToolError('PERMISSION_DENIED')
            if row['versions'].get('policy') != self.policy_version:
                raise ToolError('POLICY_CHANGED')
            if row['status'] == 'rejected':
                raise ToolError('QUERY_REJECTED')
            chosen = row['explain_summary'].get('selected_query_ref', row['query_ref'])
            query = conn.execute('SELECT * FROM query_executions WHERE id=%s AND run_id=%s',
                (chosen, rid)).fetchone()
            if not query or query['status'] not in ('prepared', 'approved'):
                raise ToolError('EXECUTION_UNCERTAIN')
            try:
                exact_sql = self.store.get(query['protected_sql_ref'])
                if hashlib.sha256(exact_sql.encode()).hexdigest() != query['sql_hash']:
                    raise ValueError('QUERY_SNAPSHOT_INVALID')
                self.resume_bindings[rid] = (str(query['id']), query['sql_hash'])
                return self.store.get(query['explain_summary']['source_ref'])
            except (OSError, ValueError, KeyError):
                raise ToolError('QUERY_SNAPSHOT_INVALID') from None

    def authorize(self, query, rid, principal, estimate, source_sql, alternatives=()):
        binding = self.resume_bindings.get(rid)
        if binding and binding[1] != query.fingerprint:
            raise ToolError('QUERY_SNAPSHOT_CHANGED')
        action = cost_action(estimate, self.cost_threshold, self.scan_threshold)
        ref, source_ref = self.store.put(query.sql), self.store.put(source_sql)
        step = 'sql:' + query.fingerprint
        with self.db.connect() as conn:
            self._run(conn, rid)
            current = conn.execute('SELECT * FROM demo_users WHERE id=%s AND enabled', (principal.actor_id,)).fetchone()
            from analytics_db_tools.policy import principal_from_user
            if not current or principal_from_user(current) != principal:
                raise ToolError('PERMISSION_DENIED')
            snapshot = conn.execute('SELECT * FROM query_executions WHERE run_id=%s AND sql_hash=%s ORDER BY created_at LIMIT 1',
                (rid, query.fingerprint)).fetchone()
            if snapshot and snapshot['status'] not in ('prepared', 'approved', 'succeeded'):
                raise ToolError('EXECUTION_UNCERTAIN')
            if binding and (not snapshot or str(snapshot['id']) != binding[0]):
                raise ToolError('QUERY_SNAPSHOT_CHANGED')
            if not snapshot:
                summary = {**estimate, 'source_ref': source_ref, 'cost_threshold': self.cost_threshold,
                    'principal': principal.model_dump(), 'policy_version': self.policy_version,
                    'reason': 'Chi phí hoặc số dòng quét ước tính vượt ngưỡng.', 'alternatives': []}
                snapshot = conn.execute('''INSERT INTO query_executions(run_id,step_key,sql_safe,protected_sql_ref,sql_hash,explain_summary)
                    VALUES(%s,%s,%s,%s,%s,%s) RETURNING *''',
                    (rid, step, display_sql(query.sql), ref, query.fingerprint, Jsonb(summary))).fetchone()
                for candidate, source, alt_estimate in alternatives:
                    alt_ref = self.store.put(candidate.sql)
                    alt_summary = {**alt_estimate, 'source_ref': self.store.put(source),
                        'principal': principal.model_dump(), 'cost_threshold': self.cost_threshold}
                    alternative = conn.execute('''INSERT INTO query_executions(run_id,step_key,sql_safe,protected_sql_ref,sql_hash,explain_summary)
                        VALUES(%s,%s,%s,%s,%s,%s) ON CONFLICT(run_id,step_key) DO UPDATE SET step_key=EXCLUDED.step_key RETURNING *''',
                        (rid, 'alt:' + candidate.fingerprint, display_sql(candidate.sql), alt_ref, candidate.fingerprint, Jsonb(alt_summary))).fetchone()
                    summary['alternatives'].append(dict(alternative_id=str(alternative['id']),
                        title='Giới hạn kết quả tối đa 100 dòng (có thể thiếu dữ liệu).',
                        estimated_cost=alt_estimate['total_cost'], sql_safe=alternative['sql_safe']))
                conn.execute('UPDATE query_executions SET explain_summary=%s WHERE id=%s', (Jsonb(summary), snapshot['id']))
                snapshot['explain_summary'] = summary
                audit(conn, principal.actor_id, rid, 'query.estimated', query_ref=str(snapshot['id']),
                      sql_hash=query.fingerprint, estimate=estimate)
            approval = conn.execute('SELECT * FROM approvals WHERE run_id=%s AND query_ref=%s ORDER BY created_at DESC LIMIT 1',
                (rid, str(snapshot['id']))).fetchone()
            # An alternative is authorized only by the decision for its original query.
            if not approval:
                approval = conn.execute("""SELECT * FROM approvals WHERE run_id=%s AND status='alternative'
                    AND EXISTS (SELECT 1 FROM query_executions q WHERE q.id::text=approvals.query_ref
                        AND q.explain_summary->>'selected_query_ref'=%s)""", (rid, str(snapshot['id']))).fetchone()
            if approval:
                if approval['versions'].get('policy') != self.policy_version:
                    raise ToolError('POLICY_CHANGED')
                if approval['status'] == 'alternative' and str(approval['query_ref']) == str(snapshot['id']):
                    raise ToolError('APPROVAL_QUERY_MISMATCH')
            if action == 'block':
                conn.execute("UPDATE query_executions SET status='blocked' WHERE id=%s", (snapshot['id'],))
                audit(conn, principal.actor_id, rid, 'query.blocked', sql_hash=query.fingerprint, reason='CARTESIAN_JOIN_BLOCKED')
            elif approval and approval['status'] == 'rejected':
                action = 'rejected'
            elif action == 'allow' or approval and approval['status'] in ('approved', 'alternative'):
                if snapshot['explain_summary']['principal'] != principal.model_dump():
                    raise ToolError('PERMISSION_DENIED')
                conn.execute("UPDATE query_executions SET status='running' WHERE id=%s", (snapshot['id'],))
                audit(conn, principal.actor_id, rid, 'query.started', sql_hash=query.fingerprint, query_ref=str(snapshot['id']))
                approved = approval
                action = 'execute'
            else:
                if not approval:
                    approval = conn.execute('''INSERT INTO approvals(run_id,query_ref,sql_hash,versions,estimated_cost,estimated_rows,requested_by)
                        VALUES(%s,%s,%s,%s,%s,%s,%s) RETURNING *''',
                        (rid, str(snapshot['id']), query.fingerprint,
                         Jsonb({'principal': principal.model_dump(), 'policy': self.policy_version}),
                         estimate['total_cost'], estimate['estimated_rows'], principal.actor_id)).fetchone()
                    audit(conn, principal.actor_id, rid, 'approval.requested', approval_id=str(approval['id']), sql_hash=query.fingerprint)
        if action == 'block':
            raise ToolError('CARTESIAN_JOIN_BLOCKED')
        if action == 'rejected':
            raise ToolError('QUERY_REJECTED')
        checkpoint_scope = str(approved['query_ref']) if action == 'execute' and approved else str(snapshot['id'])
        graph = approval_graph(EventCheckpointer(self.db, self.guard, scope=checkpoint_scope))
        config = {'configurable': {'thread_id': rid}}
        if action == 'execute':
            if approved:
                saved = graph.get_state(config)
                if saved.next:
                    graph.invoke(Command(resume={'approval_id': str(approved['id'])}), config)
            self.resume_bindings.pop(rid, None)
            return CostAuthorization.issue(query, preview=snapshot['step_key'].startswith('alt:'))
        existing = graph.get_state(config)
        paused = graph.invoke(None if existing.next else
            {'approval_id': str(approval['id']), 'query_ref': str(snapshot['id'])}, config)
        if not paused.get('__interrupt__'):
            raise ToolError('APPROVAL_CHECKPOINT_INVALID')
        with self.db.connect() as conn:
            run = self._run(conn, rid)
            stored = hydrate_run(conn, run)['uc01']
            stored['interaction'] = {'kind': 'approval', 'interaction_id': str(approval['id']),
                'payload': {'approval_id': str(approval['id']), 'cost': estimate['total_cost'],
                    'sql_safe': snapshot['sql_safe'], 'cost_threshold': self.cost_threshold,
                    'estimated_rows': estimate['estimated_rows'],
                    'reason': snapshot['explain_summary']['reason']}}
            save_state(conn, rid, stored)
            conn.execute("UPDATE runs SET status='waiting_approval' WHERE id=%s", (rid,))
            event(conn, rid, 'approval.required', approval_id=str(approval['id']), status='waiting_approval')
        raise ApprovalPaused()

    def completed(self, rid, query, result):
        with self.db.connect() as conn:
            self._run(conn, rid)
            status = 'succeeded' if result.success else 'timed_out' if result.error_code == 'QUERY_TIMEOUT' else 'failed'
            conn.execute("UPDATE query_executions SET status=%s,finished_at=now() WHERE run_id=%s AND sql_hash=%s AND status='running'",
                         (status, rid, query.fingerprint))
            audit(conn, None, rid, 'query.' + ('completed' if result.success else 'timed_out' if status == 'timed_out' else 'failed'),
                  sql_hash=query.fingerprint, error_code=result.error_code, runtime_ms=result.execution_time_ms)

    def list(self, user):
        require_approver(user)
        with self.db.connect() as conn:
            rows = conn.execute('''SELECT a.*,q.sql_safe,q.explain_summary,r.session_id,r.question
                FROM approvals a JOIN runs r ON r.id=a.run_id
                JOIN query_executions q ON q.id::text=a.query_ref AND q.run_id=a.run_id
                ORDER BY a.created_at DESC LIMIT 200''').fetchall()
            items = []
            for a in rows:
                summary = a['explain_summary']
                decision = None if a['status'] == 'pending' else dict(
                    decision={'approved': 'approve', 'rejected': 'reject', 'alternative': 'use_alternative'}[a['status']],
                    reason=a['reason'])
                if decision and a['status'] == 'alternative':
                    decision['alternative_id'] = summary.get('selected_query_ref')
                items.append(json_value(dict(approval_id=str(a['id']), run_id=str(a['run_id']),
                    session_id=str(a['session_id']), title='Yêu cầu truy vấn', requested_by=str(a['requested_by']),
                    created_at=a['created_at'], status='approved' if a['status'] == 'alternative' else a['status'],
                    sql_safe=a['sql_safe'], reason=summary.get('reason', ''), estimated_cost=a['estimated_cost'],
                    estimated_rows=a['estimated_rows'], cost_threshold=summary['cost_threshold'],
                    alternatives=summary.get('alternatives', []), decision=decision,
                    decided_by=str(a['decided_by']) if a['decided_by'] else None, decided_at=a['decided_at'])))
            return items

    def decide(self, user, aid, body, key):
        require_approver(user)
        if not key or len(key) > 255:
            raise ApiError(422, 'IDEMPOTENCY_KEY_REQUIRED', 'Cần Idempotency-Key hợp lệ.')
        route = '/approvals/' + aid + '/decision'
        digest = hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest()
        with self.db.connect() as conn:
            # Serialize all requests from one actor, then lock run before approval.
            current_user = conn.execute('SELECT * FROM demo_users WHERE id=%s AND enabled FOR UPDATE', (user['id'],)).fetchone()
            if not current_user:
                raise ApiError(403, 'FORBIDDEN', 'Tài khoản không còn hoạt động.')
            require_approver(current_user)
            previous = conn.execute('SELECT * FROM idempotency_records WHERE actor_id=%s AND route=%s AND key=%s',
                (user['id'], route, key)).fetchone()
            if previous:
                if previous['payload_hash'] != digest:
                    raise ApiError(409, 'IDEMPOTENCY_CONFLICT', 'Khóa đã được dùng cho nội dung khác.')
                return previous['response_ref']
            found = conn.execute('SELECT run_id FROM approvals WHERE id=%s', (aid,)).fetchone()
            if not found:
                raise ApiError(404, 'NOT_FOUND', 'Không tìm thấy yêu cầu.')
            run = conn.execute('SELECT * FROM runs WHERE id=%s FOR UPDATE', (found['run_id'],)).fetchone()
            approval = conn.execute('SELECT * FROM approvals WHERE id=%s FOR UPDATE', (aid,)).fetchone()
            if approval['status'] != 'pending' or run['status'] != 'waiting_approval' or run['cancel_requested_at']:
                raise ApiError(409, 'APPROVAL_CONFLICT', 'Yêu cầu không còn chờ duyệt.')
            query = conn.execute('SELECT * FROM query_executions WHERE id::text=%s AND run_id=%s',
                (approval['query_ref'], run['id'])).fetchone()
            summary = query['explain_summary']
            choice = body['decision']
            selected = approval['query_ref']
            if choice == 'use_alternative':
                selected = body.get('alternative_id')
                if selected not in [a['alternative_id'] for a in summary.get('alternatives', [])]:
                    raise ApiError(422, 'INVALID_ALTERNATIVE', 'Phương án không thuộc yêu cầu.')
            summary['selected_query_ref'] = selected
            conn.execute('UPDATE query_executions SET explain_summary=%s WHERE id=%s', (Jsonb(summary), query['id']))
            status = {'approve': 'approved', 'reject': 'rejected', 'use_alternative': 'alternative'}[choice]
            conn.execute('UPDATE approvals SET status=%s,decided_by=%s,decided_at=now(),reason=%s WHERE id=%s',
                (status, user['id'], safe_text(body.get('reason') or ''), aid))
            audit(conn, user['id'], run['id'], 'approval.decided', approval_id=aid,
                  decision=choice, selected_query_ref=selected, sql_hash=approval['sql_hash'])
            conn.execute("UPDATE runs SET status='queued' WHERE id=%s", (run['id'],))
            stored = load_state(conn, run['id'])
            stored['interaction'] = None
            save_state(conn, run['id'], stored)
            conn.execute("INSERT INTO run_jobs(run_id,operation) VALUES(%s,'resume')", (run['id'],))
            event(conn, run['id'], 'run.status', status='queued')
            response = dict(approval_id=aid, run_id=str(run['id']), status='queued')
            conn.execute('''INSERT INTO idempotency_records(actor_id,route,key,payload_hash,response_ref,expires_at)
                VALUES(%s,%s,%s,%s,%s,now()+interval '24 hours')''', (user['id'], route, key, digest, Jsonb(response)))
            return response
