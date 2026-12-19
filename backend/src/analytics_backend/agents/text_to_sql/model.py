"""UC01 model adapter; no memory prompts or memory-model dependency."""
from analytics_backend.config import ROOT
from analytics_backend.llm.client import StructuredModelClient
from analytics_backend.schemas.uc01 import IntentSpec, SQLGenerationOutput, RouteDecision, NaturalAnswer
from .prompts import SYSTEM


class TextToSQLModel(StructuredModelClient):
    default_system = SYSTEM

    def __init__(self, settings):
        super().__init__(settings)
        self.skill = (ROOT / 'skills/text-to-sql/SKILL.md').read_text(encoding='utf-8')
        self.policy_skill = (ROOT / 'skills/pii-safe-query/SKILL.md').read_text(encoding='utf-8')

    def parse_intent(self, question, metadata):
        return self._call(IntentSpec, {'task': 'parse_intent', 'question': question, 'schema_context': metadata})

    def route_request(self, question):
        return self._call(RouteDecision, {'task': 'route_request', 'question': question})

    def generate_sql(self, **kwargs):
        payload = {'task': 'generate_sql', 'skill': self.skill,
                   'policy_skill': self.policy_skill, **kwargs}
        if kwargs.get('semantic_context'):
            payload['semantic_layer_instruction'] = (
                'Ưu tiên định nghĩa metric, filter và join trong semantic_context. '
                'Nếu context không định nghĩa metric thì không tự đặt công thức; trả cannot_answer_reason. '
                'Citation refs cho biết nguồn semantic được dùng.'
            )
        return self._call(SQLGenerationOutput, payload)

    def compose_answer(self, **kwargs):
        return self._call(NaturalAnswer, {'task': 'compose_answer', **kwargs})
