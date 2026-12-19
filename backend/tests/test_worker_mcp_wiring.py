"""The worker must hand the run id to the MCP executor (UC-09 Phase 3).

Without it the server cannot find the approvals row for the run, so a query a
human already approved is gated again and the user is asked twice. That is what
shipped before this test existed.
"""
import inspect

import pytest

from analytics_backend.worker import Worker, _accepted_arity


class FakeSettings:
    uc02_enabled = False
    mcp_executor_enabled = True
    mcp_session_timeout = 5.0

    def __init__(self):
        self.values = {}

    def get(self, key, default=None):
        return self.values.get(key, default)

    def required(self, key):
        # Only reached by AnalyticsModel; a stub key is enough because these tests
        # never call the model.
        return self.values.get(key, f'stub-{key}')

    def db_kwargs(self, business=False):
        raise AssertionError('a business connection must not be opened on the MCP path')


class FakeSession:
    def call(self, name, arguments):
        raise AssertionError('no call expected in these tests')

    def __exit__(self, *args):
        return False


@pytest.fixture
def worker():
    return Worker(db=None, settings=FakeSettings())


def test_mcp_executor_receives_the_run_id(worker):
    agent = worker._agent(session=FakeSession(), run_id='run-42')
    assert agent.executor._run_id == 'run-42'


def test_mcp_path_does_not_touch_a_direct_connection(worker):
    # FakeSettings.db_kwargs raises, so this passing proves the direct
    # ExecuteSQLTool was not constructed on the MCP path.
    agent = worker._agent(session=FakeSession(), run_id='run-42')
    assert type(agent.executor).__name__ == 'McpExecutorTool'
    assert type(agent.schema_tool).__name__ == 'McpSchemaTool'


def test_custom_factory_with_no_arguments_still_works(worker):
    called = []

    def factory():
        called.append('no-args')
        return 'agent'

    worker.agent_factory = factory
    assert worker._make_agent(FakeSession(), 'run-1') == 'agent'
    assert called == ['no-args']


def test_custom_factory_with_session_only_still_works(worker):
    worker.agent_factory = lambda session: ('agent', session)
    result = worker._make_agent(FakeSession(), 'run-1')
    assert result[0] == 'agent'


def test_custom_factory_with_both_arguments_wins(worker):
    worker.agent_factory = lambda session, run_id: ('agent', run_id)
    assert worker._make_agent(FakeSession(), 'run-9')[1] == 'run-9'


def test_arity_detection():
    assert _accepted_arity(lambda: None) == 0
    assert _accepted_arity(lambda a: None) == 1
    assert _accepted_arity(lambda a, b: None) == 2
    assert _accepted_arity(lambda *a: None) == 99
    assert _accepted_arity(lambda a, b=1: None) == 2


def test_make_agent_does_not_swallow_a_type_error_from_the_factory(worker):
    # Catching TypeError blindly would run the factory twice and hide the bug.
    def broken(session):
        raise TypeError('a real bug inside the factory')

    worker.agent_factory = broken
    with pytest.raises(TypeError, match='a real bug'):
        worker._make_agent(FakeSession(), 'run-1')
