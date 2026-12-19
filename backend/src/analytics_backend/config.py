from dataclasses import dataclass, field
from pathlib import Path
import os
from dotenv import dotenv_values

ROOT = Path(os.environ.get('PROJECT_ROOT', Path(__file__).resolve().parents[3]))


@dataclass
class Settings:
    values: dict = field(repr=False)

    @classmethod
    def read(cls):
        values = dict(dotenv_values(ROOT / '.env', interpolate=False))
        values.update(os.environ)
        return cls(values)

    def get(self, key, default=None):
        return self.values.get(key) or default

    def is_enabled(self, key, default=False) -> bool:
        val = self.get(key)
        if val is None:
            return default
        return str(val).strip().lower() in ('true', '1', 'yes', 'on')

    def required(self, key):
        if not self.get(key):
            raise ValueError(f'Thiếu cấu hình {key}')
        return self.get(key)

    @property
    def uc02_enabled(self) -> bool:
        return self.is_enabled('UC02_ENABLED', False)

    @property
    def mcp_executor_enabled(self) -> bool:
        """Route schema and execution through the MCP server instead of direct calls."""
        return self.is_enabled('MCP_EXECUTOR_ENABLED', False)

    @property
    def mcp_session_timeout(self) -> float:
        return float(self.get('MCP_SESSION_TIMEOUT', '60'))

    @property
    def uc02_sql_context_enabled(self) -> bool:
        # Tự động bật theo uc02_enabled khi không được chỉ định riêng
        return self.uc02_enabled and self.is_enabled('UC02_SQL_CONTEXT_ENABLED', default=True)

    @property
    def uc02_indexer_enabled(self) -> bool:
        # Tự động bật theo uc02_enabled khi không được chỉ định riêng
        return self.uc02_enabled and self.is_enabled('UC02_INDEXER_ENABLED', default=True)

    @property
    def uc02_request_timeout_seconds(self) -> int:
        try:
            return max(1, int(self.get('UC02_REQUEST_TIMEOUT_SECONDS', 15)))
        except (ValueError, TypeError):
            return 15

    @property
    def uc02_max_concurrency(self) -> int:
        try:
            return max(1, int(self.get('UC02_MAX_CONCURRENCY', 1)))
        except (ValueError, TypeError):
            return 1

    def db_kwargs(self, business=False):
        role, secret = ('mcp_reader', 'MCP_READER_PASSWORD') if business else ('app_runtime', 'APP_RUNTIME_PASSWORD')
        return dict(host=self.get('POSTGRES_HOST', '127.0.0.1'), port=int(self.get('POSTGRES_PORT', 5432)),
                    user=role, password=self.required(secret), dbname='vietket_analytics' if business else 'analytics_app')

    def rag_db_kwargs(self, *, writer=False):
        return dict(host=self.get('POSTGRES_HOST', '127.0.0.1'), port=int(self.get('POSTGRES_PORT', 5432)),
                    user='rag_writer' if writer else 'rag_reader',
                    password=self.required('RAG_WRITER_PASSWORD' if writer else 'RAG_READER_PASSWORD'),
                    dbname='analytics_rag')

    @property
    def embedding_model_id(self):
        return self.get('EMBEDDING_MODEL') or self.get('AGENT_EMBEDDING_MODEL', 'text-embedding-3-small')

    @property
    def embedding_dimensions(self) -> int:
        configured = self.get('EMBEDDING_DIMENSIONS') or self.get('AGENT_EMBEDDING_DIMENSIONS')
        if configured:
            return int(configured)
        model = self.embedding_model_id.lower()
        if 'text-embedding-004' in model or 'gemini' in model:
            return 768
        return 1536

    def embedding_api_keys(self) -> list[str]:
        raw = self.get('EMBEDDING_API_KEY') or self.get('AGENT_EMBEDDING_API_KEY') or self.get('AGENT_API_KEY') or ''
        keys = [k.strip() for k in raw.split(',') if k.strip()]
        return keys

    def embedding_kwargs(self, *, require_api_key=True):
        dimensions = self.embedding_dimensions
        if dimensions not in (768, 1536):
            raise ValueError(f'UC-02 pgvector schema supports 768 (Gemini) or 1536 (OpenAI) dimensions; got {dimensions}.')
        keys = self.embedding_api_keys()
        primary_key = keys[0] if keys else (self.required('AGENT_API_KEY') if require_api_key else None)
        return dict(
            api_key=primary_key,
            model=self.embedding_model_id,
            base_url=self.get('EMBEDDING_ENDPOINT') or self.get('AGENT_EMBEDDING_ENDPOINT') or self.get('AGENT_ENDPOINT'),
            dimensions=dimensions,
            check_embedding_ctx_length=False,
        )

    @property
    def cors_origins(self):
        return self.get('CORS_ORIGINS', 'http://127.0.0.1:5173,http://localhost:5173').split(',')
