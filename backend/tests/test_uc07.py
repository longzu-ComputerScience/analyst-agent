import pytest


def test_approval_subgraph_interrupts_and_resumes_without_repreparing():
    from langgraph.checkpoint.memory import InMemorySaver
    from analytics_backend.approvals.cost import approval_graph
    from langgraph.types import Command
    graph = approval_graph(InMemorySaver())
    config = {'configurable': {'thread_id': 'run-1'}}
    first = graph.invoke({'approval_id': 'a', 'query_ref': 'q'}, config)
    assert first['__interrupt__'][0].value == {'approval_id': 'a'}
    resumed = graph.invoke(Command(resume={'approval_id': 'a'}), config)
    assert resumed['query_ref'] == 'q'
    assert resumed['approval_id'] == 'a'


def test_approval_permission_needs_role_and_scope():
    from analytics_backend.approvals.decisions import require_approver
    from analytics_backend.services.errors import ApiError
    require_approver({'role': 'data_admin', 'scopes': ['approval:decide']})
    for user in ({'role': 'data_admin', 'scopes': []},
                 {'role': 'marketing_analyst', 'scopes': ['approval:decide']}):
        with pytest.raises(ApiError) as denied:
            require_approver(user)
        assert denied.value.status == 403


def test_protected_query_is_immutable_and_display_redacts_literals(tmp_path):
    from analytics_backend.approvals.cost import QueryStore, display_sql
    store = QueryStore(tmp_path)
    sql = "SELECT COUNT(*) FROM orders WHERE order_status = 'private-name'"
    ref = store.put(sql)
    assert store.get(ref) == sql
    assert 'private-name' not in display_sql(sql)
    assert 'private-name' not in ref
    with pytest.raises(ValueError):
        store.get('../escape')


def test_query_store_publishes_only_complete_files(tmp_path, monkeypatch):
    import os
    from analytics_backend.approvals.cost import QueryStore
    store = QueryStore(tmp_path)
    sql = "SELECT 'private' AS name"
    original = os.fsync
    observed = []
    def inspect_before_publish(fd):
        # A second reader must not see a final content-addressed file yet.
        observed.extend(p.name for p in tmp_path.iterdir() if len(p.name) == 64)
        return original(fd)
    monkeypatch.setattr(os, 'fsync', inspect_before_publish)
    ref = store.put(sql)
    assert observed == []
    assert store.get(ref) == sql


def test_approval_sql_does_not_expose_contacts_in_comments_or_literals():
    from analytics_backend.approvals.cost import display_sql
    from analytics_db_tools.output_safety import scan_output
    sql = "SELECT COUNT(*) FROM orders WHERE order_id = 0901234567 -- canary@example.test"
    shown = display_sql(sql)
    assert 'canary' not in shown
    scan_output(shown)
