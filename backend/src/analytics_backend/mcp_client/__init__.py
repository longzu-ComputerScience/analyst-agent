"""MCP client adapters for the backend (UC-09 Phase 3).

These expose the db-tools server to the agent through the same tool interfaces
it already uses, so the graph and its tests stay unchanged while the transport
becomes MCP.
"""
from .executor_adapter import McpExecutorTool
from .schema_adapter import McpSchemaTool
from .session import SyncSession, open_session, server_parameters

__all__ = ['McpExecutorTool', 'McpSchemaTool', 'SyncSession', 'open_session',
           'server_parameters']
