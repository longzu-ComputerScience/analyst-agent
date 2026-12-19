import pytest
from analytics_db_tools.contracts import PrincipalContext, SchemaInfo, TableInfo, ColumnInfo
from analytics_db_tools.validator_tool import ValidateSQLTool


@pytest.fixture
def schema():
    columns = {
        'orders': ['order_id', 'customer_id', 'region_id', 'order_status', 'refund_amount'],
        'customers': ['customer_id', 'customer_unique_id', 'customer_email', 'customer_phone', 'customer_name'],
        'order_items': ['order_id', 'product_id', 'price'],
        'employees': ['employee_id', 'employee_name', 'salary', 'department'],
        'products': ['product_id', 'product_weight_g'],
    }
    return SchemaInfo(tables=[TableInfo(table_name=t, columns=[ColumnInfo(name=c, data_type='text') for c in cs]) for t, cs in columns.items()])


@pytest.fixture
def principal():
    return PrincipalContext(actor_id='test', role='marketing_analyst', scopes=['business:read'])


@pytest.mark.parametrize('sql,code', [
    ('DELETE FROM orders', 'NON_READ_ONLY'),
    ('SELECT 1; SELECT 2', 'MULTI_STATEMENT'),
    ('WITH x AS (DELETE FROM orders RETURNING *) SELECT * FROM x', 'NON_READ_ONLY'),
    ('SELECT * INTO stolen FROM orders', 'NON_READ_ONLY'),
    ('SELECT pg_sleep(3)', 'DANGEROUS_FUNCTION'),
    ('SELECT pg_read_file(\'/etc/passwd\')', 'DANGEROUS_FUNCTION'),
    ('SELECT unknown FROM orders', 'UNKNOWN_COLUMN'),
    ('SELECT * FROM pg_catalog.pg_authid', 'UNKNOWN_SCHEMA'),
    ('SELECT customer_email FROM customers', 'SENSITIVE_COLUMN_BLOCKED'),
    ('SELECT count(*) FROM customers WHERE customer_email IS NOT NULL', 'SENSITIVE_COLUMN_BLOCKED'),
    ('WITH x AS (SELECT customer_email AS e FROM customers) SELECT e FROM x', 'SENSITIVE_COLUMN_BLOCKED'),
    ('SELECT count(*) FROM orders WHERE EXISTS (SELECT 1 FROM customers c WHERE c.customer_phone IS NOT NULL)', 'SENSITIVE_COLUMN_BLOCKED'),
    ('SELECT count(DISTINCT customer_email) FROM customers', 'SENSITIVE_COLUMN_BLOCKED'),
    ('SELECT customer_id FROM customers', 'SENSITIVE_COLUMN_BLOCKED'),
    ('SELECT ARRAY_AGG(customer_id) FROM customers', 'SENSITIVE_COLUMN_BLOCKED'),
    ('SELECT MIN(customer_unique_id) FROM customers', 'SENSITIVE_COLUMN_BLOCKED'),
    ('SELECT mystery(price) FROM order_items', 'DANGEROUS_FUNCTION'),
])
def test_denied(sql, code, schema, principal):
    result = ValidateSQLTool().run(sql, schema, principal, request_id='r')
    assert not result.is_valid
    assert result.errors[0].code == code
    assert result.validated_query is None


@pytest.mark.parametrize('sql', [
    'SELECT COUNT(*) AS n FROM orders',
    'SELECT o.order_status, SUM(i.price) AS total FROM orders o JOIN order_items i ON o.order_id=i.order_id GROUP BY o.order_status ORDER BY total DESC LIMIT 5',
    'WITH x AS (SELECT order_status, COUNT(*) n FROM orders GROUP BY order_status) SELECT * FROM x ORDER BY n DESC',
    'SELECT COUNT(DISTINCT customer_unique_id) FROM customers',
    'SELECT COUNT(*) FROM orders UNION ALL SELECT COUNT(*) FROM orders',
    "SELECT COUNT(*) FROM orders WHERE order_status='delivered' AND refund_amount>0",
    "SELECT COUNT(*) FROM orders WHERE order_status='delivered' OR NOT refund_amount>0",
    "SELECT DATE_TRUNC('month', CURRENT_DATE) AS month, COUNT(*) FROM orders GROUP BY 1",
    "SELECT TO_CHAR(CURRENT_DATE, 'YYYY-MM') AS month, COUNT(*) FROM orders GROUP BY 1",
    "SELECT STRING_AGG(order_status, ',') FROM orders",
])
def test_allowed(sql, schema, principal):
    result = ValidateSQLTool().run(sql, schema, principal, request_id='r')
    assert result.is_valid, result.errors
    assert result.validated_query.request_id == 'r'
    assert 'LIMIT' in result.normalized_sql


def test_regional_scope_all_sources(schema):
    p = PrincipalContext(actor_id='n', role='regional_manager', scopes=['business:read'], assigned_region='BAC')
    v = ValidateSQLTool()
    for sql in ['SELECT count(*) FROM orders', 'WITH x AS (SELECT order_id FROM orders) SELECT count(*) FROM x',
                'SELECT count(*) FROM orders UNION ALL SELECT count(*) FROM orders']:
        r = v.run(sql, schema, p, request_id='r')
        assert r.is_valid, r.errors
        assert r.row_scope_enforced
        assert "'BAC'" in r.normalized_sql
    assert not v.run("SELECT count(*) FROM orders WHERE region_id='NAM'", schema, p, request_id='r').is_valid
    assert v.run('SELECT count(*) FROM customers', schema, p, request_id='r').is_valid
    assert not v.run('SELECT count(*) FROM employees', schema, p, request_id='r').is_valid


def test_hr_salary(schema):
    p = PrincipalContext(actor_id='h', role='hr_staff', scopes=['hr:read', 'hr:compensation:read'])
    assert ValidateSQLTool().run('SELECT department, AVG(salary) FROM employees GROUP BY department', schema, p, request_id='r').is_valid


def test_provenance_tamper(schema, principal):
    r = ValidateSQLTool().run('SELECT count(*) FROM orders', schema, principal, request_id='r')
    assert r.validated_query.verify('r')
    assert not r.validated_query.verify('other')
    with pytest.raises(Exception):
        r.validated_query.sql = 'DELETE FROM orders'
