"""Whitelisted analysis dimensions. Keys are the only identifiers a plan may name."""
from dataclasses import dataclass


@dataclass(frozen=True)
class Dimension:
    key: str
    label: str
    order_sql: str          # segment expression on the order-grain base
    item_sql: str           # segment expression on the item-grain base
    needs: str | None = None  # extra join required ('promo' or 'item_keys')


DIMENSIONS: dict[str, Dimension] = {
    # region_id is never wrapped: UC-08 inspects region predicates literally.
    'region': Dimension('region', 'Khu vực địa lý', 'o.region_id', 'o.region_id'),
    'channel': Dimension('channel', 'Kênh bán hàng', "COALESCE(o.channel_id, 'UNKNOWN')",
                         "COALESCE(o.channel_id, 'UNKNOWN')"),
    'promotion': Dimension('promotion', 'Chương trình khuyến mãi', "COALESCE(pr.promotion_id, 'NONE')",
                           "COALESCE(pr.promotion_id, 'NONE')", 'promo'),
    'category': Dimension('category', 'Danh mục sản phẩm', "COALESCE(oi.category, 'unknown')",
                          "COALESCE(p.product_category_name_vietnamese, 'unknown')", 'item_keys'),
    'product': Dimension('product', 'Sản phẩm', "COALESCE(oi.product_id, 'unknown')", 'i.product_id', 'item_keys'),
    'order_status': Dimension('order_status', 'Trạng thái đơn', 'o.order_status', 'o.order_status'),
}

DEFAULT_ORDER = ('region', 'channel', 'promotion', 'category', 'product', 'order_status')

REGION_LABELS = {'BAC': 'Miền Bắc', 'TRUNG': 'Miền Trung', 'NAM': 'Miền Nam'}
STATUS_LABELS = {'delivered': 'Đã giao', 'returned': 'Đã hoàn', 'canceled': 'Đã hủy', 'shipped': 'Đang giao',
                 'invoiced': 'Đã xuất hóa đơn', 'processing': 'Đang xử lý', 'created': 'Mới tạo',
                 'approved': 'Đã duyệt', 'unavailable': 'Không khả dụng'}
SPECIAL_LABELS = {'NONE': 'Không khuyến mãi', 'UNKNOWN': 'Không xác định', 'unknown': 'Không xác định',
                  '__OTHER__': 'Các nhóm khác', None: 'Không xác định'}


def segment_label(dimension: str, value, catalogs: dict) -> str:
    if value in SPECIAL_LABELS:
        return SPECIAL_LABELS[value]
    if dimension == 'region':
        return REGION_LABELS.get(value, str(value))
    if dimension == 'order_status':
        return STATUS_LABELS.get(value, str(value))
    return catalogs.get(dimension, {}).get(value, str(value))
