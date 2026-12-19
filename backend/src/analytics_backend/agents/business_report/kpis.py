from decimal import Decimal, ROUND_HALF_UP

from analytics_backend.agents.root_cause.metrics import ELIGIBLE
from analytics_backend.agents.root_cause.sql_builder import lit
from analytics_backend.schemas.uc11 import KPI, sql_reference

from .policy import REGIONS

METRICS = {
    'gmv': ('GMV', 'VND'),
    'net_gmv': ('Giá trị giao dịch thuần', 'VND'),
    'cancel_rate': ('Tỷ lệ hủy', '%'),
}


def scope_sql(scope, alias):
    return f' AND {alias}.region_id = {lit(REGIONS[scope])}' if scope != 'all' else ''


def coverage_sql(scope):
    return ('SELECT CAST(MIN(o.order_purchase_timestamp) AS DATE) AS first_date, '
            'CAST(MAX(o.order_purchase_timestamp) AS DATE) AS last_date FROM orders o '
            'WHERE o.order_purchase_timestamp IS NOT NULL' + scope_sql(scope, 'o'))


def kpi_sql(window, scope, kind):
    granularity = 'month' if kind in ('quarter', 'year') else 'day'
    bucket = f"CAST(DATE_TRUNC('{granularity}', o.order_purchase_timestamp) AS DATE)"
    dates = (f'o.order_purchase_timestamp >= {lit(window.start_date)} '
             f'AND o.order_purchase_timestamp < {lit(window.query_end_date)}')
    # Aggregate item values before joining, so refunds and cancellations are counted once per order.
    return f"""WITH scoped AS (
        SELECT o.order_id, o.order_status, o.refund_amount, {bucket} AS bucket
        FROM orders o WHERE {dates}{scope_sql(scope, 'o')}
    ), prices AS (
        SELECT i.order_id, SUM(i.price) AS price FROM order_items i
        JOIN scoped s ON s.order_id = i.order_id GROUP BY i.order_id
    )
    SELECT o.bucket,
        SUM(CASE WHEN {ELIGIBLE} THEN COALESCE(p.price, 0) ELSE 0 END) AS gmv,
        SUM(CASE WHEN {ELIGIBLE} THEN COALESCE(p.price, 0) - o.refund_amount ELSE 0 END) AS net_gmv,
        COUNT(*) AS orders,
        SUM(CASE WHEN o.order_status IN ('canceled','cancelled') THEN 1 ELSE 0 END) AS cancelled
    FROM scoped o LEFT JOIN prices p ON p.order_id = o.order_id
    GROUP BY o.bucket ORDER BY o.bucket"""


def decimal(value):
    return Decimal(str(value))


def rounded(value):
    return float(value.quantize(Decimal('0.01'), rounding=ROUND_HALF_UP))


def values(rows):
    order_count = sum(row['orders'] for row in rows)
    if not order_count:
        return dict.fromkeys(METRICS)
    return {
        'gmv': sum(decimal(row['gmv']) for row in rows),
        'net_gmv': sum(decimal(row['net_gmv']) for row in rows),
        'cancel_rate': decimal(sum(row['cancelled'] for row in rows)) / order_count * 100,
    }


def summarize(run_id, datasets):
    totals = {key: values(datasets.get(key, ())) for key in ('current', 'prev', 'yoy')}
    for name, (label, unit) in METRICS.items():
        value, prev, yoy = (totals[key][name] for key in ('current', 'prev', 'yoy'))
        delta = (value - prev) / prev * 100 if value is not None and prev else None
        yield KPI(name=name, label=label, unit=unit, value=rounded(value) if value is not None else None,
                  prev=rounded(prev) if prev is not None else None, yoy=rounded(yoy) if yoy is not None else None,
                  delta_pct=rounded(delta) if delta is not None else None, sql_ref=sql_reference(run_id, name))

