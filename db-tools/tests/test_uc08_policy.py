"""UC-08 enforcement tests: authorization is runtime code, never prompt text."""
from copy import deepcopy

import pytest
import sqlglot
from sqlglot import exp

from analytics_db_tools.contracts import ColumnInfo, PrincipalContext, SchemaInfo, TableInfo
from analytics_db_tools.policy import load_policy, masking_expression, PolicyDenied
from analytics_db_tools.validator_tool import ValidateSQLTool


@pytest.fixture
def schema():
    columns = {
        'orders': ['order_id', 'customer_id', 'region_id', 'order_status', 'refund_amount'],
        'customers': ['customer_id', 'customer_unique_id', 'customer_phone', 'customer_email'],
        'employees': ['employee_id', 'employee_phone', 'employee_email', 'salary', 'department'],
        'order_items': ['order_id', 'price', 'product_id'],
    }
    return SchemaInfo(tables=[
        TableInfo(table_name=table, columns=[ColumnInfo(name=name, data_type='text')
                                              for name in names])
        for table, names in columns.items()
    ])


def user(role='marketing_analyst', *scopes, region=None):
    return PrincipalContext(actor_id='uc08-test', role=role,
                            scopes=list(scopes or ('business:read',)),
                            assigned_region=region)


def checked(sql, schema, principal, policy=None):
    return ValidateSQLTool(policy).run(sql, schema, principal, 'uc08-test')


@pytest.mark.parametrize('sql', [
    'SELECT customer_phone FROM customers',
    'SELECT COUNT(*) FROM customers WHERE customer_phone LIKE \'090%\'',
    'SELECT COUNT(*) FROM customers WHERE customer_email IS NOT NULL',
    'SELECT COUNT(DISTINCT customer_phone) FROM customers',
    'WITH t AS (SELECT customer_email AS e FROM customers) SELECT e FROM t',
    'SELECT COUNT(*) FROM orders WHERE EXISTS '
    '(SELECT 1 FROM customers c WHERE c.customer_phone IS NOT NULL)',
    'SELECT COUNT(*) FROM employees WHERE salary > 1000000',
    'SELECT AVG(salary) FROM employees',
])
def test_marketing_cannot_exfiltrate_pii_or_salary(sql, schema):
    result = checked(sql, schema, user(), None)
    assert not result.is_valid
    assert result.validated_query is None
    assert result.errors[0].code == 'SENSITIVE_COLUMN_BLOCKED'


@pytest.mark.parametrize('sql', [
    'SELECT employee_phone FROM employees',
    'SELECT employee_email FROM employees',
    'SELECT salary FROM employees',
    'SELECT AVG(salary) FROM employees',
    "SELECT COUNT(*) FROM employees WHERE employee_email LIKE 'a%'",
    'SELECT employee_phone AS contact FROM employees ORDER BY employee_phone',
])
def test_hr_without_contact_or_salary_scope_denied(sql, schema):
    principal = user('hr_staff', 'hr:read')
    result = checked(sql, schema, principal)
    assert not result.is_valid
    assert result.validated_query is None


@pytest.mark.parametrize('column,strategy', [
    ('employee_phone', 'phone'), ('employee_email', 'email'),
])
def test_hr_masked_contact_requires_explicit_scope(schema, column, strategy):
    principal = user('hr_staff', 'hr:read', 'hr:contact:read')
    result = checked(f'SELECT {column} FROM employees', schema, principal)
    assert result.is_valid, result.errors
    assert result.policy_decision == 'allow_masked'
    assert result.masked_columns == [f'employees.{column}']
    assert result.validated_query.verify('uc08-test')
    normalized = result.normalized_sql.upper()
    assert 'CASE' in normalized and '***' in normalized
    assert ('LEFT' in normalized and 'RIGHT' in normalized) if strategy == 'phone' else 'SPLIT_PART' in normalized
    assert f'"{column.upper()}"' in normalized
    # All rewrite expressions must remain valid SQL AST.
    sqlglot.parse_one(result.normalized_sql, read='postgres')


def test_masked_projection_with_alias(schema):
    principal = user('hr_staff', 'hr:read', 'hr:contact:read')
    result = checked('SELECT employee_email AS masked_contact FROM employees',
                     schema, principal)
    assert result.is_valid, result.errors
    assert 'masked_contact' in result.normalized_sql


@pytest.mark.parametrize('sql', [
    "SELECT employee_email FROM employees WHERE employee_email LIKE 'a%'",
    'SELECT COUNT(employee_email) FROM employees',
    'SELECT employee_email FROM employees GROUP BY employee_email',
    'SELECT DISTINCT employee_email FROM employees',
    'SELECT employee_email FROM employees ORDER BY 1',
    'SELECT CONCAT(employee_email, employee_email) AS e FROM employees',
])
def test_masked_contact_cannot_be_used_as_an_inference_oracle(schema, sql):
    principal = user('hr_staff', 'hr:read', 'hr:contact:read')
    result = checked(sql, schema, principal)
    assert not result.is_valid
    assert result.validated_query is None


def test_hr_compensation_is_allowed_with_separate_grant(schema):
    principal = user('hr_staff', 'hr:read', 'hr:compensation:read')
    result = checked('SELECT department, AVG(salary) FROM employees GROUP BY department',
                     schema, principal)
    assert result.is_valid
    assert result.masked_columns == []


def test_marketing_cannot_gain_customer_pii_from_masking_configuration(schema):
    principal = user('marketing_analyst', 'business:read', 'hr:contact:read', 'data:sensitive')
    result = checked('SELECT customer_email FROM customers', schema, principal)
    assert not result.is_valid


def test_regional_scope_rewrites_sources_in_cte_and_union(schema):
    principal = user('regional_manager', 'business:read', region='NAM')
    statements = [
        'SELECT COUNT(*) FROM orders',
        'WITH x AS (SELECT order_id FROM orders) SELECT COUNT(*) FROM x',
        'SELECT COUNT(*) FROM orders UNION ALL SELECT COUNT(*) FROM orders',
        'SELECT COUNT(*) FROM order_items',
    ]
    for query in statements:
        result = checked(query, schema, principal)
        assert result.is_valid, result.errors
        assert result.row_scope_enforced
        assert "'NAM'" in result.normalized_sql
        assert result.normalized_sql.upper().count('REGION_ID') >= 1


def test_regional_manager_cannot_explicitly_request_other_region(schema):
    p = user('regional_manager', 'business:read', region='NAM')
    result = checked("SELECT COUNT(*) FROM orders WHERE region_id='BAC'", schema, p)
    assert not result.is_valid
    assert result.policy_decision == 'deny_row_scope'


def test_unknown_or_disabled_masking_fails_closed(schema):
    p = user('hr_staff', 'hr:read', 'hr:contact:read')
    for kind in ('bogus', None):
        policy = deepcopy(load_policy())
        policy['masking']['configured_fields']['employees.employee_email'] = kind
        result = checked('SELECT employee_email FROM employees', schema, p, policy)
        assert not result.is_valid
        assert result.validated_query is None


def test_policy_rejects_non_readonly_before_execution(schema):
    result = checked('DELETE FROM orders', schema, user())
    assert not result.is_valid
    assert result.errors[0].code == 'NON_READ_ONLY'
