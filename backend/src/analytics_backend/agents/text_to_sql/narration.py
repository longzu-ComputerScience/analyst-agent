"""Let the model write prose; bind all cell values locally after validation."""
import json
import re
from decimal import Decimal
from analytics_db_tools.output_safety import scan_output, safe_trace
from analytics_backend.agents.result_data import (
    UnsafeResultPayload, model_result_table, result_table_fallback, validate_model_payload,
)
from .answer_text import column_labels, _metric, _value, LABELS, COUNTS, MONEY, query_context

SLOT = re.compile(r'\[\[[a-z]+\d*\]\]')


def compose(model, question, answer, execution, principal, request_id, display_unit='vnd',
            response_preferences=None, review_feedback=None):
    profile = response_preferences or {}
    english = profile.get('language') == 'en'
    try:
        result_table = model_result_table(execution, answer.sql)
    except UnsafeResultPayload:
        return answer.model_copy(update={
            'answer_text': result_table_fallback(execution.row_count, english),
        })

    rows = execution.data
    context = query_context(answer.intent, principal).strip()
    if english:
        region = {'BAC': 'the North', 'TRUNG': 'the Central region', 'NAM': 'the South'}.get(principal.assigned_region)
        context = f'in {region}' if principal.role == 'regional_manager' and region else ''
        if answer.intent.time_range.start:
            context += f' from {answer.intent.time_range.start}'
        if answer.intent.time_range.end:
            context += f' to before {answer.intent.time_range.end}'
    slots = {'[[context]]': context.strip() or ('within your permitted data scope' if english else 'trong phạm vi dữ liệu bạn được xem')}
    labels = column_labels(rows)
    facts = []
    hints = {}
    single = len(rows) == 1 and len(rows[0]) == 1
    for row in rows:
        fact = {}
        for key, value in row.items():
            metric = _metric(key, answer.intent, single=single)
            token = f'[[v{len(slots)}]]'
            money = metric in MONEY or any(word in key.casefold() for word in ('doanh thu', 'gmv', 'giá trị đơn', 'tiền hoàn'))
            numeric = isinstance(value, (int, float, Decimal)) and not isinstance(value, bool)
            millions = display_unit == 'million_vnd' and money and numeric
            slots[token] = _value(Decimal(str(value)) / Decimal(1000000) if millions else value)
            if english and numeric:
                number = Decimal(str(value)) / Decimal(1000000) if millions else Decimal(str(value))
                text = format(number, ',f')
                slots[token] = text.rstrip('0').rstrip('.') if '.' in text else text
            numeric = isinstance(value, (int, float, Decimal)) and not isinstance(value, bool)
            hints[token] = {'unit': ('triệu đồng' if millions else COUNTS.get(metric) or ('đồng' if money else None)) if numeric else None,
                            'kind': 'number' if numeric else 'missing' if value is None else 'text'}
            if english:
                hints[token]['unit'] = {'triệu đồng': 'million VND', 'đồng': 'VND', 'đơn hàng': 'orders',
                    'khách hàng': 'customers', 'khách hàng khác nhau': 'distinct customers',
                    'sản phẩm': 'products', 'nhà bán': 'sellers', 'nhân viên': 'employees'}.get(hints[token]['unit'], hints[token]['unit'])
            fact[LABELS.get(metric, labels[key])] = token
        facts.append(fact)
    slots['[[rows]]'] = _value(len(execution.data))
    # Keep a checked copy of the complete table beside the slot-bound facts.
    scan_output(labels)
    try:
        extra = {'response_preferences': profile} if profile else {}
        payload = {
            'question': question,
            'status': answer.status,
            'rows': facts,
            'result_table': result_table,
            'truncated': execution.truncated,
            'summary_sampled': False,
            'result_count_token': '[[rows]]',
            'value_hints': hints,
            'context_token': '[[context]]',
            **extra,
        }
        if review_feedback:
            payload['review_feedback'] = review_feedback
            payload['previous_draft'] = answer.answer_text
        validate_model_payload(payload)
        response = model.compose_answer(**payload)
        text = response.answer_text.strip()
        if text.startswith('{'):
            wrapped = json.loads(text)
            if set(wrapped) != {'answer'} or not isinstance(wrapped['answer'], str):
                raise ValueError('INVALID_NARRATION_FORMAT')
            text = wrapped['answer'].strip()
            if text.startswith('{'):
                raise ValueError('INVALID_NARRATION_FORMAT')
        refs = SLOT.findall(text)
        if text.count('[[context]]') != 1 or any(ref not in slots for ref in refs):
            raise ValueError('INVALID_FACT_REFERENCE')
        if facts and not any(ref.startswith('[[v') for ref in refs):
            raise ValueError('MISSING_RESULT_REFERENCE')
        remaining = SLOT.sub('', text)
        for label in labels.values():
            remaining = remaining.replace(label, '')
        if re.search(r'\d|\[\[|\]\]', remaining):
            raise ValueError('UNBOUND_NUMBER')
        if not execution.truncated and 'một phần kết quả' in text.casefold():
            raise ValueError('FALSE_TRUNCATION_CLAIM')
        text = re.sub(r'\.\s*(\[\[context\]\])(?=\s*[.!?]?\s*$)', r' \1', text)
        text = SLOT.sub(lambda match: slots[match.group()], text)
        if not text.endswith(('.', '!', '?')):
            text += '.'
        if execution.truncated:
            text += '\nKết quả đang hiển thị đã được giới hạn, nên chưa phản ánh toàn bộ dữ liệu phù hợp.'
        scan_output(text)
        return answer.model_copy(update={'answer_text': text})
    except UnsafeResultPayload:
        return answer.model_copy(update={
            'answer_text': result_table_fallback(execution.row_count, english),
        })
    except Exception as exc:
        if getattr(exc, 'worker_control', False):
            raise
        safe_trace(request_id=request_id, stage='compose_answer', error_code='NARRATION_FALLBACK')
        return answer


def rewrite_support(model, question, answer, profile, request_id):
    if not hasattr(model, 'compose_support'):
        return answer
    try:
        response = model.compose_support(question=question, base_answer=answer.answer_text, response_preferences=profile)
        text = response.answer_text.strip()
        if text.startswith('{') and 'answer' in text:
            try:
                parsed = json.loads(text)
                if isinstance(parsed, dict) and 'answer' in parsed:
                    text = str(parsed['answer']).strip()
            except Exception:
                pass
        scan_output(text)
        return answer.model_copy(update={'answer_text': text})
    except Exception as exc:
        if getattr(exc, 'worker_control', False):
            raise
        safe_trace(request_id=request_id, stage='compose_support', error_code='NARRATION_FALLBACK')
        return answer
