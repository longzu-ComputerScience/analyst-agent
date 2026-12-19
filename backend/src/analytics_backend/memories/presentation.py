"""Presentation preferences are context data, separate from application policy."""
import unicodedata
from typing import Annotated, Literal
from pydantic import BaseModel, ConfigDict, Field, field_validator
from analytics_db_tools.output_safety import scan_output
from .safety import check_obvious_content

STYLE_KEYS = {'response_tone': 'tone', 'response_length': 'length', 'response_language': 'language'}
NOTE_PREFIX = 'presentation.'
MAX_NOTES = 12


def is_note_key(key):
    if not isinstance(key, str) or not key.startswith(NOTE_PREFIX):
        return False
    topic = key[len(NOTE_PREFIX):]
    return (1 <= len(topic) <= 48 and topic.isascii() and topic.isidentifier() and topic[0].isalpha()
            and topic not in {'tone', 'length', 'language', 'response_tone', 'response_length', 'response_language',
                             'display_unit', 'default_region', 'calendar_convention'})


def clean_note(value):
    if not isinstance(value, str):
        raise ValueError('Presentation preference must be text')
    value = ' '.join(unicodedata.normalize('NFC', value).split())
    if not 1 <= len(value) <= 300:
        raise ValueError('Presentation preference must contain 1-300 characters')
    scan_output(value)
    check_obvious_content(value)
    return value


class TurnPresentation(BaseModel):
    model_config = ConfigDict(extra='forbid')
    tone: Literal['friendly', 'formal', 'neutral'] | None = None
    length: Literal['concise', 'balanced', 'detailed'] | None = None
    language: Literal['vi', 'en'] | None = None
    notes: list[Annotated[str, Field(min_length=1, max_length=300)]] = Field(default_factory=list, max_length=6)

    @field_validator('notes')
    @classmethod
    def safe_notes(cls, values):
        return [clean_note(value) for value in values]


def build_presentation(preferences, turn=None):
    overrides = TurnPresentation.model_validate(turn or {}).model_dump(exclude_none=True)
    result = {field: preferences[key] for key, field in STYLE_KEYS.items() if key in preferences}
    saved_notes = [value for key, value in preferences.items() if is_note_key(key)]
    if saved_notes:
        result['saved_notes'] = saved_notes
    for key, value in overrides.items():
        if key != 'notes':
            result[key] = value
    if overrides.get('notes'):
        result['turn_notes'] = overrides['notes']
    return result
