"""Validate typed claims against role-bound cells, then render controlled prose."""
import re
from decimal import Decimal

from analytics_backend.agents.text_to_sql.answer_text import COUNTS, LABELS, MONEY, _value
from analytics_backend.schemas.uc03 import ClaimPlan
from .charts import folded, number, period, safe_label

NAMES = {**LABELS, 'orders': 'Số đơn hàng', 'sales': 'Doanh số',
         'customers': 'Số khách hàng', 'transactions': 'Số giao dịch',
         'units': 'Số lượng', 'quantity': 'Số lượng'}
SCALES = {'raw': Decimal(1), 'million_vnd': Decimal(10**6), 'billion_vnd': Decimal(10**9)}
UNITS = {'million_vnd': ' triệu đồng', 'billion_vnd': ' tỷ đồng'}


def percent_metric(metric):
    return metric.endswith(' (%)') or bool(re.search(r'(?:pct|percent|phan_tram)', folded(metric)))


def amount_unit(metric, unit):
    if unit != 'raw':
        if metric not in MONEY and not re.search(r'vnd|doanh_thu', folded(metric)):
            raise ValueError('UC03_UNIT_MISMATCH')
        return UNITS[unit]
    if metric in MONEY:
        return ' đồng'
    return '%' if percent_metric(metric) else ''


def close_enough(shown, expected, integer_count=False):
    if expected == 0 or integer_count:
        return shown == expected
    return abs(shown - expected) <= abs(expected) * Decimal('0.01')


def displayed_number(text, suffix):
    text = text.strip()
    if suffix and text.endswith(suffix.strip()):
        text = text[:-len(suffix.strip())].strip()
    if not re.fullmatch(r'[+-]?(?:\d{1,3}(?:\.\d{3})+|\d+)(?:,\d+)?', text):
        raise ValueError('UC03_VALUE_MISMATCH')
    return Decimal(text.replace('.', '').replace(',', '.'))


def bind(shape, claim, limited):
    """Return the computed number, direction, source cells and final fact text."""
    kind, metric, axis, key, base = claim.kind, claim.metric, claim.dimension, claim.row_key, claim.base_row_key
    if metric not in shape.metrics or not 0 <= key < len(shape.rows):
        raise ValueError('UC03_CELL_INVALID')
    if axis is not None and axis not in (*shape.groups, *shape.times):
        raise ValueError('UC03_DIMENSION_INVALID')
    if kind != 'value' and (axis is None or len(shape.roles) != 2 or not shape.unique(axis) or limited):
        raise ValueError('UC03_SCOPE_INVALID')
    if kind == 'value' and axis is None and any(shape.unique(a) for a in (*shape.groups, *shape.times)):
        raise ValueError('UC03_DIMENSION_INVALID')

    evidence = []

    def cell(i):
        if not 0 <= i < len(shape.rows):
            raise ValueError('UC03_CELL_INVALID')
        row = shape.rows[i]
        if axis is not None:
            if not safe_label(row.get(axis)):
                raise ValueError('UC03_DIMENSION_INVALID')
            evidence.append({'column': axis, 'row_key': i, 'value': row[axis]})
        val = number(row.get(metric))
        if val is None:
            raise ValueError('UC03_VALUE_MISSING')
        evidence.append({'column': metric, 'row_key': i, 'value': row[metric]})
        return val

    comparison = kind in ('percent_change', 'point_change')
    if comparison != (base is not None):
        raise ValueError('UC03_BASE_INVALID')
    original = cell(base) if comparison else None
    current = cell(key)
    label = shape.rows[key].get(axis) if axis else None
    label_text = NAMES.get(metric, metric.replace('_', ' ')[:1].upper() + metric.replace('_', ' ')[1:])
    subject = f'{label_text} tại «{label}»' if axis else label_text
    base_label = shape.rows[base][axis] if comparison else None
    direction = None
    suffix = amount_unit(metric, claim.unit)
    expected = current / SCALES[claim.unit]
    if kind == 'highest':
        values = [number(r.get(metric)) for r in shape.rows]
        if len([v for v in values if v is not None]) < 2 or any(v is not None and v > current for v in values):
            raise ValueError('UC03_RANK_INVALID')
        strongest = 'đồng hạng cao nhất' if values.count(current) > 1 else 'đạt mức cao nhất'
        claim_text = f'{subject} {strongest} trong các dòng có số liệu ({_value(expected)}{suffix}).'
    elif comparison:
        if (key == base or claim.unit != 'raw' or axis in shape.times
                and period(label, axis) <= period(base_label, axis)):
            raise ValueError('UC03_BASE_INVALID')
        delta = current - original
        direction = 'up' if delta > 0 else 'down' if delta < 0 else 'equal'
        if kind == 'point_change':
            if not percent_metric(metric):
                raise ValueError('UC03_UNIT_MISMATCH')
            expected = abs(delta)
            suffix = ' điểm phần trăm'
        else:
            if original <= 0 or percent_metric(metric) or 'rate' in folded(metric):
                raise ValueError('UC03_BASE_INVALID')
            expected = abs(Decimal(100) * delta / original)
            suffix = '%'
        # Six significant digits keep rounding well inside the 1% tolerance.
        display = _value(Decimal(format(expected, '.6g')))
        relation = 'cao hơn' if direction == 'up' else 'thấp hơn'
        claim_text = (f'{subject} {relation} «{base_label}» {display}{suffix}.' if direction != 'equal'
                      else f'{subject} bằng «{base_label}» (chênh lệch {display}{suffix}).')
    else:
        verb = 'là' if axis else 'ghi nhận được là'
        claim_text = f'{subject} {verb} {_value(expected)}{suffix}.'
    return {'claim': claim_text, 'evidence': evidence}, expected, suffix, label, base_label, direction


def evaluate(shape, proposal, limited):
    plan = ClaimPlan.model_validate(proposal.model_dump(include=set(ClaimPlan.model_fields)))
    _, expected, suffix, label, base_label, direction = bind(shape, plan, limited)
    if (type(label) is not type(proposal.label) or label != proposal.label or
            type(base_label) is not type(proposal.base_label) or base_label != proposal.base_label):
        raise ValueError('UC03_LABEL_MISMATCH')
    if direction != proposal.direction:
        raise ValueError('UC03_DIRECTION_MISMATCH')
    integral = (plan.kind in ('value', 'highest') and plan.unit == 'raw' and
                (plan.metric in COUNTS or re.search(r'count|orders|quantity|units', folded(plan.metric))))
    if not close_enough(displayed_number(proposal.displayed, suffix), expected, integral):
        raise ValueError('UC03_VALUE_MISMATCH')
    return plan


def candidates(shape, limited):
    """Offer a small, diverse set of facts; every candidate goes through evaluate."""
    facts = []

    def add(kind, metric, row_key, dimension=None, base_row_key=None):
        plan = ClaimPlan(kind=kind, metric=metric, dimension=dimension, row_key=row_key, base_row_key=base_row_key)
        try:
            _, expected, _, label, base_label, direction = bind(shape, plan, limited)
        except ValueError:
            return
        data = plan.model_dump(exclude_defaults=True)
        if label is not None:
            data['label'] = label
        if base_label is not None:
            data['base_label'] = base_label
        if direction:
            data['direction'] = direction
        data['displayed'] = _value(Decimal(format(expected, '.6g')) if direction else expected)
        if data not in facts and len(facts) < 4:
            facts.append(data)

    axes = [k for k in (*shape.times, *shape.groups) if shape.unique(k)]
    axis = axes[0] if axes else None
    for metric in shape.metrics:
        # Redundant rows with the same grouping label or with other varying
        # dimensions cannot justify a grouping maximum or between-group change.
        keys = [i for i, row in enumerate(shape.rows) if number(row.get(metric)) is not None]
        if not keys:
            continue
        if axis in shape.times:
            keys.sort(key=lambda i: period(shape.rows[i][axis], axis))
        if not limited and axis and len(shape.roles) == 2 and len(keys) > 1:
            maximum = max(keys, key=lambda i: number(shape.rows[i][metric]))
            add('highest', metric, maximum, axis)
            kind = 'point_change' if percent_metric(metric) else 'percent_change'
            add(kind, metric, keys[-1], axis, keys[0])
        if not facts or len(facts) < 2 or len(shape.metrics) > 1:
            add('value', metric, keys[0], axis)
        if len(shape.metrics) == 1 and len(facts) < 2 and len(keys) > 1:
            add('value', metric, keys[-1], axis)
        if len(facts) >= 4:
            break
    return facts

