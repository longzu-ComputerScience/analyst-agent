"""Deterministic conclusion and the RootCauseResult payload for the frontend.

Contribution rows always partition the total change (the cause found plus every
"rest" left at each level), and they are summed from query rows, not derived by
subtraction, so the reconciliation check can actually fail.
"""
from datetime import date
from .contribution import reconcile
from .dimensions import DIMENSIONS
from .metrics import METRICS

CAUSALITY = 'Đóng góp số học không tự chứng minh quan hệ nhân quả.'
STEP_STATUS_VI = {'todo': 'Chờ thực thi', 'doing': 'Đang thực thi', 'done': 'Hoàn tất',
                  'skipped': 'Bỏ qua', 'failed': 'Thất bại'}
SKIP_VI = {'query_limit': 'chạm giới hạn số truy vấn', 'depth_limit': 'chạm giới hạn độ sâu',
           'branch_too_small': 'nhánh còn lại quá nhỏ', 'not_applicable': 'không áp dụng cho thành phần đang phân tích',
           'fixed_by_scope': 'đã cố định bởi phạm vi câu hỏi hoặc quyền', 'failed': 'truy vấn lỗi'}


def fmt(value, digits=0) -> str:
    text = f'{abs(value):,.{digits}f}'.replace(',', '§').replace('.', ',').replace('§', '.')
    return ('-' if value < 0 else '') + text


def period_label(period) -> str:
    start, end = date.fromisoformat(period[0]), date.fromisoformat(period[1])
    months = (end.year - start.year) * 12 + end.month - start.month
    if start.day == 1 and end.day == 1 and months == 1:
        return f'tháng {start.month}/{start.year}'
    if start.day == 1 and end.day == 1 and months == 3 and start.month % 3 == 1:
        return f'quý {(start.month - 1) // 3 + 1}/{start.year}'
    return f'{start:%d/%m/%Y}–{end:%d/%m/%Y}'


def _row(label, previous, current, change, total, **extra):
    return {'label': label, 'previous': previous, 'current': current, 'change': change,
            'growth_percent': round((current - previous) / abs(previous) * 100, 2) if previous else None,
            'share_percent': round(change / total * 100, 2) if total else None, **extra}


def contribution_rows(plan) -> list[dict]:
    total = plan.premise['total_change']
    sign = plan.sign
    rows, chain = [], [f['label'] for f in plan.scope]
    for entry in plan.focus_path:
        if entry['dimension'] == 'metric':
            for rest in entry['rest']:
                s = rest['contribution'] / rest['delta'] if rest['delta'] else 1
                rows.append(_row(rest['label'], s * rest['v0'], s * rest['v1'], rest['contribution'], total,
                                 kind='rest', step_id=entry['step_id']))
            chain.append(entry['label'])
            continue
        prefix = ' × '.join(chain) or 'Toàn bộ'
        label = DIMENSIONS[entry['dimension']].label.lower()
        rows.append(_row(f'{prefix} — {label} khác', sign * entry['rest_previous'], sign * entry['rest_current'],
                         sign * entry['rest_change'], total, kind='rest', step_id=entry['step_id']))
        chain.append(entry['label'])
    dims = [f for f in plan.focus_path if f['dimension'] in DIMENSIONS]
    if dims:
        leaf = dims[-1]
        rows.append(_row(' × '.join(chain), sign * leaf['previous'], sign * leaf['current'], leaf['contribution'],
                         total, kind='cause', step_id=leaf['step_id']))
        return rows
    # No dimension branch: report the first completed breakdown as-is (top segments + the rest).
    first = next((s for s in plan.steps if s.kind == 'dimension' and s.status == 'done'), None)
    prefix = ' × '.join(chain)
    if first is None:
        metric_entry = next((f for f in plan.focus_path if f['dimension'] == 'metric'), None)
        if metric_entry:
            rows.append(_row(prefix, sign * metric_entry['previous'], sign * metric_entry['current'],
                             metric_entry['contribution'], total, kind='cause', step_id=metric_entry['step_id']))
        else:
            premise = plan.premise
            rows.append(_row(prefix or 'Toàn bộ phạm vi (chưa phân rã)', premise['baseline'], premise['current'],
                             total, total, kind='unanalyzed'))
        return rows
    ordered = sorted(first.rows, key=lambda r: abs(r['delta']), reverse=True)
    head, tail = ordered[:5], ordered[5:]
    for r in head:
        name = f'{prefix} × {r["label"]}' if prefix else r['label']
        rows.append(_row(name, sign * r['v0'], sign * r['v1'], sign * r['delta'], total, kind='segment',
                         step_id=first.step_id))
    if tail:
        rows.append(_row(f'{prefix} × các nhóm khác' if prefix else 'Các nhóm khác',
                         sign * sum(r['v0'] for r in tail), sign * sum(r['v1'] for r in tail),
                         sign * sum(r['delta'] for r in tail), total, kind='rest', step_id=first.step_id))
    return rows


def _events(plan) -> list[str]:
    keys = {f['dimension']: f['value'] for f in plan.scope + plan.focus_path}
    notes = []
    for event in plan.events:
        if all(event.get(f'{dim}_id') in (None, keys.get(dim)) for dim in ('region', 'channel', 'promotion')):
            notes.append(f'Sự kiện cùng kỳ và phạm vi: “{event["event_name"]}” ({event["event_date"]}). '
                         'Đây là bối cảnh, không phải bằng chứng số liệu.')
    return notes


def conclude(plan):
    """Fill plan.reconciliation and the human summary; mutate in place."""
    if plan.outcome in ('completed', 'limit_reached'):
        rows = contribution_rows(plan)
        plan.reconciliation = reconcile([r['change'] for r in rows], plan.premise['total_change'])


def _summary(plan, rows) -> str:
    metric = METRICS[plan.metric]
    premise = plan.premise or {}
    scope = ' × '.join(f['label'] for f in plan.scope)
    where = f' ({scope})' if scope else ''
    current, baseline = period_label(plan.periods['current']), period_label(plan.periods['baseline'])
    if plan.outcome == 'failed':
        return 'Chưa xác nhận được hiện tượng vì truy vấn kiểm tra ban đầu thất bại; mình chưa phân tích nguyên nhân.'
    v0, v1, delta = premise.get('baseline', 0), premise.get('current', 0), premise.get('total_change', 0)
    pct = premise.get('change_percent')
    moved = f'{"giảm" if delta < 0 else "tăng"} {fmt(abs(delta))} {metric.unit}' + (f' ({fmt(abs(pct), 1)}%)' if pct is not None else '')
    fact = f'{metric.label}{where} {current} {moved} so với {baseline} ({fmt(v0)} → {fmt(v1)}).'
    if plan.outcome == 'premise_false':
        claimed = 'giảm' if plan.periods.get('direction') == 'decrease' else 'tăng'
        return (f'Tiền đề chưa đúng: {metric.label.lower()}{where} {current} không {claimed} mà thực tế '
                f'{moved} so với {baseline} ({fmt(v0)} → {fmt(v1)}). Mình không dựng nguyên nhân cho một biến động không có thật.')
    if plan.outcome == 'no_change':
        return f'{fact} Mức thay đổi dưới 0,5% nên không có biến động đáng kể để phân tích.'
    if plan.outcome == 'incomplete_period':
        orders = premise.get('orders', {})
        return (f'{fact} Tuy nhiên kỳ so sánh chỉ có {fmt(orders.get("current", 0))} đơn so với '
                f'{fmt(orders.get("baseline", 0))} đơn của kỳ gốc, nhiều khả năng dữ liệu chưa đầy đủ; '
                'mình dừng lại thay vì quy kết nguyên nhân.')
    if plan.outcome == 'no_data':
        return f'Không có dữ liệu {metric.label.lower()}{where} trong {current} và {baseline} theo phạm vi quyền của bạn.'
    parts = [fact]
    path = [f for f in plan.focus_path]
    if [f for f in path if f['dimension'] in DIMENSIONS] or path:
        chain = ' × '.join([f['label'] for f in plan.scope] + [f['label'] for f in path])
        cause = next((r for r in rows if r.get('kind') == 'cause'), None)
        lead = f'Nguyên nhân chính khoanh vùng được: {chain}'
        if cause:
            lead += f', đóng góp {fmt(cause["change"])} {metric.unit} ({fmt(cause["share_percent"] or 0, 1)}% mức thay đổi)'
        parts.append(lead + '.')
        details = [f'{f["label"]}: {fmt(f["contribution"])} ({fmt(f["share_of_total"] * 100, 1)}%)' for f in path]
        parts.append('Đóng góp theo từng tầng: ' + '; '.join(details) + '.')
    else:
        parts.append('Biến động phân tán: không có nhánh nào chiếm ưu thế theo các chiều đã phân tích; '
                     'bảng dưới liệt kê các nhóm đóng góp lớn nhất.')
    if plan.outcome == 'limit_reached':
        names = ', '.join(DIMENSIONS[u['dimension']].label.lower() for u in plan.unanalyzed if u['dimension'] in DIMENSIONS)
        parts.append(f'Phân tích dừng vì chạm giới hạn; phần chưa phân tích: {names or "không còn"}.')
    return ' '.join(parts)


def build_result(plan) -> dict:
    metric = METRICS[plan.metric]
    rows = contribution_rows(plan) if plan.outcome in ('completed', 'limit_reached') else []
    premise = plan.premise or {}
    largest = max((r for r in rows if r.get('kind') in ('cause', 'segment')), key=lambda r: abs(r['change']), default=None)
    steps = [{'step_id': s.step_id, 'dimension': s.dimension, 'status': s.status,
              'status_label': STEP_STATUS_VI[s.status], 'description': s.description, 'sql': s.sql,
              'result_ref': s.sql_fingerprint, 'error_safe': s.error_safe,
              'skip_reason': SKIP_VI.get(s.skip_reason, s.skip_reason) if s.skip_reason else None,
              'decision': s.decision, 'attempts': s.attempts,
              'rows': s.rows[:12]} for s in plan.steps]
    caveats = list(dict.fromkeys(plan.caveats + _events(plan) + [CAUSALITY]))
    if any(s.dimension in ('category', 'product') and s.status == 'done' and s.metric == 'order_count'
           for s in plan.steps):
        caveats.append('Đơn có nhiều danh mục/sản phẩm được quy về một danh mục/sản phẩm đại diện để số đơn cộng đúng.')
    return {
        'status': plan.outcome,
        'summary': _summary(plan, rows),
        'context': {'period': f'{period_label(plan.periods["current"])} so với {period_label(plan.periods["baseline"])}',
                    'metric': metric.label,
                    'scope': ' × '.join(f['label'] for f in plan.scope) or 'Toàn quốc',
                    # Periods are bucketed by order_purchase_timestamp in every template (sql_builder).
                    'normalization': ('Chỉ đơn đã giao hoặc đã hoàn' if metric.eligible_only else 'Đơn ở mọi trạng thái')
                                     + ', theo ngày đặt hàng',
                    'citation': metric.citation},
        'query_latency_ms': round(sum(q.get('ms') or 0 for q in plan.query_log), 1) if plan.query_log else None,
        'premise': {k: premise.get(k) for k in ('status', 'baseline', 'current', 'total_change', 'change_percent', 'sql')},
        'steps': steps,
        'contribution_rows': rows,
        'contribution_summary': {
            'unit': metric.unit, 'total_change': premise.get('total_change', 0),
            'total_change_percent': premise.get('change_percent'),
            'largest': {'label': largest['label'], 'change': largest['change'],
                        'share_percent': largest['share_percent']} if largest else None},
        'causal_path': [{'dimension': f['dimension'], 'value': f['value'], 'label': f['label'],
                         'change': f['contribution'], 'share_percent': round(f['share_of_total'] * 100, 2)}
                        for f in plan.focus_path],
        'scope': plan.scope,
        'reconciliation': plan.reconciliation,
        'unanalyzed': [{**u, 'reason': SKIP_VI.get(u['reason'], u['reason'])} for u in plan.unanalyzed],
        'depth': plan.depth, 'query_count': plan.queries_used,
        'limits': plan.limits.model_dump(),
        'caveats': caveats,
        'plan': plan.model_dump(exclude={'catalogs', 'query_log'}),
    }
