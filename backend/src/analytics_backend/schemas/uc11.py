from datetime import date
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

from .uc03 import ChartSpec, StrictModel

PeriodKind = Literal['week', 'month', 'quarter', 'year']
Scope = Literal['all', 'north', 'central', 'south']
MetricName = Literal['gmv', 'net_gmv', 'cancel_rate']
EventType = Literal['operation', 'promotion', 'logistics']


class PeriodInput(BaseModel):
    model_config = ConfigDict(extra='forbid')
    kind: PeriodKind | None = None
    start_date: date
    end_date: date  # inclusive on the wire

    @field_validator('start_date', 'end_date', mode='before')
    @classmethod
    def calendar_date(cls, value):
        if type(value) is date:
            return value
        if not isinstance(value, str) or len(value) != 10:
            raise ValueError('Use YYYY-MM-DD.')
        return date.fromisoformat(value)


class ReportOptions(BaseModel):
    model_config = ConfigDict(extra='forbid')
    period: PeriodInput
    requested_scope: Scope


class KPI(StrictModel):
    name: MetricName
    label: str
    unit: Literal['VND', '%']
    value: float | None
    prev: float | None
    yoy: float | None
    delta_pct: float | None
    sql_ref: str


class Highlight(StrictModel):
    text: str
    evidence: list[MetricName] = Field(min_length=1)
    event_refs: list[str]


class BusinessEvent(StrictModel):
    event_id: str = Field(pattern=r'^[A-Za-z0-9_-]{1,32}$')
    event_date: str
    region_id: Literal['BAC', 'TRUNG', 'NAM'] | None
    event_type: EventType
    event_name: str
    event_description: str


class Window(StrictModel):
    start_date: str
    end_date: str  # exclusive
    query_end_date: str | None  # exclusive, after limiting to comparable coverage


class BusinessReport(StrictModel):
    report_id: str
    title: str
    period: str
    period_kind: PeriodKind
    period_start: str
    period_end: str
    data_cutoff: str
    windows: dict[Literal['current', 'prev', 'yoy'], Window | None]
    scope: Scope
    requested_scope: Scope
    kpis: list[KPI] = Field(min_length=3, max_length=3)
    charts: list[ChartSpec] = Field(min_length=2, max_length=3)
    highlights: list[Highlight] = Field(min_length=1, max_length=5)
    summary: str
    caveats: list[str]
    events: list[BusinessEvent]
    created_at: str | None = None
    output_repairs: int = Field(ge=0, le=2)


class ReportSelection(StrictModel):
    metrics: list[MetricName] = Field(min_length=1, max_length=3)
    events: list[str] = Field(max_length=5)


def sql_reference(run_id: str, name: MetricName) -> str:
    return f'{UUID(run_id)}:{name}'

