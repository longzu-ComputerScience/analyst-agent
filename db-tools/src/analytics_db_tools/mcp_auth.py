"""Principal resolution for the MCP server (UC-09).

The MCP scope is a gate for calling a tool. It is derived from a principal the
server already authenticated against analytics_app.demo_users; it is never read
from tool arguments and it never grants column or row access. policies/rbac.yaml
roles remain authoritative for field and row policy.

A resolver is a callable taking no arguments and returning a PrincipalContext.
Passing one explicitly keeps the server testable without a database or a real
mcp_app_access role.
"""
from collections.abc import Callable

import psycopg

from .contracts import PrincipalContext, ToolError
from .policy import load_policy, principal_from_user

Resolver = Callable[[], PrincipalContext]

# Scopes the server itself understands. Anything else in the principal is an
# internal policy scope (business:read, hr:read, ...) and is left untouched.
MCP_SCOPE_NAMES = ('schema:read', 'data:read', 'data:sensitive')

# Derived scope wins over a self-declared one: a principal cannot escalate by
# carrying data:read without a policy role that maps to it.
ROLE_DERIVED = 'derived_from_role'


def mcp_config(policy):
    """Return the mcp_clients section, failing closed when it is absent."""
    section = policy.get('mcp_clients')
    if not isinstance(section, dict):
        raise ToolError('SCOPE_DENIED')
    return section


def close_scopes(config, scopes):
    """Expand a scope set through the declared include graph until stable."""
    includes = config.get('scopes') or {}
    seen, pending = set(), list(scopes)
    while pending:
        scope = pending.pop()
        if scope in seen:
            continue
        seen.add(scope)
        pending.extend(includes.get(scope) or [])
    return seen


def mcp_scopes_for(principal, config):
    """Scopes derived from the authenticated role plus any declared sensitive flag."""
    derived = close_scopes(config, (config.get(ROLE_DERIVED) or {}).get(principal.role) or [])
    flag = config.get('sensitive_flag_scope')
    if flag and flag in (principal.scopes or []):
        derived.add(flag)
    return derived


def require_scope(principal, scope, policy=None):
    """Raise ToolError('SCOPE_DENIED') unless the principal may use this tool."""
    config = mcp_config(policy if policy is not None else load_policy())
    if scope not in mcp_scopes_for(principal, config):
        raise ToolError('SCOPE_DENIED')
    return principal


def scope_for_tool(tool_name, policy=None):
    """Declared scope for a published tool; unknown tools fail closed."""
    config = mcp_config(policy if policy is not None else load_policy())
    scope = (config.get('tools') or {}).get(tool_name)
    if not scope:
        raise ToolError('SCOPE_DENIED')
    return scope


def principal_from_row(row):
    """Map a demo_users row (id, role, scopes, region_scope) to a principal.

    Raises ToolError('SCOPE_DENIED') for missing or disabled users so callers
    cannot distinguish "not found" from "no permission".
    """
    if not row or not row.get('enabled', True):
        raise ToolError('SCOPE_DENIED')
    region = row.get('region_scope')
    policy = load_policy()
    if region is not None and region not in (mcp_config(policy).get('regions') or []):
        raise ToolError('SCOPE_DENIED')
    return principal_from_user({**row, 'region_scope': region})


IDENTITY_QUERY = ('SELECT id, role, scopes, region_scope, enabled '
                  'FROM demo_users WHERE id = %s AND enabled')


def make_resolver(app_database, demo_user_id):
    """Build a resolver that reads one configured demo user from analytics_app.

    The user is fixed by server configuration, never by the client. app_database
    must connect with a role holding column-level SELECT on demo_users
    (mcp_app_access). A database failure surfaces as SCOPE_DENIED so the client
    cannot tell a connection problem from an authorization failure.
    """
    if not demo_user_id:
        raise ValueError('demo_user_id is required')

    def resolve() -> PrincipalContext:
        last_exc = None
        for attempt in range(2):
            try:
                with app_database.connect() as conn:
                    row = conn.execute(IDENTITY_QUERY, (demo_user_id,)).fetchone()
                return principal_from_row(row)
            except psycopg.OperationalError as exc:
                last_exc = exc
                if attempt == 0:
                    import time
                    time.sleep(0.05)
                    continue
                raise ToolError('SCOPE_DENIED') from None
            except psycopg.Error:
                raise ToolError('SCOPE_DENIED') from None
        raise ToolError('SCOPE_DENIED') from last_exc

    return resolve
