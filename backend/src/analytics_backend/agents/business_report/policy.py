from analytics_backend.services.errors import ApiError
from analytics_db_tools.contracts import ToolError
from analytics_db_tools.policy import load_policy

REGIONS = {'north': 'BAC', 'central': 'TRUNG', 'south': 'NAM'}


def authorize(principal, requested):
    allowed_role = principal.role in ('regional_manager', 'marketing_analyst')
    grants = load_policy()['roles'].get(principal.role, {}).get('grants', [])
    if (allowed_role and 'business:read' in grants
            and {'data:read', 'business:read'}.issubset(principal.scopes)
            and (principal.role == 'marketing_analyst'
                 or requested in REGIONS and principal.assigned_region == REGIONS[requested])):
        return requested
    raise ToolError('PERMISSION_DENIED')


def api_authorize(principal, requested):
    try:
        authorize(principal, requested)
    except ToolError:
        raise ApiError(403, 'PERMISSION_DENIED', 'Tài khoản không có quyền đọc báo cáo trong phạm vi này.') from None

