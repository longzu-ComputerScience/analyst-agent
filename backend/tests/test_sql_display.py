import sqlglot
from analytics_backend.services.sql_display import format_sql


def test_display_sql_is_multiline_but_keeps_query_semantics_and_literals():
    sql = "WITH x AS (SELECT order_status, COUNT(*) AS n FROM orders WHERE order_status = 'SELECT FROM WHERE' GROUP BY order_status) SELECT * FROM x ORDER BY n DESC LIMIT 5"
    displayed = format_sql(sql)
    assert '\n' in displayed and '\n  SELECT' in displayed
    assert "'SELECT FROM WHERE'" in displayed
    assert sqlglot.parse_one(displayed, read='postgres') == sqlglot.parse_one(sql, read='postgres')


def test_unparseable_legacy_sql_is_preserved():
    assert format_sql('SELECT (') == 'SELECT ('
