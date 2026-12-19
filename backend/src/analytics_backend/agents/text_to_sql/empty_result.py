from sqlglot import exp, parse_one
from sqlglot.errors import SqlglotError


def correct_empty_order_status(sql: str) -> str | None:
    """Apply the approved order-status alias to a simple orders listing."""
    try:
        tree = parse_one(sql, read='postgres')
    except SqlglotError:
        return None
    if not isinstance(tree, exp.Select) or any(tree.args.get(key) for key in (
        'with_', 'joins', 'group', 'having', 'qualify', 'offset',
    )):
        return None
    if any(node is not tree for node in tree.find_all(exp.Query, exp.AggFunc)):
        return None
    limit = tree.args.get('limit')
    if limit and limit.expression.name == '0':
        return None
    source, where = tree.args.get('from_'), tree.args.get('where')
    table = source.this if source else None
    if (not isinstance(table, exp.Table) or table.name != 'orders'
            or table.db not in ('', 'public') or table.catalog or where is None):
        return None
    alias = table.args.get('alias')
    if alias and alias.columns:
        return None
    status_columns = [column for column in where.find_all(exp.Column)
                      if column.name == 'order_status' and column.table in ('', table.alias_or_name)]
    if len(status_columns) != 1:
        return None
    column = status_columns[0]
    predicate = where.this.unnest()
    terms = predicate.flatten() if isinstance(predicate, exp.And) else (predicate,)
    for term in terms:
        # The approved mapping is limited to equality against the literal label.
        if isinstance(term, exp.EQ) and term.this is column and term.expression.is_string:
            if term.expression.this == 'đã giao':
                term.expression.replace(exp.Literal.string('delivered'))
                return tree.sql(dialect='postgres')
    return None
