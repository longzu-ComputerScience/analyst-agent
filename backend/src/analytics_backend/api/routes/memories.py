from uuid import UUID
from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel, Field, ConfigDict
from analytics_backend.api.dependencies import get_user
from analytics_backend.memories.preferences import Preferences

router = APIRouter()


class UpdateMemory(BaseModel):
    model_config = ConfigDict(extra='forbid')
    value_safe: str = Field(min_length=1, max_length=300)
    version: int = Field(ge=1)


@router.get('/memories')
def memories(request: Request, user=Depends(get_user)):
    return {'items': Preferences(request.app.state.db).list(str(user['id']))}


@router.patch('/memories/{mid}')
def update(mid: UUID, body: UpdateMemory, request: Request, user=Depends(get_user)):
    return Preferences(request.app.state.db, request.app.state.note_reviewer).update(
        str(user['id']), str(mid), body.value_safe, body.version)


@router.delete('/memories/{mid}', status_code=204)
def delete(mid: UUID, request: Request, user=Depends(get_user)):
    Preferences(request.app.state.db).delete(str(user['id']), str(mid))
    return Response(status_code=204)
