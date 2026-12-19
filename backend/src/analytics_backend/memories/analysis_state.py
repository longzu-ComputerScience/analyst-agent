from copy import deepcopy
from typing import Any, Literal
from pydantic import BaseModel, Field, ConfigDict, model_validator
import sqlglot
from sqlglot import exp
from analytics_backend.schemas.uc01 import IntentSpec
from .presentation import TurnPresentation


class AnalysisState(IntentSpec):
    last_sql: str | None = None
    last_result_ref: str | None = None


class Change(BaseModel):
    model_config = ConfigDict(extra='forbid')
    field: Literal['metric', 'dimensions', 'filters', 'time_range']
    op: Literal['keep', 'set', 'add', 'remove'] = Field(description='For filters, set/add update only supplied keys; remove explicitly deletes named keys. Other fields use ordinary set semantics.')
    value: Any = None

    @model_validator(mode='before')
    @classmethod
    def normalize_single_field_item(cls, data):
        # A single dimension/filter key has the same semantics as a one-item
        # list. Normalize this common structured-model variation locally.
        if isinstance(data, dict) and isinstance(data.get('value'), str):
            if (data.get('field') == 'dimensions' and data.get('op') in ('add', 'remove', 'set')
                    or data.get('field') == 'filters' and data.get('op') == 'remove'):
                return {**data, 'value': [data['value']]}
        return data


class PreferenceProposal(BaseModel):
    model_config = ConfigDict(extra='forbid')
    key: str
    value: str
    evidence: str = Field(min_length=2, description='Verbatim quote from the current user showing intent; a short reminder may resolve its value from recent context. Never translate evidence.')
    scope: Literal['persistent', 'turn', 'uncertain', 'none'] = Field(default='persistent',
        description='Infer semantically: persistent=future default; turn=this turn; uncertain=ask; none=no request, negation or quotation. Default reads legacy checkpoints only.')
    equivalent_value: str | None = Field(default=None, max_length=300,
        description='Only presentation.*: copy the exact existing value when the same key has equivalent meaning. Otherwise null. Do not translate it.')


class TurnPlan(BaseModel):
    model_config = ConfigDict(extra='forbid')
    kind: Literal['new', 'followup', 'clarification', 'memory_only', 'support']
    changes: list[Change] = Field(default_factory=list)
    preferences: list[PreferenceProposal] = Field(default_factory=list, max_length=12)
    clarification_question: str | None = Field(default=None, description='Specific clarification question in Vietnamese when intent or reference is ambiguous.')
    display_unit: Literal['vnd', 'million_vnd'] | None = None
    presentation: TurnPresentation = Field(default_factory=TurnPresentation)

    @model_validator(mode='after')
    def unique_preferences(self):
        keys = [p.key for p in self.preferences]
        if len(keys) != len(set(keys)):
            raise ValueError('One preference operation per key per turn')
        return self


def merge_intent(previous, changes, *, fresh=False):
    """A backend applies explicit field operations; the model never replaces state wholesale."""
    result = IntentSpec().model_dump() if fresh else IntentSpec.model_validate(previous or {}).model_dump()
    result.update(is_ambiguous=False, clarification_question=None, cannot_answer_reason=None)
    for change in changes:
        field, op, value = change.field, change.op, deepcopy(change.value)
        if op == 'keep':
            continue
        if field == 'filters':
            # Follow-up filter updates are patches. Omitted keys are not removal
            # requests; only an explicit remove (or a fresh topic) clears them.
            if op in ('set', 'add') and isinstance(value, dict):
                result[field].update(value)
            elif op == 'remove' and isinstance(value, list):
                for key in value:
                    result[field].pop(key, None)
            else:
                raise ValueError('Invalid filter operation')
        elif field == 'time_range' and op == 'set' and value is None:
            # Relative periods have no literal date bounds until SQL reads the data.
            result[field] = {}
        elif op == 'set':
            result[field] = value
        elif field == 'dimensions' and isinstance(value, list):
            result[field] = list(dict.fromkeys(result[field] + value)) if op == 'add' else [v for v in result[field] if v not in value]
        else:
            raise ValueError('Invalid state operation')
    return IntentSpec.model_validate(result)


def safe_sql(sql):
    tree = sqlglot.parse_one(sql, read='postgres')
    # Literal values are not needed for restoring intent. Retain only SQL structure.
    for literal in list(tree.find_all(exp.Literal)):
        literal.replace(exp.Placeholder())
    for node in tree.walk():
        node.comments = None
    return tree.sql(dialect='postgres')


def committed_state(intent, sql, result_id):
    return AnalysisState(**IntentSpec.model_validate(intent).model_dump(),
                         last_sql=safe_sql(sql), last_result_ref=str(result_id)).model_dump()
