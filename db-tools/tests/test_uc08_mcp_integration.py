"""UC-08 policy applies to UC-09 MCP calls, not only in direct validators."""
import pytest

from analytics_db_tools.contracts import (
    ColumnInfo, ExecutionResult, PrincipalContext, SchemaInfo, TableInfo, ToolError,
)
from analytics_db_tools.mcp_tools import QueryTools
from analytics_db_tools.policy import load_policy
from analytics_db_tools.validator_tool import ValidateSQLTool


class Schema:
    def run(self, table_names=None, schema_name='public'):
        columns = {
            'orders': ['order_id', 'region_id', 'order_status'],
            'customers': ['customer_id', 'customer_phone', 'customer_email'],
            'employees': ['employee_id', 'employee_phone', 'employee_email', 'salary'],
        }
        return SchemaInfo(tables=[
            TableInfo(table_name=table, columns=[
                ColumnInfo(name=name, data_type='text') for name in fields])
            for table, fields in columns.items()
        ])


class Executor:
    def __init__(self):
        self.calls = []

    def run(self, validated_query, request_id, masked_columns=None, authorization=None):
        assert validated_query.verify(request_id)
        self.calls.append((validated_query.sql, list(masked_columns or [])))
        return ExecutionResult(success=True, data=[{'n': 1}],
                               columns=[{'name': 'n', 'type': '23'}], row_count=1,
                               masked_columns=list(masked_columns or []))


def tools():
    service = QueryTools.__new__(QueryTools)
    service.database = object()
    service.policy = load_policy()
    service.schema_tool = Schema()
    service.validator = ValidateSQLTool(service.policy)
    service.executor = Executor()
    service._request_id = lambda: 'uc08-mcp-test'
    return service


def principal(role, scopes, region=None):
    return PrincipalContext(actor_id='uc08-mcp', role=role, scopes=scopes,
                            assigned_region=region)


def test_mcp_denies_contact_predicate_without_running_sql():
    service = tools()
    user = principal('marketing_analyst', ['data:read', 'business:read'])
    with pytest.raises(ToolError) as error:
        service.run_query(user, "SELECT COUNT(*) FROM customers WHERE customer_phone LIKE '090%'")
    assert error.value.code == 'SENSITIVE_COLUMN_BLOCKED'
    assert service.executor.calls == []


def test_mcp_region_is_rewritten_before_execution():
    service = tools()
    user = principal('regional_manager', ['data:read', 'business:read'], 'NAM')
    result = service.run_query(user, 'SELECT COUNT(*) FROM orders')
    assert result['success']
    assert len(service.executor.calls) == 1
    assert "'NAM'" in service.executor.calls[0][0]


def test_mcp_hr_contact_requires_explicit_scope_and_is_masked():
    service = tools()
    denied = principal('hr_staff', ['data:read', 'hr:read'])
    with pytest.raises(ToolError):
        service.run_query(denied, 'SELECT employee_email FROM employees')
    assert not service.executor.calls
    permitted = principal('hr_staff', ['data:read', 'hr:read', 'hr:contact:read'])
    result = service.run_query(permitted, 'SELECT employee_email FROM employees')
    assert result['success']
    sql, masked = service.executor.calls[0]
    assert 'SPLIT_PART' in sql.upper()
    assert masked == ['employees.employee_email']


def test_schema_only_mcp_scope_does_not_allow_query():
    service = tools()
    admin = principal('data_admin', ['schema:read'])
    with pytest.raises(ToolError) as error:
        service.run_query(admin, 'SELECT COUNT(*) FROM orders')
    assert error.value.code == 'SCOPE_DENIED'
    assert not service.executor.calls
