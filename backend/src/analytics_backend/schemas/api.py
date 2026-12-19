from typing import Literal
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class Input(BaseModel):
    model_config = ConfigDict(extra='forbid')


class Login(Input):
    username: str = Field(min_length=1, max_length=320)
    password: str = Field(min_length=1, max_length=1024)


class CreateSession(Input):
    title: str | None = Field(default=None, max_length=120)


class UpdateSession(Input):
    title: str | None = Field(default=None, min_length=1, max_length=120)
    pinned: bool | None = Field(default=None, strict=True)

    @field_validator('title')
    @classmethod
    def trim_title(cls, value):
        if value is None or not value.strip():
            raise ValueError('Title required')
        return value.strip()

    @model_validator(mode='after')
    def nonempty(self):
        if not self.model_fields_set or any(getattr(self, k) is None for k in self.model_fields_set):
            raise ValueError('At least one non-null field required')
        return self


class CreateRun(Input):
    question: str = Field(min_length=1, max_length=8000)
    mode: str = 'chat'
    options: dict = Field(default_factory=dict)

    @field_validator('question')
    @classmethod
    def trim_question(cls, value):
        if not value.strip():
            raise ValueError('Question required')
        return value.strip()


class PlanPatch(Input):
    dimensions: list[str] = Field(min_length=1, max_length=8)


class SubmitInput(Input):
    interaction_id: str
    # Optional only for plan review, where the edited plan is the answer.
    answer: str | None = Field(default=None, min_length=1, max_length=8000)
    memory_action: Literal['replace', 'keep'] | None = None
    plan_patch: PlanPatch | None = None
