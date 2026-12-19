"""analysis_plan.json: the task state of one UC-05 run.

The plan is the only thing resume needs. A step that is `done` carries its SQL
and aggregated rows, so it is never executed again.
"""
from datetime import datetime, timezone
from typing import Literal
from pydantic import BaseModel, Field
from .dimensions import DEFAULT_ORDER, DIMENSIONS
from .metrics import METRICS

StepStatus = Literal['todo', 'doing', 'done', 'skipped', 'failed']
TRANSITIONS = {'todo': {'doing', 'skipped'}, 'doing': {'done', 'failed', 'todo'},
               'done': set(), 'skipped': set(), 'failed': set()}


class PlanError(ValueError):
    def __init__(self, code):
        self.code = code
        super().__init__(code)


def now():
    return datetime.now(timezone.utc).isoformat()


class Limits(BaseModel):
    max_depth: int = Field(4, ge=1, le=4)
    max_queries: int = Field(20, ge=2, le=20)
    drill_share: float = 0.5
    drill_excess: float = 0.3
    max_retries: int = Field(2, ge=0, le=2)
    min_branch_share: float = 0.05


class Step(BaseModel):
    step_id: str
    kind: Literal['metric', 'dimension']
    dimension: str
    status: StepStatus = 'todo'
    description: str = ''
    metric: str | None = None
    focus: list[dict] = Field(default_factory=list)
    attempts: int = 0
    sql: str | None = None
    sql_fingerprint: str | None = None
    rows: list[dict] = Field(default_factory=list)
    decision: dict | None = None
    reconciliation: dict | None = None
    error_safe: str | None = None
    skip_reason: str | None = None
    started_at: str | None = None
    finished_at: str | None = None


class Plan(BaseModel):
    version: int = 1
    run_id: str
    question: str
    metric: str
    active_metric: str
    sign: int = 1                     # contribution sign of the active metric inside the asked metric
    periods: dict
    scope: list[dict] = Field(default_factory=list)
    principal_fingerprint: str
    limits: Limits = Field(default_factory=Limits)
    status: Literal['draft', 'awaiting_review', 'approved', 'running', 'finished'] = 'draft'
    outcome: str | None = None
    edited_by_user: bool = False
    premise: dict | None = None
    focus_path: list[dict] = Field(default_factory=list)
    focus_delta: float | None = None
    depth: int = 0
    queries_used: int = 0
    query_log: list[dict] = Field(default_factory=list)
    steps: list[Step] = Field(default_factory=list)
    catalogs: dict = Field(default_factory=dict)
    unanalyzed: list[dict] = Field(default_factory=list)
    reconciliation: dict | None = None
    caveats: list[str] = Field(default_factory=list)
    events: list[dict] = Field(default_factory=list)

    def step(self, step_id) -> Step:
        return next(s for s in self.steps if s.step_id == step_id)

    def move(self, step: Step, status: str, **fields):
        if status not in TRANSITIONS[step.status]:
            raise PlanError(f'INVALID_TRANSITION:{step.status}->{status}')
        step.status = status
        for key, value in fields.items():
            setattr(step, key, value)
        if status == 'doing':
            step.started_at = now()
        elif status in ('done', 'failed', 'skipped'):
            step.finished_at = now()

    def next_todo(self) -> Step | None:
        return next((s for s in self.steps if s.status == 'todo'), None)

    def recover(self):
        """A step left `doing` by a crash has no committed result: run it again."""
        for step in self.steps:
            if step.status == 'doing':
                self.move(step, 'todo')


def allowed_dimensions(metric: str, principal_role: str, scope: list[dict]) -> list[str]:
    fixed = {f['dimension'] for f in scope}
    if principal_role == 'regional_manager':
        fixed.add('region')
    blocked = set()
    if metric != 'net_gmv':
        blocked = set(METRICS[metric].blocked_dimensions)
    return [d for d in DEFAULT_ORDER if d not in fixed and d not in blocked]


def default_dimensions(metric: str, allowed: list[str]) -> list[str]:
    # order_status explains refunds; for other metrics it mostly restates the metric filter.
    wanted = [d for d in DEFAULT_ORDER if d != 'order_status' or metric in ('refund', 'net_gmv')]
    return [d for d in wanted if d in allowed]


def build_steps(metric: str, dimensions: list[str]) -> list[Step]:
    steps = []
    if METRICS[metric].components:
        steps.append(Step(step_id='m1', kind='metric', dimension='metric',
                          description='Tách chỉ số thành các thành phần cộng (GMV − hoàn hàng).'))
    for index, dimension in enumerate(dimensions, 1):
        steps.append(Step(step_id=f's{index}', kind='dimension', dimension=dimension,
                          description=f'Phân rã theo {DIMENSIONS[dimension].label.lower()}.'))
    return steps


def apply_patch(plan: Plan, dimensions: list[str], allowed: list[str]):
    """User edit at plan review: keep, drop, add or reorder whitelisted dimensions."""
    if not isinstance(dimensions, list) or not dimensions or not all(isinstance(d, str) for d in dimensions):
        raise PlanError('PLAN_EMPTY')
    if len(set(dimensions)) != len(dimensions):
        raise PlanError('PLAN_DUPLICATE_DIMENSION')
    if any(d not in allowed for d in dimensions):
        raise PlanError('PLAN_DIMENSION_NOT_ALLOWED')
    if len(dimensions) > plan.limits.max_depth + 2:
        raise PlanError('PLAN_TOO_LONG')
    if plan.status != 'awaiting_review':
        raise PlanError('PLAN_NOT_EDITABLE')
    previous = [s.dimension for s in plan.steps if s.kind == 'dimension']
    plan.steps = build_steps(plan.metric, dimensions)
    plan.edited_by_user = dimensions != previous
    plan.status = 'approved'
