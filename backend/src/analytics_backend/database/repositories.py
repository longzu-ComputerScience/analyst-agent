import base64
import hashlib
import json
from datetime import datetime
from uuid import uuid4, UUID
from psycopg.types.json import Jsonb
from analytics_db_tools.output_safety import CONTACT
from analytics_db_tools.executor_tool import json_value
from analytics_db_tools.policy import principal_from_user
from analytics_backend.services.errors import ApiError, not_found
from pydantic import ValidationError
from analytics_backend.agents.business_report.periods import normalize
from analytics_backend.agents.business_report.policy import api_authorize
from analytics_backend.schemas.uc11 import ReportOptions
from . import checkpoints
from .run_state import append_event, hydrate_run, save_state
from analytics_backend.agents.text_to_sql.answer_text import column_labels
from analytics_backend.agents.insights.report import render_insights
from analytics_backend.services.sql_display import format_sql

ACTIVE = ('queued', 'running', 'waiting_input', 'waiting_approval')
DEFAULT_SESSION_TITLE = 'Hỏi đáp mới'


def safe_text(text):
    return CONTACT.sub('[đã ẩn liên hệ]', text)


def event(conn, run_id, kind, node=None, **payload):
    body = {'node': node, 'message_safe': kind, 'payload_safe': payload}
    append_event(conn, run_id, kind, body)


PIN_JOIN = '''LEFT JOIN LATERAL (
    SELECT (a.payload_safe->>'pinned')::boolean AS pinned FROM audit_events a
    WHERE a.actor_id=s.user_id AND a.action='session.pin' AND a.target_ref=s.id::text
    ORDER BY a.id DESC LIMIT 1
) pin ON TRUE'''


def session_view(row):
    return json_value(dict(session_id=str(row['id']), owner_id=str(row['user_id']), title=row['title'] or DEFAULT_SESSION_TITLE,
        pinned=row.get('pinned', False), report_only=bool(row.get('report_only', False)),
        created_at=row['created_at'], updated_at=row['updated_at'], active_run_id=row.get('active_run_id')))


def run_view(row, request_id):
    answer = row['answer']
    if answer and answer.get('sql'):
        answer = {**answer, 'sql': format_sql(answer['sql'])}
    result = {('assistant_message' if 'kind' in answer else 'sql_answer'): answer} if answer else None
    if answer and answer.get('review_report') is not None:
        result['review_report'] = answer['review_report']
    root = row['uc01'].get('root_cause') or {}
    if row['mode'] == 'root_cause' and root.get('result'):
        rc = dict(root['result'])
        rc['steps'] = [{**s, 'sql': format_sql(s['sql']) if s.get('sql') else None} for s in rc.get('steps', [])]
        result = {'root_cause': rc}
    return json_value(dict(request_id=request_id, session_id=str(row['session_id']), run_id=str(row['id']),
        mode=row['mode'], status=row['status'], question=row['question'], options=row['uc01'].get('options', {}),
        created_at=row['created_at'], cancel_requested_at=row['cancel_requested_at'],
        current_node=row['uc01'].get('graph', {}).get('node'),
        plan=root.get('steps') if row['mode'] == 'root_cause' else None,
        result=result,
        interaction=row['uc01'].get('interaction'), error=row['error_safe']))


ROOT_CAUSE_OPTIONS = {'auto_approve_plan': bool, 'max_depth': int, 'max_queries': int}


def root_cause_options(options):
    """Whitelist for UC-05; limits can only be tightened, never raised past the design caps."""
    unknown = set(options) - set(ROOT_CAUSE_OPTIONS)
    if unknown:
        raise ApiError(422, 'OPTIONS_NOT_SUPPORTED', 'Tùy chọn phân tích không được hỗ trợ.')
    clean = {}
    for key, kind in ROOT_CAUSE_OPTIONS.items():
        if key not in options:
            continue
        value = options[key]
        if type(value) is not kind or (kind is int and not (1 <= value <= (4 if key == 'max_depth' else 20))) \
                or (key == 'max_queries' and value < 2):
            raise ApiError(422, 'OPTIONS_NOT_SUPPORTED', 'Giá trị tùy chọn phân tích không hợp lệ.')
        clean[key] = value
    return clean


class Repository:
    def __init__(self, db):
        self.db = db

    def owned_session(self, conn, session_id, actor, lock=False):
        row = conn.execute(f'''SELECT s.*,COALESCE(pin.pinned,false) AS pinned FROM sessions s {PIN_JOIN}
            WHERE s.id=%s AND s.user_id=%s AND s.status='active' ''' + (' FOR UPDATE OF s' if lock else ''), (session_id, actor)).fetchone()
        if not row:
            raise not_found()
        return row

    def owned_run(self, conn, run_id, actor, lock=False):
        row = conn.execute('''SELECT r.* FROM runs r JOIN sessions s ON s.id=r.session_id
            WHERE r.id=%s AND r.requested_by=%s AND s.user_id=%s AND s.status='active' ''' + ('FOR UPDATE OF r' if lock else ''), (run_id, actor, actor)).fetchone()
        if not row:
            raise not_found()
        return hydrate_run(conn, row)

    def authorized_run_view(self, conn, row, actor, request_id):
        snapshot = row['uc01'].get('graph', {}).get('principal_snapshot')
        source = row.get('insight_source')
        has_root_cause = bool((row['uc01'].get('root_cause') or {}).get('result'))
        if (row['answer'] or has_root_cause) and (snapshot or source):
            user = conn.execute('SELECT * FROM demo_users WHERE id=%s AND enabled', (actor,)).fetchone()
            current = principal_from_user(user).model_dump() if user else None
            if not current or current != snapshot or (source and current != source['scope_snapshot']):
                raise ApiError(403, 'PERMISSION_DENIED', 'Phạm vi tài khoản đã thay đổi; hãy chạy lại câu hỏi.')
        view = run_view(row, request_id)
        report = row['uc01'].get('uc11', {})
        if row['status'] == 'succeeded' and row['mode'] == 'business_report' and report.get('result_ref'):
            user = conn.execute('SELECT * FROM demo_users WHERE id=%s AND enabled', (actor,)).fetchone()
            if not user:
                raise ApiError(403, 'PERMISSION_DENIED', 'Tài khoản không còn hoạt động.')
            current = principal_from_user(user)
            requested = row['uc01']['options']['requested_scope']
            api_authorize(current, requested)
            if current.model_dump() != report['principal']:
                raise ApiError(403, 'PERMISSION_DENIED', 'Phạm vi tài khoản đã thay đổi.')
            view['result'] = {'business_report': checkpoints.get(conn, report['result_ref'])}
        if source and view['result']:
            if source['expired']:
                view['result']['insight_report_status'] = 'expired'
            else:
                report = render_insights(row['uc01']['uc03']['plan'], source['columns_json'], source['rows_safe'])
                if report is not None:
                    view['result']['insight_report'] = report
        return view

    def sessions(self, actor, limit, cursor):
        args = [actor]
        where = ''
        if cursor:
            try:
                pinned, updated, sid = json.loads(base64.urlsafe_b64decode(cursor.encode()))
                if type(pinned) is not bool:
                    raise ValueError()
                datetime.fromisoformat(updated)
                UUID(sid)
            except Exception:
                raise ApiError(422, 'INVALID_CURSOR', 'Cursor không hợp lệ.') from None
            where = 'AND (COALESCE(pin.pinned,false),s.updated_at,s.id)<(%s,%s,%s)'
            args.extend((pinned, updated, sid))
        args.append(limit+1)
        with self.db.connect() as conn:
            rows = conn.execute(f'''SELECT s.*,COALESCE(pin.pinned,false) AS pinned,
                NOT EXISTS (SELECT 1 FROM runs r WHERE r.session_id=s.id AND r.mode<>'business_report') AS report_only
                FROM sessions s {PIN_JOIN} WHERE s.user_id=%s AND s.status='active'
                AND EXISTS (SELECT 1 FROM runs r WHERE r.session_id=s.id) {where}
                ORDER BY COALESCE(pin.pinned,false) DESC,s.updated_at DESC,s.id DESC LIMIT %s''', args).fetchall()
        next_cursor = None
        if len(rows) > limit:
            last = rows[limit-1]
            next_cursor = base64.urlsafe_b64encode(json.dumps([last['pinned'], last['updated_at'].isoformat(), str(last['id'])]).encode()).decode()
        return {'items': [session_view(r) for r in rows[:limit]], 'next_cursor': next_cursor}

    def create_session(self, actor, title):
        title = safe_text((title or '').strip()) or DEFAULT_SESSION_TITLE
        with self.db.connect() as conn:
            row = conn.execute('INSERT INTO sessions(user_id,title) VALUES(%s,%s) RETURNING *', (actor, title)).fetchone()
        return session_view(row)

    def session(self, actor, sid, request_id):
        with self.db.connect() as conn:
            row = self.owned_session(conn, sid, actor)
            runs, hidden_reports = [], set()
            for run in conn.execute('SELECT * FROM runs WHERE session_id=%s ORDER BY created_at,id', (sid,)).fetchall():
                try:
                    runs.append(self.authorized_run_view(conn, hydrate_run(conn, run), actor, request_id))
                except ApiError as exc:
                    if run['mode'] != 'business_report' or exc.code != 'PERMISSION_DENIED':
                        raise
                    hidden_reports.add(run['id'])
            messages = [message for message in conn.execute(
                'SELECT * FROM messages WHERE session_id=%s ORDER BY created_at,id', (sid,)).fetchall()
                if message['run_id'] not in hidden_reports]
        active = next((r['run_id'] for r in reversed(runs) if r['status'] in ACTIVE), None)
        return {**session_view(row), 'active_run_id': active,
            'messages': [json_value({'id': str(m['id']), 'role': m['role'], 'content_safe': m['content_safe'], 'run_id': str(m['run_id']) if m['run_id'] else None, 'created_at': m['created_at']}) for m in messages],
            'runs': runs}

    def update_session(self, actor, sid, update):
        with self.db.connect() as conn:
            row = self.owned_session(conn, sid, actor, lock=True)
            pinned = update.get('pinned', row['pinned'])
            if 'pinned' in update:
                conn.execute("INSERT INTO audit_events(actor_id,action,target_ref,payload_safe) VALUES(%s,'session.pin',%s,%s)",
                             (actor, sid, Jsonb({'pinned': pinned})))
            row = conn.execute('UPDATE sessions SET title=%s,updated_at=now() WHERE id=%s RETURNING *',
                (safe_text(update.get('title', row['title']) or DEFAULT_SESSION_TITLE), sid)).fetchone()
            row['pinned'] = pinned
        return session_view(row)

    def delete_session(self, actor, sid):
        with self.db.connect() as conn:
            self.owned_session(conn, sid, actor, lock=True)
            if conn.execute('SELECT 1 FROM runs WHERE session_id=%s AND status=ANY(%s)', (sid, list(ACTIVE))).fetchone():
                raise ApiError(409, 'SESSION_BUSY', 'Hãy dừng lượt đang xử lý trước khi xóa phiên.')
            conn.execute("UPDATE sessions SET status='archived',updated_at=now() WHERE id=%s", (sid,))

    def create_run(self, actor, sid, body, key, request_id):
        if body.mode not in ('chat', 'root_cause', 'business_report'):
            raise ApiError(422, 'MODE_NOT_IMPLEMENTED', 'Chế độ này chưa được hỗ trợ.')
        options = root_cause_options(body.options) if body.mode == 'root_cause' else body.options
        if not key or len(key) > 255:
            raise ApiError(422, 'IDEMPOTENCY_KEY_REQUIRED', 'Cần Idempotency-Key hợp lệ.')
        route = f'/sessions/{sid}/runs'
        digest = hashlib.sha256(json.dumps(body.model_dump(), sort_keys=True, ensure_ascii=False).encode()).hexdigest()
        with self.db.connect() as conn:
            self.owned_session(conn, sid, actor, lock=True)
            record = conn.execute('SELECT * FROM idempotency_records WHERE actor_id=%s AND route=%s AND key=%s', (actor, route, key)).fetchone()
            if record:
                if record['payload_hash'] != digest:
                    raise ApiError(409, 'IDEMPOTENCY_CONFLICT', 'Khóa này đã dùng cho nội dung khác.')
                return record['response_ref']
            report_state = {}
            if body.mode == 'business_report':
                try:
                    parsed = ReportOptions.model_validate(options)
                    normalize(parsed.period)
                except (ValidationError, ValueError):
                    raise ApiError(422, 'INVALID_REPORT_OPTIONS', 'Kỳ hoặc phạm vi báo cáo không hợp lệ.') from None
                user = conn.execute('SELECT * FROM demo_users WHERE id=%s AND enabled', (actor,)).fetchone()
                if not user:
                    raise ApiError(403, 'PERMISSION_DENIED', 'Tài khoản không còn hoạt động.')
                principal = principal_from_user(user)
                api_authorize(principal, parsed.requested_scope)
                options = parsed.model_dump(mode='json')
                report_state['uc11'] = {'principal': principal.model_dump()}
            if conn.execute('SELECT 1 FROM runs WHERE session_id=%s AND status=ANY(%s)', (sid, list(ACTIVE))).fetchone():
                raise ApiError(409, 'SESSION_BUSY', 'Phiên đang có một lượt chưa kết thúc.')
            if body.mode == 'chat' and options:
                raise ApiError(422, 'OPTIONS_NOT_SUPPORTED', 'UC1 chưa hỗ trợ tùy chọn bổ sung.')
            row = conn.execute('''INSERT INTO runs(session_id,requested_by,question,mode,policy_version)
                VALUES(%s,%s,%s,%s,'1.0.0') RETURNING *''', (sid, actor, safe_text(body.question), body.mode)).fetchone()
            rid = row['id']
            if options:
                save_state(conn, rid, {'version': 1, 'graph': {}, 'options': options, **report_state})
            conn.execute('INSERT INTO messages(session_id,run_id,role,content_safe) VALUES(%s,%s,\'user\',%s)', (sid, rid, safe_text(body.question)))
            conn.execute("INSERT INTO run_jobs(run_id,operation) VALUES(%s,'start')", (rid,))
            conn.execute('UPDATE sessions SET updated_at=now() WHERE id=%s', (sid,))
            event(conn, rid, 'run.status', status='queued')
            response = run_view(hydrate_run(conn, row), request_id)
            conn.execute('''INSERT INTO idempotency_records(actor_id,route,key,payload_hash,response_ref,expires_at)
                VALUES(%s,%s,%s,%s,%s,now()+interval '24 hours')''', (actor, route, key, digest, Jsonb(response)))
            return response

    def run(self, actor, rid, request_id):
        with self.db.connect() as conn:
            row = self.owned_run(conn, rid, actor)
            return self.authorized_run_view(conn, row, actor, request_id)

    def cancel(self, actor, rid):
        with self.db.connect() as conn:
            row = self.owned_run(conn, rid, actor, lock=True)
            if row['status'] in ACTIVE:
                conn.execute('UPDATE runs SET cancel_requested_at=COALESCE(cancel_requested_at,now()) WHERE id=%s', (rid,))
                # A waiting_input run has no current job; wake a worker to confirm cancellation.
                if row['status'] in ('waiting_input', 'waiting_approval'):
                    conn.execute("UPDATE runs SET status='queued' WHERE id=%s", (rid,))
                    conn.execute("INSERT INTO run_jobs(run_id,operation) VALUES(%s,'cancel')", (rid,))
                event(conn, rid, 'run.status', cancel_requested=True)

    def submit_input(self, actor, rid, body, request_id):
        with self.db.connect() as conn:
            row = self.owned_run(conn, rid, actor, lock=True)
            stored = row['uc01']
            interaction = stored.get('interaction')
            if row['cancel_requested_at'] or row['status'] != 'waiting_input' or not interaction or interaction['interaction_id'] != body.interaction_id:
                raise ApiError(409, 'INTERACTION_CONFLICT', 'Tương tác không còn chờ phản hồi.')
            state = stored.setdefault('graph', {})
            if interaction['kind'] == 'plan_review':
                answer_text = self._review_plan(conn, row, actor, body)
            elif body.plan_patch is not None:
                raise ApiError(422, 'PLAN_PATCH_NOT_EXPECTED', 'Lượt này không chờ duyệt kế hoạch.')
            elif not body.answer:
                raise ApiError(422, 'VALIDATION_ERROR', 'Cần nội dung trả lời.')
            else:
                answer_text = safe_text(body.answer)
            if interaction['kind'] == 'memory_confirmation':
                if body.memory_action is None or not state.get('pending_memories'):
                    raise ApiError(422, 'MEMORY_DECISION_REQUIRED', 'Hãy chọn cập nhật hoặc giữ nguyên bộ nhớ.')
                state['memory_choices'] = {'action': body.memory_action, 'pending': state['pending_memories']}
                answer_text = 'Cập nhật sở thích đã đề xuất.' if body.memory_action == 'replace' else 'Giữ nguyên bộ nhớ hiện tại.'
            elif interaction['kind'] != 'plan_review':
                if body.memory_action is not None:
                    raise ApiError(422, 'INVALID_MEMORY_DECISION', 'Lượt này không chờ xác nhận thay đổi bộ nhớ.')
                clarification = (state.get('clarification', '') + '\n' + answer_text).strip()
                if len(clarification) > 8000:
                    raise ApiError(422, 'VALIDATION_ERROR', 'Tổng thông tin làm rõ không được quá 8.000 ký tự.')
                state['clarification'] = clarification
            stored['interaction'] = None
            save_state(conn, rid, stored)
            conn.execute("UPDATE runs SET status='queued' WHERE id=%s", (rid,))
            conn.execute("INSERT INTO run_jobs(run_id,operation) VALUES(%s,'resume')", (rid,))
            conn.execute("INSERT INTO messages(session_id,run_id,role,content_safe) VALUES(%s,%s,'user',%s)", (row['session_id'], rid, answer_text))
            event(conn, rid, 'run.status', status='queued')
            row = conn.execute('SELECT * FROM runs WHERE id=%s', (rid,)).fetchone()
            return run_view(hydrate_run(conn, row), request_id)

    def _review_plan(self, conn, row, actor, body):
        """UC-05 plan review: validate the user's edit against the whitelist for their role."""
        from analytics_backend.agents.root_cause.plan import Plan, PlanError, allowed_dimensions, apply_patch
        from analytics_backend.agents.root_cause.dimensions import DIMENSIONS
        from analytics_backend.database import checkpoints
        from analytics_backend.approvals.audit import audit
        if body.plan_patch is None:
            raise ApiError(422, 'PLAN_PATCH_REQUIRED', 'Hãy gửi danh sách chiều phân tích.')
        stored = row['uc01']
        reference = (stored.get('root_cause') or {}).get('plan_ref')
        user = conn.execute('SELECT * FROM demo_users WHERE id=%s AND enabled', (actor,)).fetchone()
        if not reference or not user:
            raise ApiError(409, 'INTERACTION_CONFLICT', 'Kế hoạch không còn chờ duyệt.')
        plan = Plan.model_validate(checkpoints.get(conn, reference))
        role = principal_from_user(user).role
        try:
            apply_patch(plan, body.plan_patch.dimensions, allowed_dimensions(plan.metric, role, plan.scope))
        except PlanError as exc:
            raise ApiError(422, exc.code, 'Kế hoạch chứa chiều không hợp lệ hoặc ngoài quyền.') from None
        stored['root_cause']['plan_ref'] = checkpoints.put(conn, row['id'], 'uc05.plan', plan.model_dump())
        stored['root_cause']['steps'] = [s.model_dump(include={'step_id', 'dimension', 'status', 'description'})
                                         for s in plan.steps]
        if plan.edited_by_user:
            audit(conn, actor, row['id'], 'plan.edited', dimensions=body.plan_patch.dimensions)
        return 'Duyệt kế hoạch: ' + ' → '.join(DIMENSIONS[d].label for d in body.plan_patch.dimensions)

    def result(self, actor, result_id, principal):
        with self.db.connect() as conn:
            row = conn.execute('''SELECT x.*,r.id AS rid FROM results x JOIN runs r ON r.id=x.run_id
                JOIN sessions s ON s.id=r.session_id WHERE x.id=%s AND x.owner_id=%s AND s.user_id=%s
                AND s.status='active' ''', (result_id, actor, actor)).fetchone()
            if not row:
                raise not_found()
            now = conn.execute('SELECT now() AS t').fetchone()['t']
            if row['expires_at'] <= now:
                raise ApiError(410, 'RESULT_EXPIRED', 'Kết quả đã hết hạn.')
            snapshot = row['scope_snapshot']
            if snapshot != principal.model_dump():
                raise ApiError(403, 'PERMISSION_DENIED', 'Phạm vi tài khoản đã thay đổi; hãy chạy lại câu hỏi.')
            labels = column_labels([{column['name']: None for column in row['columns_json']}])
            columns = [{**column, 'label': labels[column['name']]} for column in row['columns_json']]
            return json_value({'result_id': str(row['id']), 'columns': columns, 'rows': row['rows_safe'],
                'row_count_returned': row['row_count'], 'truncated': row['truncated'], 'expires_at': row['expires_at']})
