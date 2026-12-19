from langgraph.graph import StateGraph, START, END
from time import perf_counter
from hashlib import sha256
from analytics_db_tools.output_safety import safe_trace
from analytics_backend.schemas.uc01 import IntentSpec, SQLAnswer
from analytics_db_tools.contracts import ToolError, ExecutionResult
from .state import UC01State
from .nodes import Nodes, CORRECTABLE


class UC01Agent:
    def __init__(self, model, schema_tool, validator, executor, semantic_layer=None, semantic_answerer=None, *, approvals=None, reviewer=None):
        self.model, self.schema_tool, self.validator, self.executor = model, schema_tool, validator, executor
        self.semantic_layer = semantic_layer
        self.semantic_answerer = semantic_answerer
        self.approvals = approvals
        self.reviewer = reviewer

    def run(self, question, principal, request_id, initial_state=None, checkpoint=None,
            memory_context=None, preference_writer=None):
        checkpoint = checkpoint or (lambda state, node: None)
        state = {**(initial_state or {}), 'question': question}
        if memory_context is not None:
            state['memory_context'] = memory_context
        state.setdefault('attempts', 0)
        latest = dict(state)
        active_node = {'name': None}
        def remember(s, node):
            latest.update(s)
            latest['output_repairs'] = getattr(self.model, 'output_repairs', latest.get('output_repairs', 0))
            checkpoint(latest, node)
        if hasattr(self.model, 'output_repairs'):
            self.model.output_repairs = state.get('output_repairs', 0)
        nodes = Nodes(self.model, self.schema_tool, self.validator, self.executor, principal,
                      request_id, remember, self.semantic_layer, self.semantic_answerer, approvals=self.approvals, reviewer=self.reviewer)
        nodes.preference_writer = preference_writer
        graph = StateGraph(UC01State)
        def wrap(name):
            def invoke(s):
                active_node['name'] = name
                # generate_sql records its start together with the consumed attempt.
                if name != 'generate_sql':
                    remember(s, name)
                start = perf_counter()
                try:
                    updates = getattr(nodes, name)(s)
                except Exception as exc:
                    # Eval diagnostics need a safe stage/type, never provider text or prompt data.
                    latest['_eval_failure_stage'] = name
                    latest['_eval_failure_type'] = type(exc).__name__
                    raise
                remember({**s, **updates}, name + '.completed')
                validation = updates.get('validation')
                execution = updates.get('execution')
                trace = dict(request_id=request_id, stage=name, duration_ms=round((perf_counter()-start)*1000, 3),
                             attempts=updates.get('attempts', s.get('attempts', 0)), role=principal.role)
                candidate = updates.get('candidate')
                if name == 'generate_sql' and candidate and candidate.sql_query:
                    # Link even a rejected candidate without logging its literals or SQL.
                    trace['sql_fingerprint'] = sha256(candidate.sql_query.encode('utf-8')).hexdigest()
                if validation:
                    trace.update(policy_decision=validation.policy_decision, policy_reason_code=validation.policy_reason_code,
                                 tables=validation.tables, masked_columns=validation.masked_columns,
                                 execution_started=False,
                                 sql_fingerprint=(validation.validated_query.fingerprint if validation.validated_query
                                                  else sha256(s['candidate'].sql_query.encode('utf-8')).hexdigest()
                                                  if s.get('candidate') and s['candidate'].sql_query else None))
                    if validation.errors:
                        trace['error_code'] = validation.errors[0].code
                if execution:
                    trace.update(row_count=execution.row_count, error_code=execution.error_code,
                                 execution_started=name == 'execute_sql')
                review = updates.get('review_summary')
                if review:
                    trace.update(review_verdict=review['verdict'], review_round=review['round'],
                                 review_findings=len(review['findings']), skill='sql-review',
                                 review_categories=[f['category'] for f in review['findings']])
                safe_trace(**trace)
                return updates
            return invoke
        for name in ('route_request', 'support_reply', 'semantic_answer', 'parse_intent', 'generate_sql', 'validate_sql', 'execute_sql', 'format_output', 'compose_answer'):
            graph.add_node(name, wrap(name))
        if self.reviewer is not None:
            graph.add_node('review_answer', wrap('review_answer'))
        if self.approvals:
            def restore_query(s):
                from analytics_backend.schemas.uc01 import SQLGenerationOutput
                source = self.approvals.resume_sql(request_id, principal)
                if source is None:
                    return {'resume_query': False}
                return {'resume_query': True, 'schema': self.schema_tool.run(),
                    'candidate': SQLGenerationOutput(sql_query=source, tables_used=[],
                        query_plan_summary='Tiếp tục SQL đã lưu.'), 'status': '', 'error_code': None}
            graph.add_node('restore_query', restore_query)
            graph.add_edge(START, 'restore_query')
            graph.add_conditional_edges('restore_query',
                lambda s: 'validate_sql' if s.get('resume_query') else 'route_request')
        else:
            graph.add_edge(START, 'route_request')
        graph.add_conditional_edges('route_request', lambda s: END if s.get('answer') else 'semantic_answer' if s['route'] == 'semantic_answer' else 'parse_intent' if s['route'] == 'analytics' else 'support_reply')
        graph.add_edge('support_reply', END)
        graph.add_edge('semantic_answer', END)
        graph.add_conditional_edges('parse_intent', lambda s: 'format_output' if s.get('status') or s['attempts'] >= 3 else 'generate_sql')
        graph.add_conditional_edges('generate_sql', lambda s: 'format_output' if s.get('status') else 'validate_sql')
        def route(s):
            if not s.get('status'):
                return 'execute_sql'
            if s.get('error_code') in CORRECTABLE and s['attempts'] < 3:
                return 'generate_sql'
            return 'format_output'
        graph.add_conditional_edges('validate_sql', route)
        graph.add_conditional_edges('execute_sql',
            lambda s: 'generate_sql' if s.get('empty_result_correction') or (
                s['status'] == 'error' and s.get('error_code') in CORRECTABLE and s['attempts'] < 3
            ) else 'format_output')
        graph.add_conditional_edges('format_output', lambda s: 'compose_answer' if s['answer'].status in ('ok', 'no_data') else END)
        if self.reviewer is None:
            graph.add_edge('compose_answer', END)
        else:
            graph.add_edge('compose_answer', 'review_answer')
            graph.add_conditional_edges('review_answer', lambda s: {
                'revise': 'generate_sql', 'recompose': 'compose_answer',
            }.get(s.get('review_action'), END))
        try:
            final = graph.compile().invoke(state, {'recursion_limit': 30})
            return final['answer'], final.get('execution', ExecutionResult()), final
        except Exception as exc:
            # Preserve worker control-flow exceptions; never downgrade lost lease/cancel.
            if getattr(exc, 'worker_control', False):
                raise
            if isinstance(exc, ToolError) and exc.code == 'QUERY_REJECTED':
                return SQLAnswer(intent=IntentSpec.model_validate(state.get('intent', {})),
                    status='cannot_answer', attempts=state['attempts'],
                    answer_text='Quản trị viên đã từ chối truy vấn. Bạn có thể gửi câu hỏi mới với phạm vi nhỏ hơn.'), ExecutionResult(error_code=exc.code), latest
            # checkpoint owns durable attempt consumption; keep local count through a callback below.
            latest.setdefault('_eval_failure_stage', active_node['name'])
            latest.setdefault('_eval_failure_type', type(exc).__name__)
            safe_trace(request_id=request_id, stage=active_node['name'] or 'graph',
                       error_code=type(exc).__name__)
            answer = SQLAnswer(intent=IntentSpec(), status='error', attempts=min(3, latest['attempts']),
                               answer_text='Không thể xử lý câu hỏi. Vui lòng kiểm tra cấu hình hoặc thử lại.')
            return answer, ExecutionResult(error_code=exc.code if isinstance(exc, ToolError) else 'AGENT_ERROR'), latest
