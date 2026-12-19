from typing import Literal
from uuid import UUID
from pydantic import BaseModel, ConfigDict, Field
from fastapi import APIRouter, Depends, Request, Header
from analytics_backend.api.dependencies import get_user
from analytics_backend.approvals.decisions import ApprovalService

router = APIRouter()


class Decision(BaseModel):
    model_config = ConfigDict(extra='forbid')
    decision: Literal['approve', 'reject', 'use_alternative']
    alternative_id: UUID | None = None
    reason: str | None = Field(default=None, max_length=2000)


@router.get('/approvals')
def approvals(request: Request, user=Depends(get_user)):
    return {'items': ApprovalService(request.app.state.db, request.app.state.settings).list(user)}


@router.post('/approvals/{aid}/decision', status_code=202)
def decide(aid: UUID, body: Decision, request: Request, user=Depends(get_user),
           idempotency_key: str | None = Header(default=None)):
    return ApprovalService(request.app.state.db, request.app.state.settings).decide(
        user, str(aid), body.model_dump(mode='json', exclude_none=True), idempotency_key)
