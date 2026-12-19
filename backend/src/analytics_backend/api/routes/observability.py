from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request

from analytics_backend.api.dependencies import get_user
from analytics_backend.services.errors import ApiError
from analytics_backend.observability import overview, detail

router = APIRouter()


def require_admin(user=Depends(get_user)):
    if user['role'] != 'data_admin':
        raise ApiError(403, 'PERMISSION_DENIED', 'Only data administrators may inspect telemetry.')
    return user


@router.get('/observability/overview')
def get_overview(request: Request, hours: int = Query(24, ge=1, le=168), user=Depends(require_admin)):
    with request.app.state.db.connect() as conn:
        return overview(conn, request.app.state.settings, hours)


@router.get('/observability/runs/{rid}')
def get_detail(rid: UUID, request: Request, user=Depends(require_admin)):
    with request.app.state.db.connect() as conn:
        result = detail(conn, request.app.state.settings, rid)
    if result is None:
        raise ApiError(404, 'NOT_FOUND', 'Run not found.')
    return result
