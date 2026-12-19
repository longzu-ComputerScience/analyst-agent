from pathlib import Path
import os
import yaml
from sqlglot import exp
from .contracts import PrincipalContext

ROOT = Path(os.environ.get('PROJECT_ROOT', Path(__file__).resolve().parents[3]))


class PolicyDenied(Exception):
    def __init__(self, code='SENSITIVE_COLUMN_BLOCKED', decision='deny_column'):
        self.code, self.decision = code, decision


def load_policy(path=None):
    with open(path or ROOT / 'policies/rbac.yaml', encoding='utf-8') as stream:
        return yaml.safe_load(stream)


def principal_from_user(user):
    role, scopes = user['role'], set(user['scopes'] or [])
    if role in ('regional_manager', 'marketing_analyst') and 'data:read' in scopes:
        scopes.add('business:read')
    if role == 'hr_staff' and 'data:sensitive' in scopes:
        scopes.update(('hr:read', 'hr:compensation:read'))
    if role == 'data_admin':
        if 'knowledge:write' in scopes:
            scopes.update(('schema:read', 'metadata:write'))
        if 'approval:decide' in scopes:
            scopes.add('expensive_query:approve')
    return PrincipalContext(actor_id=str(user['id']), role=role, scopes=sorted(scopes),
                            assigned_region=user.get('region_scope'))


def operation(column):
    node = column.parent
    while node is not None and not isinstance(node, exp.Select):
        if isinstance(node, exp.AggFunc):
            return 'aggregate'
        if isinstance(node, exp.Join):
            return 'join'
        if isinstance(node, exp.Group):
            return 'group_by'
        if isinstance(node, (exp.Where, exp.Having)):
            return 'predicate'
        if isinstance(node, exp.Order):
            return 'order_by'
        node = node.parent
    return 'select'


def check_column(table, column, op, principal, policy):
    key = f'{table}.{column}'
    sensitive = {c for fields in policy['classification'].values() for c in fields}
    sensitive.update(('orders.customer_id',))
    role = policy['roles'].get(principal.role, {})
    if table == 'employees':
        if principal.role != 'hr_staff' or 'hr:read' not in principal.scopes:
            raise PolicyDenied(decision='deny_role')
    elif 'business:read' not in principal.scopes:
        raise PolicyDenied(decision='deny_role')
    if key not in sensitive:
        return None
    if key in policy['classification'].get('identifier', []) or key == 'orders.customer_id':
        # Identifier operations are explicit policy grants; projection stays denied by default.
        allowed_operations = role.get('identifier_operations', {}).get(key, ['join', 'aggregate'])
        if op in allowed_operations and 'business:read' in principal.scopes:
            return None
        raise PolicyDenied()
    grant = role.get('sensitive_fields', {}).get(key)
    if isinstance(grant, list):
        grant = {'operations': grant}
    if not grant or op not in grant.get('operations', []):
        raise PolicyDenied()
    if grant.get('required_scope') and grant['required_scope'] not in principal.scopes:
        raise PolicyDenied(decision='deny_role')
    if grant.get('mask_required'):
        strategy = policy.get('masking', {}).get('configured_fields', {}).get(key)
        if not policy.get('masking', {}).get('enabled') or strategy not in ('phone', 'email'):
            raise PolicyDenied('MASKING_POLICY_MISSING', 'masking_policy_missing')
        if op != 'select':
            raise PolicyDenied()
        return strategy
    return None


def region_filter(table, region):
    # These are fixed reviewed predicates, never text from the user or model.
    if region not in ('BAC', 'TRUNG', 'NAM'):
        raise PolicyDenied('ROW_SCOPE_DENIED', 'deny_row_scope')
    if table in ('orders', 'regions', 'provinces', 'business_events'):
        return f"region_id = '{region}'"
    if table in ('order_items', 'payments', 'reviews', 'order_promotions'):
        return f"order_id IN (SELECT order_id FROM public.orders WHERE region_id = '{region}')"
    if table == 'customers':
        return f"customer_id IN (SELECT customer_id FROM public.orders WHERE region_id = '{region}')"
    if table == 'channels':
        return f"channel_id IN (SELECT channel_id FROM public.orders WHERE region_id = '{region}')"
    if table in ('products', 'sellers'):
        key = 'product_id' if table == 'products' else 'seller_id'
        return f"{key} IN (SELECT i.{key} FROM public.order_items i JOIN public.orders o ON o.order_id=i.order_id WHERE o.region_id='{region}')"
    if table == 'categories':
        return f"category_id IN (SELECT p.category_id FROM public.products p JOIN public.order_items i ON i.product_id=p.product_id JOIN public.orders o ON o.order_id=i.order_id WHERE o.region_id='{region}')"
    if table == 'promotions':
        return f"promotion_id IN (SELECT p.promotion_id FROM public.order_promotions p JOIN public.orders o ON o.order_id=p.order_id WHERE o.region_id='{region}')"
    # Dimension tables lack a universally safe regional grain in Phase 1.
    # Fail closed instead of presenting a nationwide dimension as regional data.
    raise PolicyDenied('ROW_SCOPE_DENIED', 'deny_row_scope')

def masking_expression(column, strategy):
    """Build a trusted PostgreSQL AST mask; never splice user SQL into a template.

    The principal must already have an explicit field + operation grant.
    Only direct SELECT projections can be masked; predicates/aggregates are denied.
    """
    import sqlglot

    templates = {
        'phone': (
            "CASE WHEN __uc08_value__ IS NULL THEN NULL "
            "WHEN LENGTH(CAST(__uc08_value__ AS TEXT)) < 7 THEN '***' "
            "ELSE CONCAT(LEFT(CAST(__uc08_value__ AS TEXT), 3), '****', "
            "RIGHT(CAST(__uc08_value__ AS TEXT), 3)) END"
        ),
        'email': (
            "CASE WHEN __uc08_value__ IS NULL THEN NULL "
            "WHEN STRPOS(CAST(__uc08_value__ AS TEXT), '@') <= 1 THEN '***' "
            "ELSE CONCAT(LEFT(SPLIT_PART(CAST(__uc08_value__ AS TEXT), '@', 1), 1), "
            "'***@', SPLIT_PART(CAST(__uc08_value__ AS TEXT), '@', 2)) END"
        ),
    }
    template = templates.get(strategy)
    if not template:
        raise PolicyDenied('MASKING_POLICY_MISSING', 'masking_policy_missing')
    result = sqlglot.parse_one(template, read='postgres')
    for placeholder in list(result.find_all(exp.Column)):
        if placeholder.name == '__uc08_value__':
            placeholder.replace(column.copy())
    return result
