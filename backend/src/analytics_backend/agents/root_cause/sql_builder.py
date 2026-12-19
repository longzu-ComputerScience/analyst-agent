"""Deterministic SQL for UC-05.

Every query is assembled from registry fragments plus escaped literals, so the
same (metric, dimension, focus, periods) always yields the same text and the
same fingerprint. The result still goes through ValidateSQLTool, which applies
UC-08 policy and row scope; this module never decides access.
"""
from dataclasses import dataclass
from datetime import date
from sqlglot import exp
from .dimensions import DIMENSIONS
from .metrics import ELIGIBLE, METRICS

TS = 'o.order_purchase_timestamp'
SEGMENT_CAP = 30
OTHER = '__OTHER__'


@dataclass(frozen=True)
class Period:
    start: date
    end: date      # exclusive

    def as_list(self):
        return [self.start.isoformat(), self.end.isoformat()]

    @classmethod
    def of(cls, value):
        return cls(date.fromisoformat(value[0]), date.fromisoformat(value[1]))


def lit(value) -> str:
    return exp.Literal.string(str(value)).sql(dialect='postgres')


def _range(alias, period):
    column = f'{alias}.order_purchase_timestamp'
    return f'({column} >= {lit(period.start)} AND {column} < {lit(period.end)})'


def _both(alias, baseline, current):
    return f'({_range(alias, baseline)} OR {_range(alias, current)})'


def _key(dimension, grain):
    spec = DIMENSIONS[dimension]
    return spec.item_sql if grain == 'item' else spec.order_sql


def _focus_sql(focus, grain):
    parts = [f'{_key(f["dimension"], grain)} = {lit(f["value"])}' for f in focus if f.get('dimension') in DIMENSIONS]
    return ' AND '.join(parts)


def _joins(metric, dimensions, baseline, current):
    grain = metric.grain
    needs = {DIMENSIONS[d].needs for d in dimensions if DIMENSIONS[d].needs}
    joins = []
    if grain == 'item':
        joins.append('JOIN order_items i ON i.order_id = o.order_id')
        if 'category' in dimensions:
            joins.append('LEFT JOIN products p ON p.product_id = i.product_id')
    elif 'item_keys' in needs:
        # One representative category/product per order keeps order counts additive.
        joins.append(
            'LEFT JOIN (SELECT i.order_id AS order_id, MIN(p.product_category_name_vietnamese) AS category, '
            'MIN(i.product_id) AS product_id FROM order_items i JOIN products p ON p.product_id = i.product_id '
            f'WHERE i.order_id IN (SELECT o2.order_id FROM orders o2 WHERE {_both("o2", baseline, current)}) '
            'GROUP BY i.order_id) oi ON oi.order_id = o.order_id')
    if 'promo' in needs:
        joins.append('LEFT JOIN (SELECT op.order_id AS order_id, MIN(op.promotion_id) AS promotion_id '
                     'FROM order_promotions op GROUP BY op.order_id) pr ON pr.order_id = o.order_id')
    if metric.key == 'net_gmv':
        joins.append(
            'LEFT JOIN (SELECT i.order_id AS order_id, SUM(i.price) AS gmv FROM order_items i '
            f'WHERE i.order_id IN (SELECT o3.order_id FROM orders o3 WHERE {_both("o3", baseline, current)}) '
            'GROUP BY i.order_id) g ON g.order_id = o.order_id')
    return joins


def _base(metric_key, segment_dim, focus, baseline, current):
    metric = METRICS[metric_key]
    dims = [f['dimension'] for f in focus if f.get('dimension') in DIMENSIONS]
    if segment_dim:
        dims.append(segment_dim)
    focus_sql = _focus_sql(focus, metric.grain)
    in_focus = f'CASE WHEN {focus_sql} THEN 1 ELSE 0 END' if focus_sql else '1'
    segment = _key(segment_dim, metric.grain) if segment_dim else lit('ALL')
    extra = ''.join(f', {sql} AS {name}' for name, sql in metric.extra_columns.items())
    where = _both('o', baseline, current) + (f' AND {ELIGIBLE}' if metric.eligible_only else '')
    return (f'SELECT o.order_id AS order_id, CASE WHEN {_range("o", current)} THEN 1 ELSE 0 END AS is_current, '
            f'{in_focus} AS in_focus, {segment} AS segment, {metric.value_sql} AS value{extra} '
            f'FROM orders o {" ".join(_joins(metric, dims, baseline, current))} WHERE {where}')


def totals_sql(metric_key, focus, baseline: Period, current: Period) -> str:
    """Per-period metric value plus order count (coverage) and components."""
    metric = METRICS[metric_key]
    extra = ''.join(f', SUM(b.{name}) AS {name}' for name in metric.extra_columns)
    return (f'WITH base AS ({_base(metric_key, None, focus, baseline, current)}) '
            f'SELECT b.is_current AS is_current, COUNT(DISTINCT b.order_id) AS orders, SUM(b.value) AS value{extra} '
            'FROM base b WHERE b.in_focus = 1 GROUP BY b.is_current ORDER BY b.is_current')


def breakdown_sql(metric_key, dimension, focus, baseline: Period, current: Period, cap=SEGMENT_CAP) -> str:
    """One row per segment: focus values (v0, v1) and the peer values outside the focus (p0, p1)."""
    if dimension not in DIMENSIONS:
        raise ValueError('UNKNOWN_DIMENSION')
    def total(flag, period):
        return f'SUM(CASE WHEN b.in_focus = {flag} AND b.is_current = {period} THEN b.value ELSE 0 END)'
    def orders(period):
        # Order volume per segment tells a discriminating split from one that holds everything.
        return f'COUNT(DISTINCT CASE WHEN b.in_focus = 1 AND b.is_current = {period} THEN b.order_id END)'
    bucket = f"CASE WHEN r.rn <= {int(cap)} THEN r.segment ELSE {lit(OTHER)} END"
    return (f'WITH base AS ({_base(metric_key, dimension, focus, baseline, current)}), '
            f'agg AS (SELECT b.segment AS segment, {total(1, 0)} AS v0, {total(1, 1)} AS v1, '
            f'{total(0, 0)} AS p0, {total(0, 1)} AS p1, {orders(0)} AS n0, {orders(1)} AS n1 '
            'FROM base b GROUP BY b.segment), '
            'ranked AS (SELECT a.segment AS segment, a.v0 AS v0, a.v1 AS v1, a.p0 AS p0, a.p1 AS p1, '
            'a.n0 AS n0, a.n1 AS n1, ROW_NUMBER() OVER (ORDER BY ABS(a.v1 - a.v0) DESC, a.segment) AS rn FROM agg a) '
            f'SELECT {bucket} AS segment, SUM(r.v0) AS v0, SUM(r.v1) AS v1, SUM(r.p0) AS p0, SUM(r.p1) AS p1, '
            f'SUM(r.n0) AS n0, SUM(r.n1) AS n1 FROM ranked r GROUP BY {bucket} ORDER BY ABS(SUM(r.v1) - SUM(r.v0)) DESC')


def promotions_sql() -> str:
    return 'SELECT pm.promotion_id AS promotion_id, pm.promotion_name AS promotion_name FROM promotions pm ORDER BY pm.promotion_id'


def events_sql(current: Period) -> str:
    return ('SELECT e.event_date AS event_date, e.event_name AS event_name, e.event_type AS event_type, '
            'e.region_id AS region_id, e.channel_id AS channel_id, e.promotion_id AS promotion_id '
            f'FROM business_events e WHERE e.event_date >= {lit(current.start)} AND e.event_date < {lit(current.end)} '
            'ORDER BY e.event_date')
