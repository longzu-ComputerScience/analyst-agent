from uuid import UUID
from fastapi import APIRouter, Depends, Request

from analytics_backend.api.routes.observability import require_admin
from analytics_backend.evaluation_dashboard import snapshots, get_snapshot, view
from analytics_backend.services.errors import ApiError

router = APIRouter()


@router.get('/evals/runs')
def eval_runs(request: Request, user=Depends(require_admin)):
    return [view(s) for s in snapshots(request.app.state.settings)]


@router.get('/evals/runs/{rid}')
def eval_run(rid: UUID, request: Request, user=Depends(require_admin)):
    snapshot = get_snapshot(request.app.state.settings, rid)
    if snapshot is None:
        raise ApiError(404, 'NOT_FOUND', 'Evaluation snapshot not found.')
    return view(snapshot, include_cases=True)
