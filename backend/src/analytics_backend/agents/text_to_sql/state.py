from typing import TypedDict, Any


class UC01State(TypedDict, total=False):
    question: str
    route: str
    resume_query: bool
    help_examples: bool
    attempts: int
    output_repairs: int
    empty_result_retry_used: bool
    empty_result_correction: str | None
    intent: dict
    status: str
    error_code: str | None
    execution_time_ms: float
    query_plan_summary: str
    clarification: str | None
    schema: Any
    candidate: Any
    validation: Any
    execution: Any
    answer: Any
    semantic_context: str
    semantic_citations: list[str]
    citations: list[dict]
    knowledge_version: str | None
    review_rounds: int
    answer_repairs: int
    review_summary: dict
    review_feedback: list
    review_action: str
    memory_context: dict
    turn_plan: dict
    planning_knowledge: Any
    memory_receipts: list
    memory_message: str
    display_unit: str
    pending_memories: list
    memory_choices: dict | None
    response_preferences: dict
