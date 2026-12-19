"""Strict UC-03 contracts. A persisted plan contains coordinates, never cell values."""
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field

ChartType = Literal['bar', 'line', 'pie', 'scatter', 'table', 'none']
Caveat = Literal['empty', 'partial', 'period_gap', 'masked', 'limited_evidence']
Scalar = str | int | float | bool | None


class StrictModel(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True, allow_inf_nan=False)


class ChartChoice(StrictModel):
    type: ChartType
    x: str | None = None
    y: str | None = None


class ClaimPlan(StrictModel):
    kind: Literal['value', 'highest', 'percent_change', 'point_change']
    metric: str
    dimension: str | None = None
    row_key: int = Field(ge=0)
    base_row_key: int | None = Field(default=None, ge=0)
    unit: Literal['raw', 'million_vnd', 'billion_vnd'] = 'raw'


class ClaimProposal(ClaimPlan):
    displayed: str = Field(min_length=1, max_length=400)
    label: Scalar = None
    base_label: Scalar = None
    direction: Literal['up', 'down', 'equal'] | None = None


class InsightPlan(StrictModel):
    version: Literal[1]
    chart: ChartChoice
    claims: list[ClaimPlan] = Field(max_length=4)
    caveats: list[Caveat] = Field(max_length=5)


class Evidence(StrictModel):
    column: str
    row_key: int = Field(ge=0)
    value: Scalar


class Insight(StrictModel):
    claim: str
    evidence: list[Evidence] = Field(min_length=1)


class ChartSpec(StrictModel):
    type: ChartType
    fields: dict[str, str]
    data: list[dict]


class InsightReport(StrictModel):
    chart_spec: ChartSpec
    chart_reason: str
    insights: list[Insight] = Field(max_length=4)
    caveats: list[str]

