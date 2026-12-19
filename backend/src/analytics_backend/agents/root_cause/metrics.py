"""Metric registry for UC-05.

Definitions follow the semantic layer (METRIC_GMV, METRIC_NET_TRANSACTION_VALUE)
and the canonical business rules of skills/text-to-sql. Nothing here is built
from user or model text: SQL fragments are fixed, reviewed strings.
"""
from dataclasses import dataclass, field

ELIGIBLE = "o.order_status IN ('delivered', 'returned')"


@dataclass(frozen=True)
class Metric:
    key: str
    label: str
    unit: str
    grain: str                      # 'order' or 'item': the row grain of the base CTE
    value_sql: str
    eligible_only: bool
    aliases: tuple[str, ...]
    citation: str | None = None
    # Dimensions whose allocation is undefined for this metric (business rule 9).
    blocked_dimensions: frozenset = frozenset()
    # Additive components: (metric key, sign). net_gmv = gmv - refund.
    components: tuple[tuple[str, int], ...] = ()
    extra_columns: dict = field(default_factory=dict)


METRICS: dict[str, Metric] = {
    'net_gmv': Metric(
        'net_gmv', 'Giá trị giao dịch thuần', 'VND', 'order',
        'COALESCE(g.gmv, 0) - o.refund_amount', True,
        ('giá trị giao dịch thuần', 'giá trị giao dịch ròng', 'giá trị thuần', 'net gmv', 'doanh thu thuần'),
        'METRIC_NET_TRANSACTION_VALUE', frozenset({'category', 'product'}),
        (('gmv', 1), ('refund', -1)),
        {'gmv_part': 'COALESCE(g.gmv, 0)', 'refund_part': 'o.refund_amount'}),
    'gmv': Metric(
        'gmv', 'GMV', 'VND', 'item', 'i.price', True,
        ('tổng giá trị hàng hóa', 'giá trị giao dịch', 'gmv', 'doanh thu', 'doanh số'),
        'METRIC_GMV'),
    'refund': Metric(
        'refund', 'Tiền hoàn hàng', 'VND', 'order', 'o.refund_amount', True,
        ('tiền hoàn hàng', 'giá trị hoàn', 'tiền hoàn', 'hoàn tiền', 'refund'),
        None, frozenset({'category', 'product'})),
    'order_count': Metric(
        'order_count', 'Số đơn', 'đơn', 'order', '1', False,
        ('số lượng đơn', 'lượng đơn', 'số đơn', 'đơn hàng')),
}

COMPONENT_LABELS = {'gmv': 'Thành phần GMV', 'refund': 'Thành phần hoàn hàng'}


def find_metric(text: str) -> str | None:
    """Longest alias wins, so 'giá trị giao dịch thuần' beats 'giá trị giao dịch'."""
    hits = [(len(alias), key) for key, metric in METRICS.items() for alias in metric.aliases if alias in text]
    return max(hits)[1] if hits else None
