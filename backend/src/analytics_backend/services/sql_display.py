"""Pretty-print API SQL for reading; execution keeps the original signed query."""
import sqlglot


def format_sql(sql):
    try:
        tree = sqlglot.parse_one(sql, read='postgres')
        return tree.sql(dialect='postgres', pretty=True) if tree else sql
    except sqlglot.errors.ParseError:
        return sql
