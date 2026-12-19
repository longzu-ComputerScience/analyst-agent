from typing import Literal
from pydantic import BaseModel, Field
from uuid import UUID

KnowledgeDocType = Literal['table', 'column', 'metric', 'join_rule', 'example', 'event', 'other']
KnowledgeStatus = Literal['active', 'superseded', 'deprecated', 'wontfix']


class KnowledgeDocumentInput(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    doc_type: KnowledgeDocType
    content: str = Field(min_length=1, max_length=100_000)
    citation_ref: str = Field(min_length=3, max_length=255)
    aliases: list[str] = Field(default_factory=list, max_length=30)
    status: KnowledgeStatus = 'active'
    version: str | None = None
    base_document_id: UUID | None = None


class KnowledgeActivationInput(BaseModel):
    latest_version: int = Field(gt=0)
    active_version: int | None = Field(default=None, gt=0)
    reason: str = Field(min_length=1, max_length=500)


class KnowledgeDocumentOutput(BaseModel):
    id: str
    title: str
    doc_type: KnowledgeDocType
    content: str
    citation_ref: str
    aliases: list[str] = Field(default_factory=list)
    status: KnowledgeStatus = 'active'
    version: str
    indexed_version: str | None = None
    index_state: str | None = None
    updated_at: str | None = None


class KnowledgeJobOutput(BaseModel):
    index_job_id: str
    state: str
    error_safe: str | None = None
