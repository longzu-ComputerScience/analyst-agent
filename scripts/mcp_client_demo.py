"""Independent MCP client for the db-tools server (UC-09).

Runs the server as a separate process over stdio, the way a real MCP client does,
then discovers tools and calls each one. This is the demonstration that the
server is reachable without importing its Python package.

Usage:
    python scripts/mcp_client_demo.py
    python scripts/mcp_client_demo.py --sql "SELECT region_name FROM regions LIMIT 3"

Exit code is non-zero if discovery or a required call fails.
"""
import argparse
import asyncio
import json
import os
import shutil
import sys
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

ROOT = Path(__file__).resolve().parents[1]


def server_command():
    """Prefer the installed console script; fall back to the module entry point."""
    launcher = ROOT / '_local' / 'venv' / ('Scripts' if os.name == 'nt' else 'bin')
    for name in ('analytics-db-tools.exe', 'analytics-db-tools'):
        candidate = launcher / name
        if candidate.exists():
            return str(candidate), []
    python = sys.executable or shutil.which('python')
    return python, ['-m', 'analytics_db_tools.mcp_server']


def show(label, result):
    content = result.content[0].text if result.content else ''
    flag = 'error' if getattr(result, 'isError', False) else 'ok'
    print(f'\n[{flag}] {label}')
    print(content[:400])


async def run(sql, describe):
    command, args = server_command()
    params = StdioServerParameters(command=command, args=args, env=dict(os.environ))

    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()

            tools = await session.list_tools()
            names = [tool.name for tool in tools.tools]
            print('discovered tools:', names)

            resources = await session.list_resources()
            print('discovered resources:', [str(item.uri) for item in resources.resources])

            listing = await session.call_tool('list_tables', {})
            show('list_tables', listing)

            table = describe or 'orders'
            described = await session.call_tool('describe_table', {'table_name': table})
            show(f'describe_table({table})', described)
            ok = ({'list_tables', 'describe_table', 'run_query'}.issubset(names)
                  and not getattr(listing, 'isError', False)
                  and not getattr(described, 'isError', False))

            if sql:
                executed = await session.call_tool('run_query', {'sql': sql, 'max_rows': 5})
                show('run_query', executed)
                ok = ok and not getattr(executed, 'isError', False)

            return ok


def main():
    parser = argparse.ArgumentParser(description='Call the db-tools MCP server as an external client.')
    parser.add_argument('--sql', help='SQL for run_query; omit to skip the query call')
    parser.add_argument('--table', help='table for describe_table (default orders)')
    options = parser.parse_args()

    ok = asyncio.run(run(options.sql, options.table))
    return 0 if ok else 1


if __name__ == '__main__':
    sys.exit(main())
