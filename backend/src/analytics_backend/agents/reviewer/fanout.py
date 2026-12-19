from dataclasses import dataclass

from sqlglot import exp, parse_one
from sqlglot.errors import SqlglotError

from .schemas import ReviewFinding


@dataclass(frozen=True)
class FanoutCounts:
    joined_rows: int
    distinct_orders: int


def order_payments_probe(sql: str) -> str | None:
    """Count the input grain of a scalar SUM of order refunds joined to payments."""
    try:
        tree = parse_one(sql, read='postgres')
    except SqlglotError:
        return None
    if not isinstance(tree, exp.Select) or any(value for key, value in tree.args.items()
            if key not in {'expressions', 'from_', 'joins', 'where', 'limit'}):
        return None
    if len(tree.expressions) != 1 or len(tree.args.get('joins') or []) != 1:
        return None
    if any(query is not tree for query in tree.find_all(exp.Query)):
        return None
    source = tree.args.get('from_')
    orders = source.this if source else None
    join = tree.args['joins'][0]
    payments = join.this
    if not _plain_table(orders, 'orders') or not _plain_table(payments, 'payments'):
        return None
    if join.kind not in ('', 'INNER') or any(value for key, value in join.args.items()
            if key not in {'this', 'on', 'kind'}):
        return None
    on = join.args.get('on')
    on = on.unnest() if on is not None else None
    if not isinstance(on, exp.EQ) or not all(isinstance(col, exp.Column) for col in (on.this, on.expression)):
        return None
    if {(col.table, col.name) for col in (on.this, on.expression)} != {
        (orders.alias_or_name, 'order_id'), (payments.alias_or_name, 'order_id'),
    }:
        return None
    measure = tree.expressions[0].unalias()
    if (not isinstance(measure, exp.Sum) or not isinstance(measure.this, exp.Column)
            or measure.this.name != 'refund_amount' or measure.this.table not in ('', orders.alias_or_name)):
        return None
    alias = orders.args.get('alias')
    order_key = exp.Column(this=exp.to_identifier('order_id'), table=(alias or orders).this.copy())
    tree.set('expressions', [
        exp.alias_(exp.Count(this=exp.Star()), 'joined_rows'),
        exp.alias_(exp.Count(this=exp.Distinct(expressions=[order_key])), 'distinct_orders'),
    ])
    # The scalar projection has one row. Its input FROM, JOIN, and WHERE stay intact.
    tree.set('limit', None)
    return tree.sql(dialect='postgres')


def _plain_table(table, name):
    if not isinstance(table, exp.Table) or table.name != name or table.db not in ('', 'public'):
        return False
    alias = table.args.get('alias')
    return not (alias and alias.columns) and not any(
        value for key, value in table.args.items() if key not in {'this', 'db', 'alias'})


def read_fanout_counts(result) -> FanoutCounts | None:
    if not result.success or result.truncated or len(result.data) != 1:
        return None
    row = result.data[0]
    joined, distinct = row.get('joined_rows'), row.get('distinct_orders')
    if type(joined) is int and type(distinct) is int and 0 <= distinct <= joined and bool(distinct) == bool(joined):
        return FanoutCounts(joined, distinct)
    return None


def order_payments_finding(counts: FanoutCounts | None) -> ReviewFinding | None:
    if counts is not None and counts.joined_rows == counts.distinct_orders:
        return None
    return ReviewFinding(
        category='join_fanout',
        severity='warning' if counts is None else 'error',
        evidence=(
            'SUM of order refunds follows a direct orders-to-payments JOIN. Multiple payments per order can repeat the refund amount.'
            if counts is None else
            f'The filtered payments JOIN produced {counts.joined_rows:,} rows. '
            f'The distinct order count was {counts.distinct_orders:,}. '
            'SUM of order refunds can count the same refund more than once.'
        ),
        suggestion='Use EXISTS or reduce payments to one row per order after applying payment filters before summing order refunds.',
    )
