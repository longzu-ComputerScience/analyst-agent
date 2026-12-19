"""Server-side configuration for the db-tools MCP server (UC-09).

Reads connection settings from the environment and .env. db-tools stays
independent of the backend package, so its settings are defined here rather
than imported from analytics_backend.config.
"""
import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import dotenv_values

ROOT = Path(os.environ.get('PROJECT_ROOT', Path(__file__).resolve().parents[3]))

MISSING_SETTING = 'Thiếu cấu hình'


@dataclass
class McpSettings:
    values: dict = field(repr=False)

    @classmethod
    def read(cls):
        values = {key: value for key, value in dotenv_values(ROOT / '.env', interpolate=False).items()}
        values.update(os.environ)
        return cls(values)

    def get(self, key, default=None):
        return self.values.get(key) or default

    def required(self, key):
        value = self.get(key)
        if not value:
            raise ValueError(f'{MISSING_SETTING} {key}')
        return value

    def _host_port(self):
        return dict(host=self.get('POSTGRES_HOST', '127.0.0.1'),
                    port=int(self.get('POSTGRES_PORT', 5432)))

    def business_kwargs(self):
        """Read-only business data: role mcp_reader on vietket_analytics."""
        return dict(**self._host_port(), user='mcp_reader',
                    password=self.required('MCP_READER_PASSWORD'), dbname='vietket_analytics')

    def app_kwargs(self):
        """App-side identity and audit: role mcp_app_access on analytics_app."""
        return dict(**self._host_port(), user='mcp_app_access',
                    password=self.required('MCP_APP_ACCESS_PASSWORD'),
                    dbname=self.get('MCP_APP_DB_NAME', 'analytics_app'))

    @property
    def demo_user_id(self):
        return self.required('MCP_DEMO_USER_ID')
