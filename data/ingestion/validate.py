from psycopg import sql

from .common import IngestionError, emit
from .schema import check_layout, table_counts


def validate_business(conn, source, expected=None):
    check_layout(conn, source.plan)
    counts = table_counts(conn, source.plan)
    if expected is None:
        expected = {name: sum(1 for _ in source.rows(name)) for name in source.plan.tables}
    if counts != expected:
        raise IngestionError('Database row counts do not match the source/committed table counts')
    checks = {}
    for name, table in source.plan.tables.items():
        for column, parent, parent_col in table.foreign_keys:
            query = sql.SQL('''SELECT count(*) FROM public.{} child LEFT JOIN public.{} parent
                ON child.{}=parent.{} WHERE child.{} IS NOT NULL AND parent.{} IS NULL''').format(
                sql.Identifier(name), sql.Identifier(parent), sql.Identifier(column),
                sql.Identifier(parent_col), sql.Identifier(column), sql.Identifier(parent_col))
            checks[f'fk:{name}.{column}'] = conn.execute(query).fetchone()[0]
    checks['order_customer_province'] = conn.execute('''SELECT count(*) FROM orders o
        JOIN customers c ON c.customer_id=o.customer_id
        WHERE o.province_id IS DISTINCT FROM c.province_id''').fetchone()[0]
    checks['order_province_region'] = conn.execute('''SELECT count(*) FROM orders o
        JOIN provinces p ON p.province_id=o.province_id
        WHERE o.region_id IS DISTINCT FROM p.region_id''').fetchone()[0]
    checks['province_region_name'] = conn.execute('''SELECT count(*) FROM provinces p
        JOIN regions r ON r.region_id=p.region_id
        WHERE p.region_name IS DISTINCT FROM r.region_name''').fetchone()[0]
    checks['product_category_label'] = conn.execute('''SELECT count(*) FROM products p
        JOIN categories c ON c.category_id=p.category_id
        WHERE p.product_category_name_vietnamese IS DISTINCT FROM c.product_category_name_vietnamese''').fetchone()[0]
    checks['refund_status'] = conn.execute("SELECT count(*) FROM orders WHERE refund_amount>0 AND order_status<>'returned'").fetchone()[0]
    checks['refund_exceeds_goods'] = conn.execute('''SELECT count(*) FROM orders o
        LEFT JOIN (SELECT order_id, sum(price) goods FROM order_items GROUP BY order_id) i USING(order_id)
        WHERE o.refund_amount>coalesce(i.goods,0)''').fetchone()[0]
    if any(checks.values()):
        raise IngestionError('Data validation failed: ' + ', '.join(k for k, v in checks.items() if v))
    constraints = conn.execute('''SELECT count(*) FROM pg_constraint c
        JOIN pg_namespace n ON n.oid=c.connamespace WHERE n.nspname='public' AND NOT c.convalidated''').fetchone()[0]
    if constraints:
        raise IngestionError('Schema contains unvalidated constraints')
    # Two independent aggregation paths catch join fan-out/refund duplication.
    gmv, net = conn.execute('''WITH i AS (SELECT order_id, sum(price) goods FROM order_items GROUP BY order_id)
        SELECT coalesce(sum(i.goods),0), coalesce(sum(i.goods-o.refund_amount),0)
        FROM orders o JOIN i USING(order_id) WHERE o.order_status IN ('delivered','returned')''').fetchone()
    item_sum = conn.execute('''SELECT coalesce(sum(i.price),0) FROM order_items i
        JOIN orders o USING(order_id) WHERE o.order_status IN ('delivered','returned')''').fetchone()[0]
    refunds = conn.execute('''SELECT coalesce(sum(o.refund_amount),0) FROM orders o
        WHERE o.order_status IN ('delivered','returned')
        AND EXISTS (SELECT 1 FROM order_items i WHERE i.order_id=o.order_id)''').fetchone()[0]
    if gmv != item_sum or net != item_sum - refunds:
        raise IngestionError('GMV/Net GMV reconciliation failed')
    emit('validation_passed', tables=len(counts), rows=sum(counts.values()),
         checks=len(checks), gmv_vnd=str(gmv), net_gmv_vnd=str(net))
    return counts
