"""MCP session management for the backend (UC-09 Phase 3).

The db-tools server runs as a child process over stdio. Each session is spawned
for one run and carries that run's demo user in MCP_DEMO_USER_ID, so the server
resolves the caller server-side and no tool argument ever names a principal.

Spawning per run costs about a second and a half of interpreter startup. That is
accepted deliberately: a shared session would have to carry the caller on every
call, which the contract forbids.
"""
import asyncio
import os
import sys
import threading
from concurrent.futures import Future, TimeoutError as CallTimeout
from contextlib import asynccontextmanager
from datetime import timedelta

from time import perf_counter
from analytics_db_tools.output_safety import safe_trace
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

ROOT = os.environ.get('PROJECT_ROOT') or os.path.dirname(os.path.dirname(
    os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))


def server_parameters(demo_user_id, project_root=None, run_id=None, *, server_env=None):
    """Parameters for a child server acting as one demo user."""
    if not demo_user_id:
        raise ValueError('demo_user_id is required to start the MCP server')
    return StdioServerParameters(
        command=sys.executable,
        args=['-m', 'analytics_db_tools.mcp_server'],
        env={**os.environ, **(server_env or {}), 'MCP_DEMO_USER_ID': str(demo_user_id),
             'MCP_RUN_ID': str(run_id) if run_id else '', 'PROJECT_ROOT': project_root or ROOT},
    )


@asynccontextmanager
async def open_session(demo_user_id, project_root=None, run_id=None, *, server_env=None):
    """Spawn the server and yield an initialised ClientSession."""
    params = server_parameters(demo_user_id, project_root, run_id, server_env=server_env)
    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            yield session


class SyncSession:
    """Drives an async MCP session from synchronous code.

    The agent graph is synchronous, the MCP client is async, and anyio cancel
    scopes must be entered and exited by the same task. A single background task
    therefore owns the session for its whole life: it opens the server, serves
    tool calls posted on a queue, and closes when the queue receives None. The
    caller thread submits to that queue, so every MCP operation stays in one task.
    """

    def __init__(self, demo_user_id, project_root=None, timeout=60.0, run_id=None, *, server_env=None):
        self._run_id = run_id
        self._demo_user_id = demo_user_id
        self._project_root = project_root
        self._server_env = server_env
        self._timeout = timeout
        self._loop = asyncio.new_event_loop()
        self._thread = threading.Thread(target=self._loop.run_forever, daemon=True,
                                        name='mcp-session')
        self._ready = threading.Event()
        self._calls = None

    def __enter__(self):
        self._thread.start()
        self._done = asyncio.run_coroutine_threadsafe(self._serve(), self._loop)
        if not self._ready.wait(self._timeout):
            self.__exit__(None, None, None)
            raise TimeoutError('MCP server did not start')
        return self

    def __exit__(self, *args):
        if self._calls is not None:
            self._loop.call_soon_threadsafe(self._calls.put_nowait, None)
        try:
            self._done.result(timeout=self._timeout)
        except Exception:
            pass
        finally:
            self._loop.call_soon_threadsafe(self._loop.stop)
            self._thread.join(timeout=self._timeout)

    async def _serve(self):
        self._calls = asyncio.Queue()
        try:
            async with open_session(self._demo_user_id, self._project_root, self._run_id,
                                    server_env=self._server_env) as session:
                self._ready.set()
                while True:
                    item = await self._calls.get()
                    if item is None:
                        return
                    name, arguments, future, timeout = item
                    if future.set_running_or_notify_cancel() is False:
                        continue
                    try:
                        options = {'read_timeout_seconds': timedelta(seconds=timeout)} if timeout else {}
                        future.set_result(await session.call_tool(name, arguments, **options))
                    except Exception as exc:
                        future.set_exception(exc)
        finally:
            self._ready.set()

    def call(self, name, arguments, *, timeout=None):
        """Call a tool on the session task and wait for its result."""
        started = perf_counter()
        failed = True
        try:
            if self._calls is None:
                raise RuntimeError('session is not open')
            if timeout is not None:
                timeout = min(self._timeout, timeout)
            future = Future()
            self._loop.call_soon_threadsafe(self._calls.put_nowait, (name, arguments, future, timeout))
            try:
                result = future.result(timeout=self._timeout if timeout is None else timeout)
            except CallTimeout:
                if timeout is not None:
                    future.cancel()  # A timed-out probe still in the queue can be skipped.
                raise
            failed = bool(getattr(result, 'isError', False))
            return result
        finally:
            safe_trace(stage='mcp.tool_call', tool=name, run_id=str(self._run_id) if self._run_id else None,
                       duration_ms=round((perf_counter()-started)*1000, 3),
                       error_code='QUERY_ERROR' if failed else None)
