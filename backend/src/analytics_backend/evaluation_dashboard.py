"""Read-only, versioned snapshots from independent eval runners.

Only trusted local evaluators publish files to this directory. The API never
executes evaluations, accepts uploads, or reads arbitrary paths from clients.
"""
from datetime import datetime
from pathlib import Path
from typing import Annotated, Literal
from uuid import UUID
import math
import re

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, ValidationError, model_validator

from .agents.reviewer.schemas import ReviewCategory, ReviewSource, ReviewVerdict
from .config import ROOT
from .observability import clean_span

MAX_FILE = 2_000_000
MAX_FILES = 100
MAX_CASE_SPANS = 24
CaseId = Annotated[str, Field(pattern=r'^[A-Za-z0-9_-]{1,40}$')]
Number = Annotated[float, Field(ge=0, le=1e15, allow_inf_nan=False)]
Tokens = Annotated[int, Field(ge=0, le=10**12)]
TraceSpan = Annotated[dict, AfterValidator(clean_span)]


class ReviewEvidence(BaseModel):
    model_config = ConfigDict(extra='forbid')
    expected: ReviewVerdict
    predicted: ReviewVerdict | None
    source: ReviewSource
    expected_category: ReviewCategory | None = None
    observed_categories: Annotated[list[ReviewCategory], Field(max_length=8)] = Field(default_factory=list)


class Case(BaseModel):
    model_config = ConfigDict(extra='forbid')
    id: CaseId
    uc: Annotated[str, Field(pattern=r'^(?:UC-(?:0[1-9]|11)|FULL)$')]
    passed: bool
    ex_passed: bool | None = None
    latency_ms: Number | None = None
    tokens: Tokens | None = None
    cost_vnd: Number | None = None
    trace: Annotated[list[TraceSpan], Field(max_length=MAX_CASE_SPANS)] = Field(default_factory=list)
    trace_truncated: bool = False
    review: ReviewEvidence | None = None


class Snapshot(BaseModel):
    model_config = ConfigDict(extra='forbid')
    schema_version: Literal[1]
    id: UUID
    version: Annotated[str, Field(pattern=r'^(?:[0-9a-f]{7,40}|unknown)$')]
    created_at: datetime
    mode: Literal['offline', 'live', 'postgres', 'mixed']
    suite: Annotated[str, Field(pattern=r'^(?:UC(?:0[1-9]|11)|FULL)(?:-(?:smoke|full|offline|live|postgres))?$')]
    dataset_snapshot: Annotated[str, Field(pattern=r'^[0-9a-f]{64}$')] | None = None
    cases: Annotated[list[Case], Field(min_length=1, max_length=1000)]

    @model_validator(mode='after')
    def valid(self):
        if self.created_at.tzinfo is None:
            raise ValueError('Timestamp requires timezone')
        if len({(c.uc, c.id) for c in self.cases}) != len(self.cases):
            raise ValueError('Duplicate case')
        if self.mode == 'offline' and any(c.ex_passed is not None for c in self.cases):
            raise ValueError('Offline diagnostics cannot claim execution accuracy')
        if any(c.ex_passed is not None for c in self.cases) and not self.dataset_snapshot:
            raise ValueError('Execution accuracy requires dataset snapshot')
        return self


def directory(settings):
    return ROOT / Path(settings.get('EVAL_DASHBOARD_DIR', '_local/artifacts/dashboard'))


def load(path):
    try:
        if path.is_symlink() or not path.is_file() or path.stat().st_size > MAX_FILE:
            return None
        snapshot = Snapshot.model_validate_json(path.read_bytes())
        return snapshot if path.stem == str(snapshot.id) else None
    except (OSError, ValueError, ValidationError):
        return None


def snapshots(settings):
    root = directory(settings)
    try:
        paths = sorted(root.glob('*.json'), key=lambda p: p.stat().st_mtime, reverse=True)[:MAX_FILES]
    except OSError:
        return []
    return sorted((s for p in paths if (s := load(p)) is not None),
                  key=lambda s: s.created_at, reverse=True)


def get_snapshot(settings, run_id):
    return load(directory(settings) / f'{run_id}.json')


def mean(values):
    return sum(values)/len(values) if values else None


def view(snapshot, include_cases=False):
    cases = snapshot.cases
    ex = [c.ex_passed for c in cases if c.ex_passed is not None]
    latencies = sorted(c.latency_ms for c in cases if c.latency_ms is not None)
    tokens = [c.tokens for c in cases if c.tokens is not None]
    costs = [c.cost_vnd for c in cases if c.cost_vnd is not None]
    result = {
        'id': str(snapshot.id), 'version': snapshot.version, 'created_at': snapshot.created_at,
        'suite': snapshot.suite, 'mode': snapshot.mode, 'dataset_snapshot': snapshot.dataset_snapshot,
        'case_count': len(cases), 'passed_count': sum(c.passed for c in cases),
        'pass_rate': sum(c.passed for c in cases)/len(cases),
        'execution_accuracy': mean(ex), 'ex_verified_cases': len(ex),
        'latency_p95_ms': latencies[math.ceil(.95*len(latencies))-1] if latencies else None,
        'avg_tokens': mean(tokens), 'avg_cost': mean(costs),
        'latency_cases': len(latencies), 'token_cases': len(tokens), 'cost_cases': len(costs),
    }
    if include_cases:
        result['cases'] = [
            {'id': f'{c.uc}:{c.id}', 'name': f'{c.uc} / {c.id}', 'uc': c.uc,
             'passed': c.passed, 'ex_passed': c.ex_passed, 'latency_ms': c.latency_ms,
             'tokens': c.tokens, 'cost': c.cost_vnd,
             'detail': 'Measured execution result' if c.ex_passed is not None else 'Diagnostic check',
             'trace': c.trace, 'trace_truncated': c.trace_truncated,
             'review': c.review.model_dump() if c.review is not None else None} for c in cases
        ]
    return result
