from uuid import UUID
from fastapi import APIRouter, Depends, Request
from analytics_backend.api.dependencies import get_user
from analytics_db_tools.policy import principal_from_user

router = APIRouter()


@router.get('/results/{result_id}')
def result(result_id: UUID, request: Request, user=Depends(get_user)):
    return request.app.state.repo.result(str(user['id']), str(result_id), principal_from_user(user))
