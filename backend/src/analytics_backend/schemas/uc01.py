from typing import Any, Literal
from pydantic import BaseModel, Field, model_validator

SupportKind = Literal['greeting', 'capabilities', 'app_help', 'out_of_scope', 'memory', 'semantic_answer']


class RouteDecision(BaseModel):
    kind: Literal['analytics', 'greeting', 'capabilities', 'app_help', 'out_of_scope']
    examples_requested: bool = Field(default=False, description='Hỏi ví dụ/câu hỏi mẫu về các khả năng, chưa yêu cầu một truy vấn cụ thể.')


class AssistantMessage(BaseModel):
    kind: SupportKind
    answer_text: str
    citations: list[dict[str, Any]] = Field(default_factory=list)
    knowledge_version: str | None = None
    retrieval_mode: str | None = None


class NaturalAnswer(BaseModel):
    answer_text: str = Field(min_length=1, max_length=4000)


class TimeRange(BaseModel):
    start: str | None = None
    end: str | None = None


class IntentSpec(BaseModel):
    metric: str | None = None
    dimensions: list[str] = Field(default_factory=list)
    filters: dict[str, Any] = Field(default_factory=dict)
    time_range: TimeRange = Field(default_factory=TimeRange)
    is_ambiguous: bool = False
    clarification_question: str | None = None
    cannot_answer_reason: str | None = None


class SQLGenerationOutput(BaseModel):
    query_plan_summary: str
    tables_used: list[str] = Field(default_factory=list)
    sql_query: str = ''
    cannot_answer_reason: str | None = None
    permission_denied_reason: str | None = None


class SQLAnswer(BaseModel):
    intent: IntentSpec
    sql: str | None = None
    tables_used: list[str] = Field(default_factory=list)
    attempts: int = Field(default=0, ge=0, le=3)
    result_preview: list[dict[str, Any]] = Field(default_factory=list, max_length=50)
    column_labels: dict[str, str] = Field(default_factory=dict)
    answer_text: str
    status: Literal['ok', 'no_data', 'cannot_answer', 'ambiguous', 'permission_denied', 'error']
    execution_time_ms: float = Field(default=0, ge=0)
    result_id: str | None = None
    semantic_citations: list[str] = Field(default_factory=list)
    citations: list[dict[str, Any]] = Field(default_factory=list)
    knowledge_version: str | None = None
    review_report: dict[str, Any] | None = None

    @model_validator(mode='after')
    def check_result(self):
        if self.status in ('ok', 'no_data') and self.sql is None:
            raise ValueError('Successful query needs SQL')
        if self.status == 'ok' and not self.result_preview:
            raise ValueError('ok needs rows')
        if self.status == 'no_data' and self.result_preview:
            raise ValueError('no_data cannot have rows')
        return self
