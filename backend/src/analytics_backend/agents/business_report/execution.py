from datetime import date

from analytics_db_tools.contracts import ToolError
from analytics_db_tools.policy import principal_from_user

from analytics_backend.approvals.cost import ApprovalPaused
from analytics_backend.approvals.decisions import ApprovalService
from analytics_backend.database import checkpoints
from analytics_backend.database.repositories import event
from analytics_backend.database.run_state import save_state
from analytics_backend.schemas.uc11 import ReportOptions

from .events import event_rows_sql, retrieve_events, verified_events
from .report import SYSTEM, InsufficientReportData, build_report

DEFAULT_COVERAGE_START = '2025-01-06'
DEFAULT_DATA_CUTOFF = '2026-08-05'


def configured_coverage(settings):
    lower = settings.get('UC11_COVERAGE_START', '').strip()
    upper = settings.get('UC11_DATA_CUTOFF', '').strip()
    if upper.upper() == 'CURRENT':
        if lower:
            raise ToolError('REPORT_COVERAGE_CONFIG_INVALID')
        return None
    lower = lower or DEFAULT_COVERAGE_START
    upper = upper or DEFAULT_DATA_CUTOFF
    try:
        start, end = date.fromisoformat(lower), date.fromisoformat(upper)
    except ValueError:
        raise ToolError('REPORT_COVERAGE_CONFIG_INVALID') from None
    if start > end or (lower, upper) != (start.isoformat(), end.isoformat()):
        raise ToolError('REPORT_COVERAGE_CONFIG_INVALID')
    return start, end


def check_owner(conn, run, principal):
    user = conn.execute('SELECT * FROM demo_users WHERE id=%s AND enabled', (run['requested_by'],)).fetchone()
    if not user or principal_from_user(user) != principal:
        raise ToolError('PERMISSION_DENIED')


class ReportQueries:
    def __init__(self, worker, job, run, principal, agent):
        self.worker, self.job, self.run = worker, job, run
        self.rid = str(run['id'])
        self.principal = principal
        self.agent = agent
        self.schema = None
        self.approvals = ApprovalService(worker.db, worker.settings, guard=self.guard)

    def guard(self, conn):
        run = self.worker._owned(conn, self.job)
        if run['cancel_requested_at']:
            from analytics_backend.worker import Cancelled
            raise Cancelled()
        check_owner(conn, run, self.principal)
        return run

    def lock_coverage(self, coverage):
        value = [day.isoformat() for day in coverage] if coverage else None
        with self.worker.db.connect() as conn:
            run = self.guard(conn)
            stored = run['uc01']
            state = stored['uc11']
            if 'coverage' not in state:
                state['coverage'] = value
                save_state(conn, self.rid, stored)
            elif state['coverage'] != value:
                raise ToolError('REPORT_SNAPSHOT_CHANGED')

    def validate(self, source):
        if self.schema is None:
            self.schema = self.agent.schema_tool.run()
        validation = self.agent.validator.run(source, self.schema, self.principal, self.rid)
        if not validation.is_valid:
            raise ToolError(validation.errors[0].code if validation.errors else 'VALIDATION_FAILED')
        return validation

    def __call__(self, step, source):
        with self.worker.db.connect() as conn:
            run = self.guard(conn)
            stored = run['uc01']
            report_state = stored.setdefault('uc11', {})
            if report_state.get('principal') != self.principal.model_dump():
                raise ToolError('PERMISSION_DENIED')
            saved = report_state.get('queries', {}).get(step)
            if saved:
                # Keep the captured window stable across lease recovery and approval pauses.
                if self.approvals.store.get(saved['sql']) != source:
                    raise ToolError('REPORT_QUERY_CHANGED')
                return checkpoints.get(conn, saved['rows'])
            stored.setdefault('graph', {})['node'] = 'uc11.' + step
            event(conn, self.rid, 'node.started', node='uc11.' + step)
            save_state(conn, self.rid, stored)

        validation = self.validate(source)
        query = validation.validated_query
        source_ref = self.approvals.store.put(source)
        binding = {'sql': source_ref, 'fingerprint': query.fingerprint}
        with self.worker.db.connect() as conn:
            run = self.guard(conn)
            stored = run['uc01']
            bindings = stored['uc11'].setdefault('bindings', {})
            if step in bindings and bindings[step] != binding:
                raise ToolError('REPORT_QUERY_CHANGED')
            if step not in bindings:
                bindings[step] = binding
                save_state(conn, self.rid, stored)
        resumed = self.approvals.resume_sql(self.rid, self.principal, fingerprint=query.fingerprint)
        executor = self.agent.executor
        if resumed is not None:
            if resumed != source:
                raise ToolError('REPORT_QUERY_CHANGED')
            validation = self.validate(resumed)
            query = validation.validated_query
            authorization = self.approvals.authorize(query, self.rid, self.principal,
                                                    executor.explain(query, self.rid), resumed)
        else:
            authorization = None

        result = executor.run(query, self.rid, masked_columns=validation.masked_columns,
                              authorization=authorization)
        if authorization is None and result.error_code == 'APPROVAL_REQUIRED':
            authorization = self.approvals.authorize(query, self.rid, self.principal,
                                                    executor.explain(query, self.rid), source)
            result = executor.run(query, self.rid, masked_columns=validation.masked_columns,
                                  authorization=authorization)
        if authorization is not None:
            self.approvals.completed(self.rid, query, result)
        if not result.success or result.truncated:
            raise ToolError(result.error_code or 'REPORT_QUERY_TRUNCATED')
        with self.worker.db.connect() as conn:
            run = self.guard(conn)
            stored = run['uc01']
            saved = stored['uc11'].setdefault('queries', {})
            saved[step] = {**binding, 'rows': checkpoints.put(conn, self.rid, 'uc11.' + step, result.data)}
            save_state(conn, self.rid, stored)
            event(conn, self.rid, 'node.completed', node='uc11.' + step)
        return result.data


def execute_report(worker, job, run, principal, agent, session):
    from analytics_backend.worker import WorkerControl
    from analytics_backend.retrieval.semantic_layer import SemanticLayer
    import psycopg
    from psycopg.rows import dict_row

    try:
        options = ReportOptions.model_validate(run['uc01']['options'])
        queries = ReportQueries(worker, job, run, principal, agent)

        def retrieve(question, window, scope):
            canonical = verified_events(queries('events', event_rows_sql(window, scope)), window, scope)
            if not canonical:
                return []
            rag = SemanticLayer(lambda: psycopg.connect(**worker.settings.rag_db_kwargs(), row_factory=dict_row),
                                worker.settings)
            search = f'{question}\nNhật ký vận hành, chương trình khuyến mãi, sự cố giao vận và logistics.'
            return retrieve_events(rag, search, window, scope, canonical)

        provider = agent.model if worker.settings.get('UC11_NARRATION', 'model') == 'model' else None

        def select(payload):
            from analytics_backend.schemas.uc11 import ReportSelection
            return provider._call(ReportSelection, payload, system=SYSTEM, allow_repair=False)

        coverage = configured_coverage(worker.settings)
        queries.lock_coverage(coverage)
        result = build_report(str(run['id']), principal, options, run['question'], queries, retrieve,
                              model=select if provider else None, coverage=coverage,
                              transport='stdio' if session is not None else None)
        worker.finish_business_report(job, principal, result, provider=provider,
                                      transport='stdio' if session is not None else 'direct')
    except (WorkerControl, ApprovalPaused):
        raise
    except InsufficientReportData as exc:
        worker.finish_business_report(job, principal, error=exc.code, error_detail=str(exc))
    except ToolError as exc:
        worker.finish_business_report(job, principal, error=exc.code)
    except Exception as exc:
        from analytics_db_tools.output_safety import safe_trace
        safe_trace(run_id=str(run['id']), stage='uc11.verify', error_code=type(exc).__name__)
        worker.finish_business_report(job, principal, error='BUSINESS_REPORT_ERROR')

