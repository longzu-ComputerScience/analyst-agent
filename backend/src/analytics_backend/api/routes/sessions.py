from uuid import UUID
from fastapi import APIRouter, Depends, Header, Query, Request, Response
from analytics_backend.api.dependencies import get_user
from analytics_backend.schemas.api import CreateSession, UpdateSession, CreateRun

router = APIRouter()


@router.get('/sessions')
def sessions(request: Request, limit: int = Query(default=20, ge=1, le=100), cursor: str | None = None, user=Depends(get_user)):
    return request.app.state.repo.sessions(str(user['id']), limit, cursor)


@router.post('/sessions', status_code=201)
def create_session(body: CreateSession, request: Request, user=Depends(get_user)):
    return {'request_id': request.state.request_id, **request.app.state.repo.create_session(str(user['id']), body.title)}


@router.get('/sessions/{sid}')
def session(sid: UUID, request: Request, user=Depends(get_user)):
    return request.app.state.repo.session(str(user['id']), str(sid), request.state.request_id)


@router.patch('/sessions/{sid}')
def update_session(sid: UUID, body: UpdateSession, request: Request, user=Depends(get_user)):
    return {'request_id': request.state.request_id, **request.app.state.repo.update_session(str(user['id']), str(sid), body.model_dump(exclude_unset=True))}


@router.delete('/sessions/{sid}', status_code=204)
def delete_session(sid: UUID, request: Request, user=Depends(get_user)):
    request.app.state.repo.delete_session(str(user['id']), str(sid))
    return Response(status_code=204)


@router.post('/sessions/{sid}/runs', status_code=202)
def create_run(sid: UUID, body: CreateRun, request: Request, idempotency_key: str | None = Header(default=None), user=Depends(get_user)):
    return request.app.state.repo.create_run(str(user['id']), str(sid), body, idempotency_key, request.state.request_id)
