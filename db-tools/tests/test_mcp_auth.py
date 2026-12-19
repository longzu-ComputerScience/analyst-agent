import pytest

from analytics_db_tools.contracts import PrincipalContext, ToolError
from analytics_db_tools.mcp_auth import (
    close_scopes,
    mcp_config,
    mcp_scopes_for,
    principal_from_row,
    require_scope,
    scope_for_tool,
)
from analytics_db_tools.policy import load_policy


@pytest.fixture
def policy():
    return load_policy()


def principal(role, scopes=(), region=None):
    return PrincipalContext(actor_id='test', role=role, scopes=list(scopes), assigned_region=region)


def test_mcp_clients_section_exists(policy):
    config = mcp_config(policy)
    assert set(config['tools']) == {
        'list_tables', 'describe_table', 'explain_query', 'run_query', 'sample_rows'
    }


def test_missing_section_fails_closed():
    with pytest.raises(ToolError) as exc:
        mcp_config({'version': '1.0.0'})
    assert exc.value.code == 'SCOPE_DENIED'


def test_roles_unchanged_by_mcp_section(policy):
    # The MCP section is additive; UC-01/07/08 role grants must stay as they were.
    assert set(policy['roles']) == {
        'regional_manager', 'marketing_analyst', 'hr_staff', 'data_admin'
    }
    assert policy['roles']['marketing_analyst']['grants'] == ['business:read']


@pytest.mark.parametrize('role,expected', [
    ('data_admin', {'schema:read'}),
    ('marketing_analyst', {'schema:read', 'data:read'}),
    ('regional_manager', {'schema:read', 'data:read'}),
    ('hr_staff', {'schema:read', 'data:read'}),
])
def test_derived_scopes(policy, role, expected):
    assert mcp_scopes_for(principal(role, ['data:read']), mcp_config(policy)) == expected


def test_data_read_implies_schema_read(policy):
    config = mcp_config(policy)
    assert close_scopes(config, ['data:read']) == {'data:read', 'schema:read'}


def test_sensitive_flag_only_with_original_scope(policy):
    config = mcp_config(policy)
    without = mcp_scopes_for(principal('hr_staff', ['data:read']), config)
    with_flag = mcp_scopes_for(principal('hr_staff', ['data:read', 'data:sensitive']), config)
    assert 'data:sensitive' not in without
    assert 'data:sensitive' in with_flag


def test_self_declared_scope_does_not_escalate(policy):
    # A principal claiming data:read without a mapping role gets only schema:read.
    assert 'data:read' not in mcp_scopes_for(principal('data_admin', ['data:read']), mcp_config(policy))


def test_data_admin_cannot_run_query(policy):
    require_scope(principal('data_admin', ['schema:read']), 'schema:read', policy)
    with pytest.raises(ToolError) as exc:
        require_scope(principal('data_admin', ['schema:read']), scope_for_tool('run_query', policy), policy)
    assert exc.value.code == 'SCOPE_DENIED'


def test_analyst_can_run_query(policy):
    scope = scope_for_tool('run_query', policy)
    assert scope == 'data:read'
    require_scope(principal('marketing_analyst', ['data:read']), scope, policy)


def test_unknown_tool_fails_closed(policy):
    with pytest.raises(ToolError) as exc:
        scope_for_tool('validate_sql', policy)
    assert exc.value.code == 'SCOPE_DENIED'


def test_principal_from_row_enabled(policy):
    result = principal_from_row({
        'id': '00000000-0000-0000-0000-000000000001',
        'role': 'regional_manager', 'scopes': ['data:read'],
        'region_scope': 'NAM', 'enabled': True,
    })
    assert result.role == 'regional_manager'
    assert result.assigned_region == 'NAM'
    assert 'business:read' in result.scopes


@pytest.mark.parametrize('row', [
    None,
    {},
    {'id': 'x', 'role': 'hr_staff', 'scopes': [], 'region_scope': None, 'enabled': False},
])
def test_principal_from_row_rejects_missing_or_disabled(row):
    with pytest.raises(ToolError) as exc:
        principal_from_row(row)
    assert exc.value.code == 'SCOPE_DENIED'


@pytest.mark.parametrize('region', ['north', 'south', '', 'ALL'])
def test_principal_from_row_rejects_unknown_region(region):
    with pytest.raises(ToolError) as exc:
        principal_from_row({'id': 'x', 'role': 'regional_manager', 'scopes': [], 'region_scope': region, 'enabled': True})
    assert exc.value.code == 'SCOPE_DENIED'
