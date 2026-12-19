import json
import os
import sys
from pathlib import Path

# Ensure UTF-8 output on Windows
sys.stdout.reconfigure(encoding='utf-8')
sys.stderr.reconfigure(encoding='utf-8')

# Ensure paths
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend" / "src"))
sys.path.insert(0, str(ROOT / "db-tools" / "src"))
sys.path.insert(0, str(ROOT))

import psycopg
from psycopg.rows import dict_row

from analytics_backend.config import Settings
from analytics_backend.retrieval.semantic_layer import SemanticLayer
from analytics_backend.retrieval.semantic_answer import UC02RAGAnswerer
from analytics_backend.agents.text_to_sql.graph import UC01Agent
from analytics_backend.agents.model import AnalyticsModel
from analytics_backend.agents.text_to_sql.prompts import OpenAIModel
from analytics_backend.memories.model import MemoryModel
from analytics_backend.memories.analysis_state import TurnPlan, merge_intent
from analytics_backend.agents.reviewer.reviewer import SqlReviewer
from analytics_backend.agents.reviewer.model import ReviewModel
from analytics_db_tools.contracts import ExecutionResult, PrincipalContext
from analytics_db_tools.schema_tool import GetTableSchemaTool
from analytics_db_tools.validator_tool import ValidateSQLTool
from analytics_db_tools.executor_tool import ExecuteSQLTool
from analytics_db_tools.explain_tool import ExplainQueryTool
from analytics_db_tools.database.connection import ReadOnlyDatabase

def test_uc02():
    print("--- [TEST UC-02: Retrieval & RAG Question Answering] ---")
    settings = Settings.read()
    semantic = SemanticLayer(lambda: psycopg.connect(**settings.rag_db_kwargs(), row_factory=dict_row), settings)
    answerer = UC02RAGAnswerer(settings)

    # 1. Answerable case
    q1 = "Khách hàng active được xác định như thế nào trong báo cáo?"
    retrieved = semantic.retrieve(q1, top_k=5, role="marketing_analyst", strategy="vector")
    ans1 = answerer.answer(q1, retrieved.chunks)
    print(f"Q1: {q1}")
    print(f"  Retrieved count: {len(retrieved.chunks)}")
    print(f"  Top ref: {retrieved.chunks[0]['citation_ref'] if retrieved.chunks else 'None'}")
    print(f"  Abstained: {ans1.abstained}")
    print(f"  Citations: {ans1.citations}")
    print(f"  Claims count: {len(ans1.claims)}")
    assert not ans1.abstained, "Q1 should not abstain"
    assert "METRIC_ACTIVE_CUSTOMER" in ans1.citations or any("METRIC_ACTIVE_CUSTOMER" in c['citation_ref'] for c in retrieved.chunks)

    # 2. Unknown metric case (NPS)
    q2 = "Chỉ số NPS của Việt Kết được tính như thế nào?"
    retrieved2 = semantic.retrieve(q2, top_k=5, role="marketing_analyst", strategy="vector")
    ans2 = answerer.answer(q2, retrieved2.chunks)
    print(f"Q2: {q2}")
    print(f"  Abstained: {ans2.abstained}")
    print(f"  Citations: {ans2.citations}")
    assert ans2.abstained, "Q2 must abstain on unknown metric NPS"
    print("UC-02: PASS\n")

def test_uc01():
    print("--- [TEST UC-01: Text-to-SQL Core with UC-02 Context] ---")
    settings = Settings.read()
    business = ReadOnlyDatabase(**settings.db_kwargs(business=True))
    model = OpenAIModel(settings)
    schema_tool = GetTableSchemaTool(business)
    validator = ValidateSQLTool()
    executor = ExecuteSQLTool(business)
    
    # Enable UC02 semantic layer connection
    rag_kwargs = settings.rag_db_kwargs()
    semantic = SemanticLayer(lambda: psycopg.connect(**rag_kwargs, row_factory=dict_row), settings)
    semantic_answerer = UC02RAGAnswerer(settings)

    agent = UC01Agent(model, schema_tool, validator, executor,
                      semantic_layer=semantic, semantic_answerer=semantic_answerer)

    # Test with unambiguous question
    q = "Liệt kê danh sách tất cả các kênh bán hàng hiện có trên hệ thống."
    principal = PrincipalContext(actor_id='eval_user', role='marketing_analyst', scopes=['business:read'])
    answer, execution, state = agent.run(q, principal, "smoke_test_run")
    
    print(f"Question: {q}")
    print(f"  Status: {answer.status}")
    print(f"  SQL: {answer.sql}")
    print(f"  Tables used: {answer.tables_used}")
    print(f"  Answer: {answer.answer_text}")
    print(f"  Rows returned: {execution.row_count if execution else 0}")
    assert answer.status == "ok", f"Expected ok, got {answer.status}"
    assert "channels" in answer.tables_used
    assert execution and execution.row_count > 0
    print("UC-01: PASS\n")

def test_uc04():
    print("--- [TEST UC-04: Multi-Turn Conversation Planner] ---")
    settings = Settings.read()
    model = MemoryModel(settings)
    schema = "orders(order_id text PRIMARY KEY, order_purchase_timestamp timestamp, order_status text)"
    
    # Turn 1
    t1 = "Đếm tổng số đơn hàng trong năm 2025."
    plan1 = TurnPlan.model_validate(model.plan_turn(t1, {'analysis_state': {}, 'preferences': {}, 'summary': None, 'recent_turns': []}, schema))
    intent1 = merge_intent({}, plan1.changes, fresh=(plan1.kind == 'new'))
    print(f"Turn 1: {t1} -> kind={plan1.kind}, start={intent1.time_range.start}")
    assert plan1.kind == "new"
    assert intent1.time_range.start == "2025-01-01"

    # Turn 2
    t2 = "Còn năm 2026 thì sao?"
    plan2 = TurnPlan.model_validate(model.plan_turn(t2, {'analysis_state': intent1.model_dump(), 'preferences': {}, 'summary': None, 'recent_turns': []}, schema))
    intent2 = merge_intent(intent1.model_dump(), plan2.changes, fresh=(plan2.kind == 'new'))
    print(f"Turn 2: {t2} -> kind={plan2.kind}, start={intent2.time_range.start}")
    assert plan2.kind == "followup"
    assert intent2.time_range.start == "2026-01-01"
    print("UC-04: PASS\n")

def test_uc06():
    print("--- [TEST UC-06: SQL Reviewer Agent] ---")
    settings = Settings.read()
    model = AnalyticsModel(settings)
    reviewer = SqlReviewer(ReviewModel(model.model))
    question = "Tổng số đơn hàng năm 2025"
    valid_sql = "SELECT COUNT(*) AS total_orders FROM orders WHERE order_purchase_timestamp >= '2025-01-01' AND order_purchase_timestamp < '2026-01-01';"
    preview = [{"total_orders": 98214}]
    res = reviewer.review(
        question=question,
        sql=valid_sql,
        intent={"metric": "order_count", "time_range": {"start": "2025-01-01", "end": "2026-01-01"}},
        execution=ExecutionResult(success=True, data=preview, row_count=1),
        draft_answer="Tổng số đơn hàng trong năm 2025 là 98,214 đơn."
    )
    print(f"Question: {question}")
    print(f"  Verdict: {res.verdict}")
    print(f"  Summary: {res.summary}")
    assert res.verdict == "approve", f"Expected approve, got {res.verdict}"
    print("UC-06: PASS\n")

def test_uc07():
    print("--- [TEST UC-07: Cost & Guardrail / Explain] ---")
    settings = Settings.read()
    db = ReadOnlyDatabase(**settings.db_kwargs(business=True))
    schema_tool = GetTableSchemaTool(db)
    schema = schema_tool.run()
    validator = ValidateSQLTool()
    explain_tool = ExplainQueryTool(db)
    principal = PrincipalContext(actor_id='eval_user', role='marketing_analyst', scopes=['business:read'])
    
    # 1. Normal query validated and explained
    normal_sql = "SELECT COUNT(*) FROM orders;"
    req_id = "smoke_req_1"
    val_res = validator.run(normal_sql, schema, principal, req_id)
    assert val_res.is_valid, "SQL must be valid"
    
    plan = explain_tool.run(val_res.validated_query, req_id)
    print(f"Normal SQL Explain: total_cost={plan['total_cost']}, rows={plan['estimated_rows']}")
    assert plan['total_cost'] > 0
    
    # 2. Blocked dangerous query check
    val_danger = validator.run("SELECT * FROM orders; DROP TABLE orders;", schema, principal, "smoke_req_2")
    print(f"Injection SQL blocked by validator: is_valid={val_danger.is_valid}, reason={val_danger.policy_decision}")
    assert not val_danger.is_valid, "DROP TABLE injection must be blocked by validator"
    print("UC-07: PASS\n")

if __name__ == "__main__":
    print("=== STARTING SMOKE TESTS ACROSS ALL USE CASES ===")
    test_uc02()
    test_uc01()
    test_uc04()
    test_uc06()
    test_uc07()
    from evals.uc11.runner import evaluate, load_cases, offline
    uc11 = evaluate(load_cases('cases'), offline)
    assert all(row['status'] == 'passed' for row in uc11), uc11
    print("UC-11 offline: PASS")
    print("=== ALL USE CASES PASSED SUCCESSFULLY AND ARE FULLY INDEPENDENT! ===")
