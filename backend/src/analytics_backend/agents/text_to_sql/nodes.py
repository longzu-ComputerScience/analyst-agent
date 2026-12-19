import json
import logging
import re
from sqlglot import exp, parse
from sqlglot.errors import ParseError
from analytics_backend.schemas.uc01 import IntentSpec, SQLAnswer, AssistantMessage
from analytics_backend.memories.analysis_state import TurnPlan, merge_intent
from analytics_backend.memories.preferences import REGIONS
from analytics_backend.memories.context import prompt_schema
from analytics_backend.memories.catalog import resolve_filters
from analytics_backend.memories.tools import preference_message, preference_write_decision, confirmation_question
from analytics_backend.memories.presentation import build_presentation, is_note_key, STYLE_KEYS
from analytics_backend.agents.reviewer.fanout import order_payments_probe, read_fanout_counts
from analytics_backend.agents.reviewer.reviewer import SqlReviewer
from analytics_backend.retrieval.semantic_answer import clarify_unknown_definition
from analytics_db_tools.contracts import ExecutionResult, ToolError
from analytics_db_tools.schema_tool import format_schema_for_prompt
from analytics_db_tools.output_safety import safe_trace, scan_output
from analytics_db_tools.explain_tool import has_cartesian_join
from .support import support_answer
from .answer_text import result_text, query_context, column_labels, daily_maximum_text, monthly_gmv_difference_text
from .narration import compose, rewrite_support
from .empty_result import correct_empty_order_status

CORRECTABLE = {'SQL_PARSE_ERROR', 'UNKNOWN_TABLE', 'UNKNOWN_COLUMN', 'QUERY_ERROR', 'CARTESIAN_JOIN_BLOCKED'}


def _preserve_review_row_cap(question, previous_sql, revised_sql):
    """Keep an explicit result cap already present in the SQL sent for review."""
    requested = re.search(
        r'\btối\s+đa\s+([1-9][0-9]{0,3})\s+(?:sản phẩm|dòng|kết quả)\s*[.!?]?\s*$',
        question, re.IGNORECASE,
    )
    if not requested:
        return revised_sql
    try:
        previous = parse(previous_sql, read='postgres')
        revised = parse(revised_sql, read='postgres')
    except ParseError:
        return revised_sql
    if (len(previous) != 1 or len(revised) != 1
            or not isinstance(previous[0], exp.Query) or not isinstance(revised[0], exp.Query)):
        return revised_sql
    cap = int(requested[1])
    previous_limit = previous[0].args.get('limit')
    if not isinstance(previous_limit, exp.Limit) or previous_limit.expression != exp.Literal.number(cap):
        return revised_sql
    revised_limit = revised[0].args.get('limit')
    if revised_limit is not None and (
        not isinstance(revised_limit, exp.Limit)
        or not isinstance(revised_limit.expression, exp.Literal)
        or not revised_limit.expression.is_int
        or int(revised_limit.expression.this) <= cap
    ):
        return revised_sql
    return revised[0].limit(cap).sql(dialect='postgres')


def _merge_knowledge(exact, semantic, *, max_chunks=8):
    if not exact or not exact.chunks:
        return semantic
    if not semantic or not semantic.chunks:
        return exact
    if (exact.knowledge_version and semantic.knowledge_version
            and exact.knowledge_version != semantic.knowledge_version):
        return semantic

    chunks = []
    seen = set()
    for result in (exact, semantic):
        for chunk in result.chunks:
            key = chunk.get('chunk_id') or chunk['citation_ref']
            if key not in seen:
                seen.add(key)
                chunks.append(chunk)
            if len(chunks) >= max_chunks:
                break
        if len(chunks) >= max_chunks:
            break
    exact.chunks = chunks
    exact.retrieval_mode = f'exact_alias+{semantic.retrieval_mode}'
    return exact


class Nodes:
    def __init__(self, model, schema_tool, validator, executor, principal, request_id,
                 checkpoint, semantic_layer=None, semantic_answerer=None, *, approvals=None, reviewer=None):
        self.model, self.schema_tool, self.validator, self.executor = model, schema_tool, validator, executor
        self.principal, self.request_id, self.checkpoint = principal, request_id, checkpoint
        self.semantic_layer = semantic_layer
        self.semantic_answerer = semantic_answerer
        self.approvals = approvals
        self.reviewer = reviewer
        self.fanout_counts = {}

    def _retrieve_knowledge(self, question):
        exact_knowledge = None
        exact_retriever = getattr(type(self.semantic_layer), 'retrieve_exact_metrics', None)
        if callable(exact_retriever):
            try:
                exact_knowledge = self.semantic_layer.retrieve_exact_metrics(
                    question, role=self.principal.role)
            except Exception as e:
                logging.getLogger('analytics.nodes').warning(
                    'Exact metric lookup failed: %s', e)
        try:
            semantic_knowledge = self.semantic_layer.retrieve(
                question, role=self.principal.role)
        except Exception:
            if exact_knowledge and exact_knowledge.chunks:
                return exact_knowledge
            raise
        return _merge_knowledge(exact_knowledge, semantic_knowledge)

    def route_request(self, state):
        question = state['question'].casefold()
        definition_terms = (
            'định nghĩa', 'được tính', 'tính như thế nào', 'cách tính', 'là gì',
            'nghĩa là gì', 'được hiểu', 'xác định như thế nào', 'được xác định',
            'công thức', 'quy tắc tính', 'quy tắc được tính', 'cách xác định',
            'quy định', 'chính sách', 'tiêu chuẩn', 'tiêu chí', 'quy tắc', 'thế nào là',
        )
        asks_for_results = re.search(
            r'\b(?:(?:vẽ|tạo|lập|hiển thị)\s+(?:biểu đồ|đồ thị)|(?:hãy|vui lòng)\s+tính'
            r'|(?:là|bằng)\s+bao nhiêu|xếp hạng|kèm số liệu)\b', question)
        if (self.semantic_layer and self.semantic_answerer and not asks_for_results
                and any(term in question for term in definition_terms)):
            return {'route': 'semantic_answer', 'help_examples': False}
        if 'memory_context' in state and hasattr(self.model, 'plan_turn'):
            metadata = self.schema_tool.run()
            context = state['memory_context']
            plan = TurnPlan.model_validate(state['turn_plan'] if state.get('turn_plan') and
                (state.get('pending_memories') or not state.get('clarification'))
                else self.model.plan_turn(state['question'], context, prompt_schema(metadata)))
            knowledge = None
            if (self.semantic_layer and not state.get('pending_memories')
                    and (plan.clarification_question or plan.kind == 'clarification')):
                try:
                    knowledge = self._retrieve_knowledge(state['question'])
                    if knowledge and knowledge.chunks and knowledge.context:
                        revised = TurnPlan.model_validate(self.model.plan_turn(
                            state['question'], context, prompt_schema(metadata),
                            semantic_context=knowledge.context, clarification_question=plan.clarification_question))
                        if revised.kind in ('new', 'followup') and not revised.clarification_question:
                            plan = plan.model_copy(update={'kind': revised.kind, 'changes': revised.changes,
                                                           'clarification_question': None})
                        elif revised.clarification_question:
                            plan = plan.model_copy(update={'clarification_question': revised.clarification_question})
                except Exception as exc:
                    if getattr(exc, 'worker_control', False):
                        raise
                    logging.getLogger('analytics.nodes').warning(
                        'Clarification lookup or replanning failed: %s', type(exc).__name__)
            # Keep the validated plan durable before executing any preference writes.
            self.checkpoint({**state, 'turn_plan': plan.model_dump()}, 'uc04.plan')
            receipts = []
            messages = []
            pending = []
            for proposal in plan.preferences:
                decision = preference_write_decision(proposal, state['question'])
                if decision is not None:
                    receipt = decision
                elif not getattr(self, 'preference_writer', None):
                    receipt = {'status': 'rejected', 'code': 'WRITER_UNAVAILABLE'}
                else:
                    receipt = self.preference_writer(proposal)
                receipts.append(receipt)
                if receipt['status'] == 'confirmation_required':
                    pending.append(receipt)
                else:
                    messages.append(preference_message(proposal, receipt))
            updates = {'turn_plan': plan.model_dump(), 'memory_receipts': receipts,
                       'memory_message': ' '.join(messages), 'schema': metadata,
                       'pending_memories': pending, 'memory_choices': None,
                       'display_unit': plan.display_unit or context.get('preferences', {}).get('display_unit', 'vnd')}
            if knowledge and knowledge.chunks:
                updates['planning_knowledge'] = knowledge
            for proposal in plan.preferences:
                if proposal.scope == 'turn' and proposal.key == 'display_unit' and proposal.value in ('vnd', 'million_vnd'):
                    updates['display_unit'] = proposal.value
            if plan.display_unit is None:
                for receipt in receipts:
                    if receipt['status'] in ('saved', 'unchanged') and receipt['key'] == 'display_unit':
                        updates['display_unit'] = receipt['value_safe']
            profile_values = dict(context.get('preferences', {}))
            for receipt in receipts:
                if receipt['status'] in ('saved', 'unchanged', 'kept'):
                    if receipt.get('value_safe') is None:
                        profile_values.pop(receipt['key'], None)
                    else:
                        profile_values[receipt['key']] = receipt['value_safe']
            turn_presentation = plan.presentation.model_dump(exclude_none=True)
            for proposal in plan.preferences:
                if proposal.scope == 'turn':
                    if proposal.key in STYLE_KEYS:
                        turn_presentation[STYLE_KEYS[proposal.key]] = proposal.value
                    elif is_note_key(proposal.key):
                        turn_presentation.setdefault('notes', []).append(proposal.value)
            updates['response_preferences'] = build_presentation(profile_values, turn_presentation)
            if pending:
                question = confirmation_question(pending)
                updates.update(route='analytics', answer=SQLAnswer(intent=IntentSpec(is_ambiguous=True),
                    status='ambiguous', answer_text=(' '.join(messages) + ' ' + question).strip()))
                return updates
            unclear_memory = any(p.scope == 'uncertain' for p in plan.preferences)
            if plan.clarification_question or plan.kind == 'clarification' or unclear_memory:
                question = plan.clarification_question or ('Bạn muốn mình ghi nhớ sở thích nào và áp dụng cho lần này hay các lần sau?'
                    if unclear_memory else 'Bạn muốn tiếp tục phân tích nào?')
                updates.update(route='analytics', answer=SQLAnswer(intent=IntentSpec(is_ambiguous=True),
                    status='ambiguous', answer_text=(' '.join(messages) + ' ' + question).strip()))
            elif plan.kind == 'memory_only':
                updates.update(route='memory', answer=AssistantMessage(kind='memory',
                    answer_text=' '.join(messages) or 'Bạn muốn mình ghi nhớ sở thích nào?'))
            elif plan.kind == 'support':
                decision = self.model.route_request(state['question'])
                updates.update(route=decision.kind, help_examples=decision.examples_requested)
            else:
                updates['route'] = 'analytics'
            return updates
        decision = self.model.route_request(state['question'])
        return {'route': decision.kind, 'help_examples': decision.examples_requested}

    def semantic_answer(self, state):
        knowledge = self._retrieve_knowledge(state['question'])
        additional = self.semantic_answerer.search_more(state['question'], knowledge.chunks,
            self.semantic_layer, self.principal.role)
        if additional:
            knowledge.chunks = (knowledge.chunks + additional)[:8]
        self.checkpoint(state, 'semantic_answer.compose')
        generated = self.semantic_answerer.answer(state['question'], knowledge.chunks)
        retrieved_refs = {chunk['citation_ref'] for chunk in knowledge.chunks}
        claim_refs = {citation for claim in generated.claims for citation in claim.citations}
        cited_refs = claim_refs or set(generated.citations)
        # Only accept references that came from the exact retrieved context.
        if (not cited_refs.issubset(retrieved_refs) or not set(generated.citations).issubset(retrieved_refs)
                or (claim_refs and not set(generated.citations).issubset(claim_refs))
                or (not generated.abstained and not cited_refs)
                or (not generated.abstained and (not generated.claims or any(
                    not claim.text.strip() or not claim.citations for claim in generated.claims)))):
            generated.abstained = True
            generated.citations = []
            generated.claims = []
        if generated.abstained:
            generated = clarify_unknown_definition(generated)
        else:
            used_refs = {citation for claim in generated.claims for citation in claim.citations}
            citation_order = [chunk['citation_ref'] for chunk in knowledge.chunks
                if chunk['citation_ref'] in used_refs]
            source_labels = {citation: f'S{index}' for index, citation in enumerate(dict.fromkeys(citation_order), 1)}
            generated.citations = list(source_labels)
            generated.answer_text = ' '.join(
                f"{claim.text.strip()} {' '.join(f'[{source_labels[ref]}]' for ref in dict.fromkeys(claim.citations))}"
                for claim in generated.claims)
        citation_chunks = {}
        for chunk in knowledge.chunks:
            ref = chunk['citation_ref']
            if generated.abstained or ref not in generated.citations:
                continue
            citation_chunks.setdefault(ref, []).append(chunk)
        citations = [{'id': source_labels[ref], 'title': group[0]['metadata'].get('title', ref),
            'content': '\n\n'.join(chunk['content'] for chunk in group),
            'version': str(group[0]['version']), 'source_ref': ref}
            for ref, group in citation_chunks.items()]
        answer = AssistantMessage(kind='semantic_answer', answer_text=generated.answer_text, citations=citations,
            knowledge_version=knowledge.knowledge_version, retrieval_mode=knowledge.retrieval_mode)
        scan_output(answer.model_dump())
        return {'answer': answer, 'knowledge_version': knowledge.knowledge_version}

    def support_reply(self, state):
        answer = support_answer(state['route'], examples=state.get('help_examples', False))
        if state.get('response_preferences') and not getattr(self.model, 'uc04_deterministic_narration', False):
            answer = rewrite_support(self.model, state['question'], answer, state['response_preferences'], self.request_id)
        if state.get('memory_message'):
            answer = answer.model_copy(update={'answer_text': state['memory_message'] + '\n' + answer.answer_text})
        return {'answer': answer}

    def parse_intent(self, state):
        plan = TurnPlan.model_validate(state['turn_plan']) if state.get('turn_plan') else None
        lookup_question = state['question']
        if plan:
            base = state['memory_context']['analysis_state']
            if plan.kind == 'followup' and not base.get('metric'):
                return {'intent': IntentSpec(is_ambiguous=True, clarification_question='Bạn muốn tiếp tục chỉ số và kỳ nào?').model_dump(), 'status': 'ambiguous'}
            intent = merge_intent(base, plan.changes, fresh=plan.kind == 'new')
            if plan.kind == 'followup' and intent.metric:
                lookup_question += f'\nChỉ số phân tích: {intent.metric}'
        knowledge = None
        should_retrieve = False
        if self.semantic_layer:
            settings = getattr(self.model, 'settings', None)
            if settings and getattr(settings, 'uc02_sql_context_enabled', False):
                should_retrieve = True
            elif settings is None:
                should_retrieve = True
        if should_retrieve and self.semantic_layer:
            try:
                if lookup_question == state['question']:
                    knowledge = state.get('planning_knowledge')
                knowledge = knowledge or self._retrieve_knowledge(lookup_question)
            except Exception as e:
                logging.getLogger('analytics.nodes').warning('Semantic layer retrieve failed: %s', e)
                knowledge = None
        metadata = self.schema_tool.run()
        if plan:
            # Nếu turn_plan chưa trích xuất được metric/dimension/filter, dùng schema-aware parse_intent làm fallback
            if not intent.metric and not intent.dimensions and not intent.filters:
                fallback_intent = self.model.parse_intent(state['question'], format_schema_for_prompt(metadata) +
                    ('\n\nNGỮ CẢNH SEMANTIC (dùng đúng định nghĩa, không suy diễn):\n' + knowledge.context if knowledge and knowledge.chunks else ''))
                if fallback_intent.metric or fallback_intent.dimensions or fallback_intent.filters:
                    intent = fallback_intent
                elif fallback_intent.is_ambiguous and fallback_intent.clarification_question:
                    intent = fallback_intent

            if not intent.metric and (intent.dimensions or intent.filters):
                intent.metric = 'list'
            elif not intent.metric and not intent.dimensions and not intent.cannot_answer_reason:
                # Only ambiguous when the answer could exist but the question is unclear.
                # A missing data source is final, so it must not turn into a clarification.
                intent.is_ambiguous = True
                intent.clarification_question = (
                    plan.clarification_question
                    or intent.clarification_question
                    or 'Bạn có thể nói rõ hơn bạn muốn tra cứu thông tin hay phân tích chỉ số nào cụ thể (ví dụ: doanh thu, số đơn, danh sách kênh...)?'
                )
            preferences = state['memory_context'].get('preferences', {})
            if plan.kind == 'new' and not any('region' in key or 'miền' in key for key in intent.filters):
                if preferences.get('default_region'):
                    intent.filters['region_id'] = REGIONS[preferences['default_region']]
        else:
            intent = self.model.parse_intent(state['question'], format_schema_for_prompt(metadata) +
                ('\n\nNGỮ CẢNH SEMANTIC (dùng đúng định nghĩa, không suy diễn):\n' + knowledge.context if knowledge and knowledge.chunks else ''))

        years = re.findall(r'\bnăm\s+(\d{4})\b', state['question'], flags=re.IGNORECASE)
        explicit_period = re.search(r'\d{1,4}[-/]\d|(?:tháng|quý)\s+(?:\d+\b|[IVX]+\b)|(?:từ|trước|sau|đến)\s+năm', state['question'], flags=re.IGNORECASE)
        if len(years) == 1 and not explicit_period:
            year = int(years[0])
            if 1 <= year < 9999 and intent.time_range.start == f'{year:04d}-01-01' and intent.time_range.end == f'{year:04d}-12-31':
                # A whole calendar year uses an exclusive January boundary, not December 31.
                intent.time_range.end = f'{year + 1:04d}-01-01'
        intent = resolve_filters(intent, metadata)
        # A missing data source is final: no clarification can conjure the source, so
        # cannot_answer wins even when a clarification question was also produced.
        if intent.cannot_answer_reason:
            intent.is_ambiguous = False
            intent.clarification_question = None
        status = 'ambiguous' if intent.is_ambiguous else 'cannot_answer' if intent.cannot_answer_reason else ''
        return {'schema': metadata, 'intent': intent.model_dump(), 'status': status,
                'semantic_context': knowledge.context if knowledge else '',
                'semantic_citations': [c['citation_ref'] for c in knowledge.chunks] if knowledge else [],
                'citations': [{'id': c['citation_ref'], 'title': c['metadata'].get('title', c['citation_ref']),
                    'content': c['content'], 'version': str(c['version']), 'source_ref': c['citation_ref']}
                    for c in knowledge.chunks] if knowledge else [],
                'knowledge_version': knowledge.knowledge_version if knowledge else None}

    def generate_sql(self, state):
        attempts = state.get('attempts', 0) + 1
        correction = state.get('empty_result_correction')
        started = {**state, 'attempts': attempts}
        if correction:
            started['empty_result_retry_used'] = True
        # Persist consumption BEFORE the external call, including on crash/lease loss.
        self.checkpoint(started, 'generate_sql')
        if correction:
            safe_trace(request_id=self.request_id, stage='uc01.empty_result_retry',
                       attempts=attempts, error_code='ORDER_STATUS_ALIAS')
            return {
                'attempts': attempts, 'empty_result_retry_used': True, 'empty_result_correction': None,
                'candidate': state['candidate'].model_copy(update={'sql_query': correction}),
                'status': '', 'error_code': None, 'validation': None, 'execution': None,
                'answer': None, 'review_action': None,
            }
        question = state['question']
        if state.get('turn_plan') and state['turn_plan'].get('kind') == 'followup':
            recent = state.get('memory_context', {}).get('recent_turns', [])
            if recent and recent[-1].get('question'):
                question = f"{question} (Tiếp nối câu hỏi: '{recent[-1]['question']}')"
        error_context = {
            'code': state.get('error_code'),
            'previous_sql': state['candidate'].sql_query if state.get('candidate') else None,
            'review_findings': state.get('review_feedback'),
        }
        if error_context['code'] == 'UNKNOWN_TABLE':
            error_context['repair_instruction'] = (
                'Đối chiếu mọi bảng nguồn trong FROM/JOIN với schema_context. '
                'Tên CTE phải được khai báo trong WITH trước khi tham chiếu. '
                'Chỉ thay nguồn bằng bảng có thật và giữ nguyên chỉ số, bộ lọc, thời gian. '
                'Nếu schema không có nguồn phù hợp, trả cannot_answer_reason.'
            )
        elif error_context['code'] == 'REVIEW_REQUEST_CHANGES':
            error_context['repair_instruction'] = (
                'Chỉ sửa lỗi có bằng chứng mà Reviewer nêu. '
                'Giữ nguyên các cột đầu ra, thứ tự, giới hạn số dòng và phạm vi người dùng yêu cầu.'
            )
        candidate = self.model.generate_sql(question=question, intent_spec=state['intent'],
            schema_context=prompt_schema(state['schema']) if state.get('memory_context') is not None else format_schema_for_prompt(state['schema']), attempt_number=attempts,
            error_context=error_context,
            policy_context=self.validator.policy,
            semantic_context=state.get('semantic_context', ''),
            semantic_citations=state.get('semantic_citations', []),
            principal={'role': self.principal.role, 'scopes': self.principal.scopes, 'assigned_region': self.principal.assigned_region})
        if state.get('review_feedback') and error_context['previous_sql'] and candidate.sql_query:
            revised_sql = _preserve_review_row_cap(state['question'], error_context['previous_sql'], candidate.sql_query)
            if revised_sql != candidate.sql_query:
                candidate = candidate.model_copy(update={'sql_query': revised_sql})
        return {'attempts': attempts, 'candidate': candidate, 'error_code': None,
                'status': 'permission_denied' if candidate.permission_denied_reason else 'cannot_answer' if candidate.cannot_answer_reason else '',
                'validation': None, 'execution': None, 'answer': None, 'review_action': None}

    def validate_sql(self, state):
        result = self.validator.run(state['candidate'].sql_query, state['schema'], self.principal, self.request_id)
        status = ''
        error = result.errors[0].code if result.errors else None
        if not result.is_valid:
            status = 'permission_denied' if result.policy_decision.startswith('deny') or result.policy_decision == 'masking_policy_missing' else 'error'
        elif has_cartesian_join(result.normalized_sql):
            status, error = 'error', 'CARTESIAN_JOIN_BLOCKED'
        return {'validation': result, 'status': status, 'error_code': error}

    def execute_sql(self, state):
        validation = state['validation']
        query = validation.validated_query
        if self.approvals:
            try:
                self.checkpoint(state, 'execute_sql.explain')
                estimate = self.executor.explain(query, self.request_id)
                alternatives = []
                # Only offer a measured cheaper preview; never silently change time/metric.
                if estimate['total_cost'] > self.approvals.cost_threshold and not estimate['has_cartesian_join']:
                    import sqlglot
                    source = sqlglot.parse_one(state['candidate'].sql_query, read='postgres')
                    source = source.limit(100).sql(dialect='postgres')
                    alt = self.validator.run(source, state['schema'], self.principal, self.request_id)
                    if alt.is_valid and alt.validated_query.sql != query.sql:
                        alt_estimate = self.executor.explain(alt.validated_query, self.request_id)
                        if not alt_estimate['has_cartesian_join'] and alt_estimate['total_cost'] < estimate['total_cost']:
                            alternatives.append((alt.validated_query, source, alt_estimate))
                self.checkpoint(state, 'execute_sql.authorize')
                authorization = self.approvals.authorize(query, self.request_id, self.principal,
                    estimate, state['candidate'].sql_query, alternatives)
                self.checkpoint(state, 'execute_sql.select')
                result = self.executor.run(query, self.request_id, masked_columns=validation.masked_columns,
                                           authorization=authorization)
                if result.success and getattr(authorization, 'preview', False):
                    result.approved_preview = True
                self.approvals.completed(self.request_id, query, result)
            except ToolError as exc:
                result = ExecutionResult(error_code=exc.code)
        else:
            result = self.executor.run(query, self.request_id, masked_columns=validation.masked_columns)
        status = ('ok' if result.data else 'no_data') if result.success else 'permission_denied' if result.error_code == 'PERMISSION_DENIED' else 'error'
        correction = None
        if (status == 'no_data' and not result.approved_preview and not result.truncated
                and state['attempts'] < 3 and not state.get('empty_result_retry_used') and query.source_sql):
            correction = correct_empty_order_status(query.source_sql)
        return {'execution': result, 'status': status, 'error_code': result.error_code,
                'empty_result_correction': correction,
                'execution_time_ms': state.get('execution_time_ms', 0) + result.execution_time_ms}

    def format_output(self, state):
        intent = IntentSpec.model_validate(state.get('intent', {}))
        status = state.get('status') or 'error'
        execution = state.get('execution') or ExecutionResult(error_code=state.get('error_code'))
        validation = state.get('validation')
        messages = {
            'no_data': f'Mình chưa tìm thấy dữ liệu phù hợp{query_context(intent, self.principal)}. Bạn có thể kiểm tra lại thời gian hoặc điều kiện muốn xem.',
            'ambiguous': intent.clarification_question or 'Bạn vui lòng làm rõ yêu cầu.',
            'cannot_answer': intent.cannot_answer_reason or 'Mình chưa có đủ nguồn dữ liệu để trả lời câu hỏi này.',
            'permission_denied': 'Mình chưa thể xem phần dữ liệu này với quyền của tài khoản hiện tại. Bạn có thể hỏi về dữ liệu trong phạm vi được cấp.',
            'error': 'Mình chưa xử lý được yêu cầu này. Bạn thử lại sau một chút nhé.',
        }
        text = messages.get(status, '')
        errors = {
            'CARTESIAN_JOIN_BLOCKED': 'Truy vấn bị chặn do phép nối không có điều kiện. Hãy thu hẹp hoặc sửa cách nối dữ liệu.',
            'EXPLAIN_FAILED': 'Không thể ước tính chi phí, nên truy vấn chưa được chạy.',
            'QUERY_TIMEOUT': 'Truy vấn đã bị hủy vì vượt thời gian cho phép.',
            'EXECUTION_UNCERTAIN': 'Lượt trước có thể đã bắt đầu chạy. Hệ thống dừng để tránh chạy lặp.',
        }
        if state.get('error_code') in errors:
            text = errors[state['error_code']]
        if status not in ('ok', 'no_data') and state.get('memory_message'):
            text = state['memory_message'] + '\n' + text
        if status == 'ok':
            text = result_text(intent, execution, self.principal, state.get('display_unit', 'vnd'))
        success = status in ('ok', 'no_data') and execution.success
        answer = SQLAnswer(intent=intent, sql=validation.normalized_sql if success else None,
            tables_used=validation.tables if success else [], attempts=state.get('attempts', 0),
            result_preview=execution.data[:50] if success else [], answer_text=text, status=status,
            column_labels=column_labels(execution.data) if success else {},
            execution_time_ms=state.get('execution_time_ms', 0))
        answer.semantic_citations = state.get('semantic_citations', [])
        answer.citations = state.get('citations', [])
        answer.knowledge_version = state.get('knowledge_version')
        try:
            # Contact projections are always masked by the policy adapter.
            scan_output(answer.model_dump())
        except ValueError:
            answer = SQLAnswer(intent=IntentSpec(), attempts=state.get('attempts', 0),
                               status='error', answer_text='Kết quả bị chặn bởi kiểm tra dữ liệu nhạy cảm.')
            execution = ExecutionResult(error_code='PII_OUTPUT_BLOCKED')
        return {'answer': answer, 'execution': execution}

    def compose_answer(self, state):
        execution = state['execution']
        if state.get('review_action') == 'recompose':
            previous = state['answer']
            memory = state.get('memory_message')
            if memory:
                previous = previous.model_copy(update={'answer_text': previous.answer_text.removeprefix(memory + '\n')})
            answer = compose(self.model, state['question'], previous, execution, self.principal, self.request_id,
                             display_unit=state.get('display_unit', 'vnd'),
                             response_preferences=state.get('response_preferences'),
                             review_feedback=state['review_feedback'])
            if memory:
                answer = answer.model_copy(update={'answer_text': memory + '\n' + answer.answer_text})
            return {'answer': answer}
        if execution.approved_preview:
            # Describe only the subset that the approver selected. The table carries its values.
            if (state.get('response_preferences') or {}).get('language') == 'en':
                text = f'The approved preview returned {execution.row_count} rows. This is a partial result.'
            else:
                text = f'Phương án xem trước đã duyệt trả về {execution.row_count} dòng. Đây là một phần kết quả.'
            if state.get('memory_message'):
                text = state['memory_message'] + '\n' + text
            return {'answer': state['answer'].model_copy(update={'answer_text': text})}
        preferences = state.get('response_preferences') or {}
        maximum = daily_maximum_text(state['question'], state['answer'].intent, execution,
                                     self.principal, state.get('display_unit', 'vnd'),
                                     english=preferences.get('language') == 'en')
        if not maximum and preferences.get('language') != 'en':
            maximum = monthly_gmv_difference_text(state['question'], state['answer'].intent, execution,
                                                  state.get('display_unit', 'vnd'))
        if maximum:
            text = state['memory_message'] + '\n' + maximum if state.get('memory_message') else maximum
            return {'answer': state['answer'].model_copy(update={'answer_text': scan_output(text)})}
        if 'memory_context' in state and getattr(self.model, 'uc04_deterministic_narration', False):
            answer = state['answer']
            if state.get('memory_message'):
                answer = answer.model_copy(update={'answer_text': state['memory_message'] + '\n' + answer.answer_text})
            return {'answer': answer}
        answer = compose(self.model, state['question'], state['answer'], state['execution'],
                         self.principal, self.request_id, display_unit=state.get('display_unit', 'vnd'),
                         response_preferences=state.get('response_preferences'))
        if state.get('memory_message'):
            answer = answer.model_copy(update={'answer_text': state['memory_message'] + '\n' + answer.answer_text})
        return {'answer': answer}

    def _fanout_review_input(self, state):
        execution = state['execution']
        if (not isinstance(self.reviewer, SqlReviewer) or not execution.success or not execution.data
                or execution.approved_preview or execution.truncated):
            return {}
        query = state['validation'].validated_query
        if query is None or not query.source_sql:
            return {}
        probe_sql = order_payments_probe(query.source_sql)
        if probe_sql is None:
            return {}
        if query.fingerprint not in self.fanout_counts:
            self.fanout_counts[query.fingerprint] = None
            run_probe = getattr(self.executor, 'run_review_probe', None)
            if callable(run_probe) and state.get('review_action') != 'recompose':
                self.fanout_counts[query.fingerprint] = self._measure_fanout(probe_sql, state['schema'])
        return {'fanout_checked': True, 'fanout_counts': self.fanout_counts[query.fingerprint]}

    def _measure_fanout(self, sql, schema):
        error_code = None
        try:
            validation = self.validator.run(sql, schema, self.principal, self.request_id, max_rows=1)
            if not validation.is_valid or not validation.validated_query or validation.masked_columns:
                error_code = validation.errors[0].code if validation.errors else 'REVIEW_PROBE_REJECTED'
                return None
            # A probe uses the normal caller policy and its own automatic budget.
            # It never enters the approval pause/resume workflow.
            result = self.executor.run_review_probe(validation.validated_query, self.request_id)
            counts = read_fanout_counts(result)
            if counts is None:
                error_code = result.error_code or 'REVIEW_PROBE_RESULT_INVALID'
            return counts
        except Exception as exc:
            if getattr(exc, 'worker_control', False):
                raise
            error_code = exc.code if isinstance(exc, ToolError) else 'REVIEW_PROBE_UNAVAILABLE'
            return None
        finally:
            safe_trace(request_id=self.request_id, stage='uc06.fanout_probe', error_code=error_code)

    def review_answer(self, state):
        """Review the completed draft and identify what needs correction."""
        from analytics_db_tools.contracts import ExecutionResult
        from analytics_backend.schemas.uc01 import SQLAnswer
        from analytics_backend.agents.reviewer.schemas import ReviewReport
        if self.reviewer is None:
            return {'review_action': 'approve'}
        answer = state['answer']
        rounds = state.get('review_rounds', 0) + 1
        report = self.reviewer.review(
            question=state['question'],
            sql=state['validation'].normalized_sql,
            intent=state.get('intent', {}),
            execution=state['execution'],
            draft_answer=answer.answer_text,
            **self._fanout_review_input(state),
        )
        report = ReviewReport.model_validate(report)
        public = report.presentation()
        summary = {'round': rounds, 'verdict': report.verdict, 'source': report.source,
                   'findings': [f.model_dump() for f in report.findings]}
        if report.verdict == 'approve':
            public['data_verified'] = True
            return {'review_rounds': rounds, 'review_summary': summary,
                    'review_action': 'approve',
                    'answer': answer.model_copy(update={'review_report': public})}

        blockers = [finding for finding in report.findings if finding.severity == 'error']
        active_findings = blockers if blockers else list(report.findings)
        answer_only = bool(active_findings) and all(
            finding.repair_target == 'answer' for finding in active_findings)
        data_verified = answer_only and report.source == 'llm_and_rules'
        if (report.source == 'unavailable' and state.get('review_action') == 'recompose'
                and (state.get('review_summary') or {}).get('data_verified')):
            data_verified = True
        summary['data_verified'] = data_verified
        answer_repairs = state.get('answer_repairs', 0)
        if not state['execution'].approved_preview and report.source != 'unavailable':
            feedback = active_findings if answer_only else report.findings
            revision = {'review_rounds': rounds, 'review_summary': summary,
                        'review_feedback': [{'category': f.category, 'evidence': f.evidence,
                                             'suggestion': f.suggestion} for f in feedback]}
            if answer_only and not answer_repairs:
                return {**revision, 'review_action': 'recompose', 'answer_repairs': 1}
            if not answer_only and rounds - answer_repairs <= 2 and state.get('attempts', 0) < 3:
                return {**revision, 'review_action': 'revise', 'status': 'error',
                        'error_code': 'REVIEW_REQUEST_CHANGES'}

        if data_verified and state['execution'].success:
            public.update(status='data_verified', data_verified=True)
            english = (state.get('response_preferences') or {}).get('language') == 'en'
            if answer.status == 'no_data':
                message = ('The verified query returned no rows in the requested scope.' if english
                           else 'Truy vấn đã kiểm tra không trả về dòng nào trong phạm vi được hỏi.')
            else:
                message = ('The data has been verified. You can review the table below. '
                           'I could not verify the requested conclusion.' if english else
                           'Mình đã kiểm tra dữ liệu. Bạn có thể xem bảng bên dưới. '
                           'Phần kết luận theo yêu cầu hiện chưa được xác nhận.')
            return {'review_rounds': rounds, 'review_summary': summary, 'review_action': 'publish_data',
                    'answer': answer.model_copy(update={'answer_text': message, 'review_report': public})}

        # Fail closed: do not publish an unverified SQL result as a success.
        if report.source == 'unavailable':
            message = report.summary
        elif any('DROP' in f.evidence.upper() or 'INJECTION' in f.evidence.upper() or 'DROP' in report.summary.upper() for f in report.findings):
            message = 'Reviewer đã chặn công bố kết quả do phát hiện chỉ thị can thiệp cấu trúc dữ liệu nguy hiểm (DROP/ALTER/DELETE).'
        else:
            message = report.summary or 'Reviewer phát hiện điểm chưa an toàn; mình không công bố kết quả chưa được xác minh.'
        blocked = SQLAnswer(intent=answer.intent, attempts=state.get('attempts', 0),
                            status='cannot_answer', answer_text=message,
                            review_report=public)
        return {'review_rounds': rounds, 'review_summary': summary,
                'review_action': 'halt', 'status': 'cannot_answer',
                'answer': blocked, 'execution': ExecutionResult(error_code='REVIEW_REJECTED')}
