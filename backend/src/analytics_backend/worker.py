"""PostgreSQL queue worker. Run with python -m analytics_backend.worker."""
import logging
import signal
import threading
import time
import psycopg
from psycopg.rows import dict_row
from datetime import timedelta
from uuid import uuid4
from psycopg.types.json import Jsonb
from .config import Settings
from .database.connection import AppDatabase
from .database.repositories import DEFAULT_SESSION_TITLE, event
from .database.run_state import hydrate_run, save_state
from .services.identity import IdentityService
from .services.errors import ApiError
from .agents.text_to_sql.graph import UC01Agent
from .agents.model import AnalyticsModel
from .agents.progress import STEP_MESSAGES, fallback_session_title, progress_messages, step_message
from .agents.insights.report import prepare_insights, render_insights
from .agents.insights.charts import folded
from .agents.reviewer.model import ReviewModel
from .agents.reviewer.reviewer import SqlReviewer
from .schemas.uc01 import AssistantMessage
from .database import checkpoints
from .memories.analysis_state import committed_state
from .memories.compaction import prepare
from .memories.tools import save_user_preference
from .memories.context import prompt_schema
from .memories.preferences import validate as validate_preference
from .memories.presentation import is_note_key
from .memories.safety import review_note
from analytics_db_tools.database.connection import ReadOnlyDatabase
from analytics_db_tools.schema_tool import GetTableSchemaTool
from analytics_db_tools.validator_tool import ValidateSQLTool
from analytics_db_tools.executor_tool import ExecuteSQLTool
from analytics_db_tools.policy import principal_from_user
from analytics_db_tools.output_safety import safe_trace, scan_output
# UC02 components are loaded lazily when enabled
from .approvals.cost import ApprovalPaused
from .approvals.decisions import ApprovalService
from .approvals.audit import audit
from .observability import Capture
from .trace_export import export_run_trace


class WorkerControl(Exception):
    worker_control = True


class LostLease(WorkerControl):
    pass


def _accepted_arity(factory):
    """How many positional arguments a factory takes, treating *args as unbounded."""
    import inspect
    try:
        params = inspect.signature(factory).parameters.values()
    except (TypeError, ValueError):
        return 0
    count = 0
    for param in params:
        if param.kind is param.VAR_POSITIONAL:
            return 99
        if param.kind in (param.POSITIONAL_ONLY, param.POSITIONAL_OR_KEYWORD):
            count += 1
    return count


class Cancelled(WorkerControl):
    pass


class Worker:
    def __init__(self, db, settings, agent_factory=None):
        self.db, self.settings = db, settings
        self.worker_id = 'worker_' + uuid4().hex
        self.agent_factory = agent_factory or self._agent

    def _agent(self, session=None, run_id=None):
        # On the MCP path this process never opens a business connection: the
        # server owns it. Constructing one anyway would be dead weight per run.
        business = None if session is not None else ReadOnlyDatabase(
            **self.settings.db_kwargs(business=True))
        semantic = None
        semantic_answerer = None
        if self.settings.uc02_enabled:
            try:
                from .retrieval.semantic_layer import SemanticLayer
                from .retrieval.semantic_answer import UC02RAGAnswerer
                rag_kwargs = self.settings.rag_db_kwargs()
                semantic = SemanticLayer(lambda: psycopg.connect(**rag_kwargs, row_factory=dict_row), self.settings)
                semantic_answerer = UC02RAGAnswerer(self.settings)
            except Exception as e:
                logging.getLogger('analytics.worker').warning('UC02 initialization failed: %s', e)
                semantic = None
                semantic_answerer = None
        model = AnalyticsModel(self.settings)
        enabled = str(self.settings.get('UC06_REVIEWER_ENABLED', 'true')).lower() not in ('false', '0', 'off', 'no')
        reviewer = SqlReviewer(ReviewModel(model.model)) if enabled else None
        if session is not None:
            # Phase 3: the schema and execution come from the MCP server, not from
            # this process's own connection. The validator stays here by design.
            #
            # run_id lets the server find the approvals row for this run, which is
            # what stops a human approval from being requested twice: the agent
            # approves here, the server sees the record instead of gating again.
            from .mcp_client import McpExecutorTool, McpSchemaTool
            schema_tool = McpSchemaTool(session)
            executor = McpExecutorTool(session, run_id=run_id)
        else:
            schema_tool = GetTableSchemaTool(business)
            executor = ExecuteSQLTool(business, cost_settings=self.settings.values)
        return UC01Agent(model, schema_tool, ValidateSQLTool(), executor,
                         semantic_layer=semantic, semantic_answerer=semantic_answerer, reviewer=reviewer)

    def prepare_reviewed_chart(self, job, agent, answer, execution, question):
        model = getattr(agent, 'model', None)
        reviewer = getattr(agent, 'reviewer', None)
        run_id = str(job['run_id'])
        if not reviewer or not execution.data:
            return prepare_insights(answer, execution, question, model, run_id)
        requested = any(word in folded(question) for word in ('bieu do', 'do thi', 'chart', 'plot', 'graph'))
        replacement = None
        for _ in range(2):
            message = 'Mình đang chọn cách trình bày dữ liệu đã kiểm tra.'
            if replacement:
                labels = {'line': 'biểu đồ đường', 'bar': 'biểu đồ cột', 'pie': 'biểu đồ tròn',
                          'scatter': 'biểu đồ phân tán', 'table': 'bảng', 'none': 'bảng dữ liệu'}
                message = (f"Mình cần điều chỉnh cách trình bày nên sẽ dựng lại {labels[replacement['type']]} "
                           'từ bảng dữ liệu đã duyệt.')
            self.checkpoint(job, {}, 'prepare_chart', message)
            if replacement:
                plan = {**plan, 'chart': replacement}
            else:
                plan = prepare_insights(answer, execution, question, model, run_id)
            report = render_insights(plan, execution.columns, execution.data) if plan else None
            self.checkpoint(job, {}, 'prepare_chart.completed')
            kind = report['chart_spec']['type'] if report else 'none'
            if kind in ('table', 'none') and not requested and not replacement:
                return plan
            self.checkpoint(job, {}, 'review_chart', 'Mình đang kiểm tra biểu đồ có khớp với yêu cầu và số liệu trong bảng hay không.')
            if report:
                review = reviewer.review_chart(question, answer, execution, report)
                approved = review.verdict == 'approve' and review.source != 'unavailable'
                summary = review.summary
            else:
                approved = False
                summary = 'Mình chưa tạo được biểu đồ để kiểm tra.'
            self.checkpoint(job, {}, 'review_chart.completed')
            answer.review_report['chart_review'] = {'passed': approved, 'summary': summary, 'type': kind}
            if approved:
                return plan
            if not report or review.source == 'unavailable' or not review.replacement:
                break
            replacement = review.replacement.model_dump(exclude_none=True)
            if replacement == plan['chart']:
                break
        return {**plan, 'chart': {'type': 'table'}} if plan else None

    def _open_mcp_session(self, run):
        """Spawn the MCP server for this run, or None when the flag is off.

        The child acts as the run's requester, chosen from the database rather
        than from anything the caller sent, so the server resolves the principal
        itself. A spawn failure is reported as a run error instead of silently
        falling back to direct access, which would hide the misconfiguration.
        """
        if not self.settings.mcp_executor_enabled:
            return None
        from .mcp_client import SyncSession
        session = SyncSession(str(run['requested_by']), run_id=run['id'],
                              timeout=self.settings.mcp_session_timeout)
        session.__enter__()
        return session

    def _make_agent(self, session, run_id=None):
        """Build the agent, passing the session only if the factory accepts it.

        Reflecting on the signature rather than catching TypeError: a TypeError
        raised inside the factory would otherwise be mistaken for "this factory
        takes no arguments" and silently fall back to direct access, hiding the
        real failure.
        """
        if session is None:
            return self.agent_factory()
        accepts = _accepted_arity(self.agent_factory)
        if accepts >= 2:
            return self.agent_factory(session, run_id)
        if accepts == 1:
            return self.agent_factory(session)
        return self.agent_factory()

    def claim(self):
        with self.db.connect() as conn:
            row = conn.execute('''SELECT j.* FROM run_jobs j JOIN runs r ON r.id=j.run_id
                WHERE (j.state='queued' AND j.available_at<=now() OR j.state='claimed' AND j.lease_until<now())
                AND r.status IN ('queued','running','waiting_input')
                ORDER BY j.available_at,j.created_at FOR UPDATE OF j SKIP LOCKED LIMIT 1''').fetchone()
            if not row:
                return None
            return conn.execute('''UPDATE run_jobs SET state='claimed',claimed_by=%s,claim_version=claim_version+1,
                attempts=attempts+1,lease_until=now()+interval '30 seconds' WHERE id=%s RETURNING *''', (self.worker_id, row['id'])).fetchone()

    def _owned(self, conn, job):
        # Job first then run, consistently across checkpoint/heartbeat/finalization.
        owned = conn.execute('''SELECT id FROM run_jobs WHERE id=%s AND state='claimed' AND claimed_by=%s
            AND claim_version=%s AND lease_until>now() FOR UPDATE''', (job['id'], self.worker_id, job['claim_version'])).fetchone()
        if not owned:
            raise LostLease()
        run = conn.execute('SELECT * FROM runs WHERE id=%s FOR UPDATE', (job['run_id'],)).fetchone()
        if run['status'] not in ('queued', 'running', 'waiting_input', 'waiting_approval'):
            raise LostLease()
        return hydrate_run(conn, run)

    def checkpoint(self, job, state, node, progress=None):
        with self.db.connect() as conn:
            run = self._owned(conn, job)
            if run['cancel_requested_at']:
                raise Cancelled()
            stored = run['uc01']
            graph = {**stored.get('graph', {}), **{k: state[k] for k in
                ('attempts', 'output_repairs', 'empty_result_retry_used', 'intent', 'turn_plan', 'memory_receipts', 'memory_message',
                 'display_unit', 'pending_memories', 'memory_choices', 'response_preferences',
                 'review_rounds', 'answer_repairs', 'review_summary', 'review_feedback',
                 'semantic_context', 'semantic_citations', 'citations', 'knowledge_version') if k in state}, 'node': node}
            scan_output(graph)
            stored['graph'] = graph
            save_state(conn, run['id'], stored)
            checkpoints.put(conn, run['id'], 'uc04.run', graph)
            if node == 'execute_sql':
                safe_trace(request_id=str(run['id']), stage=node, execution_started=True, attempts=graph.get('attempts', 0))
            event(conn, run['id'], 'node.completed' if node.endswith('.completed') else 'node.started', node=node,
                  attempts=graph.get('attempts', 0), **({'progress': progress} if progress else {}))

    def finish(self, job, answer=None, execution=None, principal=None, cancelled=False, *, insight_plan=None):
        with self.db.connect() as conn:
            run = self._owned(conn, job)
            stored = run['uc01']
            if cancelled or run['cancel_requested_at']:
                closed = conn.execute("""UPDATE approvals SET status='rejected',decided_at=now(),reason='Run đã bị hủy.'
                    WHERE run_id=%s AND status='pending' RETURNING id""", (run['id'],)).fetchall()
                for approval in closed:
                    audit(conn, run['requested_by'], run['id'], 'approval.cancelled', approval_id=str(approval['id']))
                conn.execute("""UPDATE query_executions SET status='blocked',finished_at=now()
                    WHERE run_id=%s AND status IN ('prepared','approved','running')""", (run['id'],))
                conn.execute("UPDATE runs SET status='cancelled',finished_at=now() WHERE id=%s", (run['id'],))
                stored.update(interaction=None, answer=None)
                save_state(conn, run['id'], stored)
                event(conn, run['id'], 'run.status', status='cancelled')
            else:
                user = conn.execute('SELECT * FROM demo_users WHERE id=%s AND enabled', (run['requested_by'],)).fetchone()
                if not user or principal_from_user(user) != principal:
                    raise Cancelled()
                graph = stored.setdefault('graph', {})
                graph['principal_snapshot'] = principal.model_dump()
                support = isinstance(answer, AssistantMessage)
                if not support and answer.attempts != graph.get('attempts', 0):
                    answer = answer.model_copy(update={'attempts': graph.get('attempts', 0)})
                if not support and answer.status in ('ok', 'no_data'):
                    scan_output(execution.data)
                    ttl = timedelta(hours=int(self.settings.get('RESULT_TTL_HOURS', 24)))
                    result = conn.execute('''INSERT INTO results(run_id,owner_id,scope_snapshot,columns_json,rows_safe,row_count,truncated,expires_at)
                        VALUES(%s,%s,%s,%s,%s,%s,%s,now()+%s) RETURNING id''',
                        (run['id'], run['requested_by'], Jsonb(principal.model_dump()), Jsonb(execution.columns), Jsonb(execution.data),
                         execution.row_count, execution.truncated, ttl)).fetchone()
                    answer.result_id = str(result['id'])
                    conn.execute('UPDATE runs SET result_id=%s WHERE id=%s', (result['id'], run['id']))
                    if not execution.success:
                        raise ValueError('Cannot publish an unconfirmed execution')
                    if insight_plan is not None:
                        stored['uc03'] = {'result_id': answer.result_id, 'plan': insight_plan}
                    # The final answer's intent must describe the actual query (including
                    # any UC07 alternative), never the originally proposed scope.
                    snapshot = committed_state(answer.intent, answer.sql, result['id'])
                    reference = checkpoints.put(conn, run['id'], 'uc04.analysis', snapshot)
                    conn.execute('''INSERT INTO session_memory(session_id,checkpoint_ref,principal_snapshot)
                        VALUES(%s,%s,%s) ON CONFLICT(session_id) DO UPDATE SET
                        checkpoint_ref=EXCLUDED.checkpoint_ref,principal_snapshot=EXCLUDED.principal_snapshot,
                        summary=CASE WHEN session_memory.principal_snapshot=EXCLUDED.principal_snapshot
                                     THEN session_memory.summary ELSE NULL END,updated_at=now()''',
                        (run['session_id'], Jsonb(reference), Jsonb(principal.model_dump())))
                interaction = None
                status = 'succeeded' if support else 'failed' if answer.status == 'error' else 'waiting_input' if answer.status == 'ambiguous' else 'succeeded'
                if status == 'waiting_input':
                    interaction = {'kind': 'memory_confirmation' if graph.get('pending_memories') else 'clarification',
                                   'interaction_id': str(uuid4()), 'payload': {'question': answer.answer_text}}
                error = {'code': execution.error_code or 'AGENT_ERROR', 'message': answer.answer_text, 'retryable': False} if status == 'failed' else None
                conn.execute('''UPDATE runs SET status=%s,error_safe=%s,
                    finished_at=CASE WHEN %s='waiting_input' THEN NULL ELSE now() END WHERE id=%s''',
                    (status, Jsonb(error) if error else None, status, run['id']))
                conn.execute('UPDATE runs SET knowledge_version=%s WHERE id=%s',
                    (answer.knowledge_version, run['id']))
                stored.update(answer=answer.model_dump(exclude={'answer_text', 'result_preview'}), interaction=interaction)
                save_state(conn, run['id'], stored)
                conn.execute("INSERT INTO messages(session_id,run_id,role,content_safe) VALUES(%s,%s,'assistant',%s)",
                             (run['session_id'], run['id'], answer.answer_text))
                event(conn, run['id'], 'input.required' if interaction else 'run.failed' if error else 'result.ready', status=status)
                safe_trace(request_id=str(run['id']), stage='finished', attempts=graph.get('attempts', 0),
                           row_count=execution.row_count, error_code=execution.error_code, role=principal.role)
            conn.execute("UPDATE run_jobs SET state='completed',completed_at=now(),lease_until=NULL WHERE id=%s", (job['id'],))
            conn.execute('UPDATE sessions SET updated_at=now() WHERE id=%s', (run['session_id'],))

    # -- UC-05 ---------------------------------------------------------------
    def _save_plan(self, job, plan):
        """Commit the plan as the run's checkpoint; also the cancellation/lease check point."""
        with self.db.connect() as conn:
            run = self._owned(conn, job)
            if run['cancel_requested_at']:
                raise Cancelled()
            reference = checkpoints.put(conn, run['id'], 'uc05.plan', plan.model_dump())
            stored = run['uc01']
            stored['root_cause'] = {**stored.get('root_cause', {}), 'plan_ref': reference,
                                    'steps': [s.model_dump(include={'step_id', 'dimension', 'status', 'description',
                                                                    'error_safe', 'skip_reason'}) for s in plan.steps]}
            stored.setdefault('graph', {})['node'] = 'uc05.' + (plan.status or 'draft')
            save_state(conn, run['id'], stored)
            event(conn, run['id'], 'node.completed', node='uc05.plan', queries_used=plan.queries_used,
                  steps=[{'step_id': s.step_id, 'dimension': s.dimension, 'status': s.status} for s in plan.steps])

    def _load_plan(self, run):
        from .agents.root_cause.plan import Plan
        reference = run['uc01'].get('root_cause', {}).get('plan_ref')
        if not reference:
            return None
        with self.db.connect() as conn:
            return Plan.model_validate(checkpoints.get(conn, reference))

    def _run_root_cause(self, job, run, principal, agent):
        from .agents.root_cause.engine import (NeedsClarification, RootCauseEngine, new_plan,
                                               principal_fingerprint)
        from .agents.root_cause.runner import StepQueryRunner
        try:
            schema = agent.schema_tool.run()
            plan = self._load_plan(run)
            if plan is None:
                question = run['question']
                clarification = run['uc01'].get('graph', {}).get('clarification')
                if clarification:
                    question += '\n' + clarification
                try:
                    plan = new_plan(question, principal, run['id'], schema, run['uc01'].get('options', {}))
                except NeedsClarification as need:
                    return self.finish_root_cause(job, None, principal, clarify=need.missing)
            elif plan.principal_fingerprint != principal_fingerprint(principal):
                # Numbers computed under another scope must not be reused.
                raise Cancelled()
            # Every UC-05 query goes through UC-07: an expensive step pauses the run for a human
            # decision and resumes at that same step (deterministic SQL keeps the fingerprint).
            approvals = getattr(agent, 'approvals', None) or ApprovalService(
                self.db, self.settings, guard=lambda conn: self._owned(conn, job))
            runner = StepQueryRunner(agent.validator, agent.executor, schema, principal, str(run['id']),
                                     approvals=approvals, max_retries=plan.limits.max_retries)
            crash = None
            if str(self.settings.get('APP_ENV', '')).lower() == 'test' and self.settings.get('UC05_CRASH_AFTER_STEP'):
                crash = int(self.settings.get('UC05_CRASH_AFTER_STEP'))
            engine = RootCauseEngine(runner, lambda p: self._save_plan(job, p),
                                     auto_approve=bool(run['uc01'].get('options', {}).get('auto_approve_plan')),
                                     crash_after_step=crash)
            plan = engine.run(plan, principal.role)
        except (WorkerControl, ApprovalPaused):
            raise
        except Exception as exc:
            safe_trace(request_id=str(run['id']), stage='uc05_error', error_code=type(exc).__name__[:64])
            return self.finish_root_cause(job, None, principal, error='ROOT_CAUSE_ERROR')
        self.finish_root_cause(job, plan, principal)

    def finish_root_cause(self, job, plan, principal, *, clarify=None, error=None):
        from .agents.root_cause.plan import allowed_dimensions
        from .agents.root_cause.report import build_result
        from .agents.root_cause.dimensions import DIMENSIONS
        with self.db.connect() as conn:
            run = self._owned(conn, job)
            if run['cancel_requested_at']:
                raise Cancelled()
            user = conn.execute('SELECT * FROM demo_users WHERE id=%s AND enabled', (run['requested_by'],)).fetchone()
            if not user or principal_from_user(user) != principal:
                raise Cancelled()
            stored = run['uc01']
            stored.setdefault('graph', {})['principal_snapshot'] = principal.model_dump()
            root = stored.setdefault('root_cause', {})
            interaction, failure = None, None
            if clarify:
                status = 'waiting_input'
                need = {'metric': 'chỉ số (ví dụ số đơn, GMV, giá trị giao dịch thuần)', 'period': 'kỳ (ví dụ tháng 6/2026)'}
                message = 'Mình cần thêm ' + ' và '.join(need[m] for m in clarify) + ' để phân tích nguyên nhân.'
                interaction = {'kind': 'clarification', 'interaction_id': str(uuid4()), 'payload': {'question': message}}
            elif error:
                status, message = 'failed', 'Chưa thể hoàn tất phân tích nguyên nhân cho lượt này.'
                failure = {'code': error, 'message': message, 'retryable': False}
            elif plan.status == 'awaiting_review':
                status = 'waiting_input'
                allowed = allowed_dimensions(plan.metric, principal.role, plan.scope)
                message = ('Hiện tượng đã được xác nhận. Kế hoạch phân rã: '
                           + ' → '.join(DIMENSIONS[s.dimension].label for s in plan.steps if s.kind == 'dimension')
                           + '. Bạn có thể thêm, bỏ hoặc đổi thứ tự các chiều trước khi chạy.')
                interaction = {'kind': 'plan_review', 'interaction_id': str(uuid4()), 'payload': {
                    'question': message, 'allowed_dimensions': allowed, 'limits': plan.limits.model_dump(),
                    'premise': {k: plan.premise.get(k) for k in ('baseline', 'current', 'total_change', 'change_percent')},
                    'steps': [{'step_id': s.step_id, 'dimension': s.dimension, 'status': s.status,
                               'description': s.description} for s in plan.steps if s.kind == 'dimension']}}
            else:
                result = build_result(plan)
                root['result'] = result
                message = result['summary']
                status = 'failed' if plan.outcome == 'failed' else 'succeeded'
                if status == 'failed':
                    failure = {'code': plan.premise.get('error_code') or 'ROOT_CAUSE_ERROR', 'message': message,
                               'retryable': True}
            scan_output(root)
            stored['interaction'] = interaction
            conn.execute('''UPDATE runs SET status=%s,error_safe=%s,
                finished_at=CASE WHEN %s='waiting_input' THEN NULL ELSE now() END WHERE id=%s''',
                (status, Jsonb(failure) if failure else None, status, run['id']))
            save_state(conn, run['id'], stored)
            conn.execute("INSERT INTO messages(session_id,run_id,role,content_safe) VALUES(%s,%s,'assistant',%s)",
                         (run['session_id'], run['id'], message))
            event(conn, run['id'], 'input.required' if interaction else 'run.failed' if failure else 'result.ready',
                  status=status)
            safe_trace(request_id=str(run['id']), stage='uc05_finished', role=principal.role,
                       error_code=failure['code'] if failure else None)
            conn.execute("UPDATE run_jobs SET state='completed',completed_at=now(),lease_until=NULL WHERE id=%s", (job['id'],))
            conn.execute('UPDATE sessions SET updated_at=now() WHERE id=%s', (run['session_id'],))

    def finish_business_report(self, job, principal, report=None, *, error=None, error_detail=None,
                               provider=None, transport=None):
        from .agents.business_report.execution import check_owner
        with self.db.connect() as conn:
            run = self._owned(conn, job)
            if run['cancel_requested_at']:
                raise Cancelled()
            stored = run['uc01']
            state = stored.setdefault('uc11', {})
            if report is not None:
                check_owner(conn, run, principal)
                payload = report.model_dump(mode='json')
                payload['created_at'] = run['created_at'].isoformat()
                # The report is published atomically with its terminal run state.
                state['result_ref'] = checkpoints.put(conn, run['id'], 'uc11.report', payload)
                state['transport'] = transport
                if provider:
                    state['usage'] = {
                        'model': getattr(provider.model, 'model_name', None),
                        'tokens': provider.tokens,
                        'requests': provider.usage_requests,
                        'observations': provider.usage_observations,
                    }
                failure = None
            else:
                messages = {
                    'REPORT_INSUFFICIENT_DATA': 'Dữ liệu chưa đủ để dựng hai biểu đồ cho kỳ này.',
                    'REPORT_COVERAGE_CONFIG_INVALID': 'Cấu hình ngày báo cáo không hợp lệ. Dùng YYYY-MM-DD cho ngày cố định và đặt ngày bắt đầu không muộn hơn ngày chốt. Khi dùng CURRENT, để trống ngày bắt đầu.',
                    'PERMISSION_DENIED': 'Tài khoản không còn quyền đọc dữ liệu trong phạm vi yêu cầu.',
                    'REPORT_EVENT_INDEX_UNAVAILABLE': 'Chỉ mục nhật ký sự kiện chưa sẵn sàng.',
                    'REPORT_EVENT_INDEX_INCOMPLETE': 'Chỉ mục nhật ký sự kiện chưa đủ dữ liệu cho kỳ này.',
                    'REPORT_OUTPUT_INVALID': 'Kết quả báo cáo chưa qua được bước kiểm chứng.',
                    'QUERY_REJECTED': 'Yêu cầu chi phí truy vấn bị từ chối.',
                }
                message = error_detail or messages.get(error, 'Chưa thể hoàn tất báo cáo kinh doanh.')
                if error == 'QUERY_REJECTED':
                    decision = conn.execute("""SELECT reason FROM approvals WHERE run_id=%s AND status='rejected'
                        ORDER BY decided_at DESC LIMIT 1""", (run['id'],)).fetchone()
                    if decision and decision['reason']:
                        message += ' ' + decision['reason']
                failure = {'code': error, 'message': message, 'retryable': False}
            status = 'failed' if failure else 'succeeded'
            stored['interaction'] = None
            save_state(conn, run['id'], stored)
            conn.execute('UPDATE runs SET status=%s,error_safe=%s,finished_at=now() WHERE id=%s',
                         (status, Jsonb(failure) if failure else None, run['id']))
            event(conn, run['id'], 'run.failed' if failure else 'result.ready', status=status)
            conn.execute("UPDATE run_jobs SET state='completed',completed_at=now(),lease_until=NULL WHERE id=%s", (job['id'],))
            conn.execute('UPDATE sessions SET updated_at=now() WHERE id=%s', (run['session_id'],))

    def run_once(self):
        job = self.claim()
        if not job:
            return False
        stop = threading.Event()
        agent = None
        needs_title = False
        capture = Capture()
        capture_token = capture.start()
        def heartbeat():
            while not stop.wait(5):
                try:
                    with self.db.connect() as conn:
                        run = self._owned(conn, job)
                        conn.execute("UPDATE run_jobs SET lease_until=now()+interval '30 seconds' WHERE id=%s", (job['id'],))
                        should_cancel = bool(run['cancel_requested_at'])
                    if should_cancel and agent:
                        agent.executor.cancel()
                except Exception:
                    if agent:
                        agent.executor.cancel()
                    return
        try:
            with self.db.connect() as conn:
                run = self._owned(conn, job)
                if run['cancel_requested_at']:
                    raise Cancelled()
                if run['mode'] == 'chat' and job['operation'] == 'start':
                    needs_title = conn.execute('''SELECT 1 FROM sessions WHERE id=%s AND title=%s
                        AND NOT EXISTS (SELECT 1 FROM runs WHERE session_id=sessions.id
                                        AND (created_at,id)<(%s,%s))''',
                        (run['session_id'], DEFAULT_SESSION_TITLE, run['created_at'], run['id'])).fetchone() is not None
                conn.execute("UPDATE runs SET status='running',started_at=COALESCE(started_at,now()) WHERE id=%s", (run['id'],))
                event(conn, run['id'], 'run.status', status='running')
            principal = principal_from_user(IdentityService(self.db).user(str(run['requested_by'])))
            # The MCP session must outlive the agent, so it is opened here and
            # closed by the surrounding finally. When the flag is off, no child
            # process is spawned and the direct tools are used as before.
            session = self._open_mcp_session(run)
            agent = self._make_agent(session, run['id'])
            if isinstance(agent, UC01Agent):
                agent.approvals = ApprovalService(self.db, self.settings,
                    guard=lambda conn: self._owned(conn, job))
            thread = threading.Thread(target=heartbeat, daemon=True)
            thread.start()
            if run['mode'] == 'business_report':
                from .agents.business_report.execution import execute_report
                execute_report(self, job, run, principal, agent, session)
                return True
            if run['mode'] == 'root_cause':
                self._run_root_cause(job, run, principal, agent)
                return True
            state = run['uc01'].get('graph', {})
            question = run['question']
            if state.get('clarification'):
                question += '\nThông tin làm rõ của người dùng: ' + state['clarification']
            kwargs = {}
            if hasattr(agent, 'model') and hasattr(agent.model, 'plan_turn'):
                agent.model.uc04_schema_context = prompt_schema(agent.schema_tool.run())
                agent.model.uc04_deterministic_narration = self.settings.get('UC04_NARRATION', 'model') == 'deterministic'
                context = prepare(self.db, run, principal, agent.model, self.settings)
                def write_preference(proposal):
                    try:
                        choices = state.get('memory_choices')
                        confirmation = None
                        keep = False
                        if choices:
                            item = next((p for p in choices['pending'] if p['key'] == proposal.key), None)
                            if item is not None:
                                if item['proposed_value'] != proposal.value:
                                    return {'status': 'rejected', 'code': 'MEMORY_CONFIRMATION_MISMATCH'}
                                confirmation = item['expected']
                                keep = choices['action'] == 'keep'
                        value = validate_preference(proposal.key, proposal.value)
                        # External review runs before acquiring job/run/actor locks,
                        # allowing the heartbeat and cancellation to proceed.
                        reviewed = review_note(value, getattr(agent.model, 'review_memory', None)) \
                            if is_note_key(proposal.key) and not keep else None
                        with self.db.connect() as conn:
                            current = self._owned(conn, job)
                            if current['cancel_requested_at']:
                                raise Cancelled()
                            user = conn.execute('SELECT * FROM demo_users WHERE id=%s AND enabled', (run['requested_by'],)).fetchone()
                            if not user or principal_from_user(user) != principal:
                                raise Cancelled()
                            return save_user_preference(conn, actor=str(run['requested_by']), run_id=str(run['id']),
                                operation=proposal.key, proposal=proposal, user_message=question,
                                confirmation=confirmation, keep=keep,
                                reviewed_note=reviewed)
                    except WorkerControl:
                        raise
                    except ApiError as exc:
                        return {'status': 'rejected', 'code': exc.code}
                    except Exception:
                        return {'status': 'failed', 'code': 'MEMORY_SAVE_FAILED'}
                kwargs = {'memory_context': context, 'preference_writer': write_preference}
            messages = STEP_MESSAGES
            if isinstance(getattr(agent, 'model', None), AnalyticsModel):
                messages = progress_messages(agent.model.model, question, include_title=needs_title)
            if needs_title:
                title = messages.get('session_title') or fallback_session_title(run['question'])
                if title and title != DEFAULT_SESSION_TITLE:
                    with self.db.connect() as conn:
                        if self._owned(conn, job)['cancel_requested_at']:
                            raise Cancelled()
                        updated = conn.execute('UPDATE sessions SET title=%s WHERE id=%s AND title=%s',
                                               (title, run['session_id'], DEFAULT_SESSION_TITLE))
                        if updated.rowcount:
                            event(conn, run['id'], 'session.title_updated')
            answer, execution, _ = agent.run(question, principal, str(run['id']), initial_state=state,
                checkpoint=lambda s, n: self.checkpoint(job, s, n, step_message(messages, n, s)), **kwargs)
            insight_plan = None
            if not isinstance(answer, AssistantMessage) and answer.status in ('ok', 'no_data') and execution.success:
                # Only the final, reviewed execution reaches UC-03. Model calls stay outside the commit.
                insight_plan = self.prepare_reviewed_chart(job, agent, answer, execution, question)
            self.finish(job, answer, execution, principal, insight_plan=insight_plan)
        except ApprovalPaused:
            with self.db.connect() as conn:
                self._owned(conn, job)
                conn.execute("UPDATE run_jobs SET state='completed',completed_at=now(),lease_until=NULL WHERE id=%s", (job['id'],))
        except Cancelled:
            self.finish(job, cancelled=True)
        except LostLease:
            safe_trace(request_id=str(job['run_id']), stage='lease_lost', error_code='LOST_LEASE')
        except Exception as exc:
            # Infrastructure/config failure is visible and never logs the raw exception.
            # The type name is safe and is what locates the failure.
            safe_trace(request_id=str(job['run_id']), stage='worker_error',
                       error_code=type(exc).__name__[:64])
            from .schemas.uc01 import SQLAnswer, IntentSpec
            from analytics_db_tools.contracts import ExecutionResult
            try:
                if 'principal' not in locals():
                    self.finish(job, cancelled=True)
                elif run['mode'] == 'business_report':
                    self.finish_business_report(job, principal, error='WORKER_ERROR')
                else:
                    self.finish(job, SQLAnswer(intent=IntentSpec(), status='error', answer_text='Worker chưa thể xử lý lượt này.'),
                                ExecutionResult(error_code='WORKER_ERROR'), principal)
            except WorkerControl:
                pass
        finally:
            stop.set()
            if 'thread' in locals():
                thread.join(timeout=6)
            # Close the child process after the run finishes, whatever the outcome.
            try:
                if 'session' in locals() and session is not None:
                    session.__exit__(None, None, None)
            finally:
                capture.finish(capture_token, self.db, job['run_id'])
                export_run_trace(self.db, self.settings, job['run_id'],
                                 principal.role if 'principal' in locals() else None)
        return True


def main():
    if hasattr(signal, 'SIGBREAK'):
        signal.signal(signal.SIGBREAK, signal.default_int_handler)
    settings = Settings.read()
    for key in ('AGENT_API_KEY', 'AGENT_MODEL', 'AGENT_ENDPOINT'):
        settings.required(key)
    with ReadOnlyDatabase(**settings.db_kwargs(business=True)).connect() as conn:
        conn.execute('SELECT 1')
    logging.basicConfig(level=logging.INFO)
    # Keep driver/provider HTTP debug output off; it may contain user data.
    for name in ('httpx', 'httpx2', 'openai', 'httpcore', 'langchain'):
        logging.getLogger(name).setLevel(logging.CRITICAL)
    db = AppDatabase(settings)
    worker = Worker(db, settings)
    index_worker = None
    if settings.uc02_indexer_enabled:
        try:
            from .retrieval.index_worker import KnowledgeIndexWorker
            index_worker = KnowledgeIndexWorker(settings)
        except Exception as e:
            logging.getLogger('analytics.worker').warning('KnowledgeIndexWorker initialization failed: %s', e)
    logging.getLogger('analytics.worker').info('Worker started; waiting for queued jobs.')
    try:
        while True:
            try:
                worked = worker.run_once()
                indexed = index_worker.run_once() if index_worker else False
                if not worked and not indexed:
                    time.sleep(1)
            except Exception:
                safe_trace(stage='worker', error_code='DB_UNAVAILABLE')
                time.sleep(5)
    except KeyboardInterrupt:
        logging.getLogger('analytics.worker').info('Worker stopped.')
    finally:
        db.close()


if __name__ == '__main__':
    main()
