"""Share one provider and its token/repair counters across UC-01, UC-03 and UC-04."""
from .insights.model import InsightModel
from .text_to_sql.model import TextToSQLModel
from .text_to_sql.prompts import build_system
from analytics_backend.memories.model import MemoryModel
from analytics_backend.memories.prompts import PRESENTATION_RULES


class AnalyticsModel(TextToSQLModel, MemoryModel, InsightModel):
    default_system = build_system(PRESENTATION_RULES)
    support_system = default_system

    def context_overhead(self):
        return self.default_system + self.skill + self.policy_skill + getattr(self, 'uc04_schema_context', '')
