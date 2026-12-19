import hashlib
import hmac
import secrets
from typing import Any
from pydantic import BaseModel, ConfigDict, Field, computed_field

_SIGNING_KEY = secrets.token_bytes(32)


class PrincipalContext(BaseModel):
    actor_id: str
    role: str
    scopes: list[str] = Field(default_factory=list)
    assigned_region: str | None = None


class ColumnInfo(BaseModel):
    name: str
    data_type: str
    postgres_type: str = ''
    nullable: bool = True
    default: str | None = None
    ordinal_position: int = 0
    comment: str | None = None
    sensitivity: str | None = None
    policy_tags: list[str] = Field(default_factory=list)


class ForeignKeyInfo(BaseModel):
    constraint_name: str
    columns: list[str]
    references_schema: str
    references_table: str
    references_columns: list[str]


class TableInfo(BaseModel):
    table_name: str
    comment: str | None = None
    columns: list[ColumnInfo]
    primary_key: list[str] = Field(default_factory=list)
    foreign_keys: list[ForeignKeyInfo] = Field(default_factory=list)
    value_catalog: list[dict[str, str]] = Field(default_factory=list)
    value_catalog_complete: bool = False


class SchemaInfo(BaseModel):
    schema_name: str = Field(default='public', alias='schema')
    model_config = ConfigDict(populate_by_name=True)
    tables: list[TableInfo]

    @computed_field
    @property
    def table_count(self) -> int:
        return len(self.tables)


class ValidationIssue(BaseModel):
    code: str
    message: str
    severity: str = 'error'


class ValidatedQuery(BaseModel):
    model_config = ConfigDict(frozen=True)
    sql: str
    request_id: str
    fingerprint: str
    signature: str
    max_rows: int = 1000
    fetch_limit: int = 1001
    source_sql: str | None = Field(default=None, exclude=True, repr=False)

    @classmethod
    def issue(cls, sql, request_id, max_rows=1000, fetch_limit=1001, *, source_sql=None):
        fingerprint = hashlib.sha256(sql.encode()).hexdigest()
        source_hash = hashlib.sha256(source_sql.encode()).hexdigest() if source_sql is not None else ''
        payload = f'{request_id}:{fingerprint}:{max_rows}:{fetch_limit}:{source_hash}'
        signature = hmac.new(_SIGNING_KEY, payload.encode(), hashlib.sha256).hexdigest()
        return cls(sql=sql, request_id=request_id, fingerprint=fingerprint,
                   source_sql=source_sql, signature=signature, max_rows=max_rows, fetch_limit=fetch_limit)

    def verify(self, request_id):
        expected = self.issue(self.sql, request_id, self.max_rows, self.fetch_limit, source_sql=self.source_sql)
        return (self.request_id == request_id and self.fingerprint == expected.fingerprint
                and hmac.compare_digest(self.signature, expected.signature))


class CostAuthorization(BaseModel):
    model_config = ConfigDict(frozen=True)
    query_signature: str
    signature: str
    preview: bool = False

    @classmethod
    def issue(cls, query, preview=False):
        signature = hmac.new(_SIGNING_KEY, f'cost:{query.signature}:{preview}'.encode(), hashlib.sha256).hexdigest()
        return cls(query_signature=query.signature, signature=signature, preview=preview)

    def verify(self, query):
        return self.query_signature == query.signature and hmac.compare_digest(
            self.signature, self.issue(query, self.preview).signature)


class ValidationResult(BaseModel):
    is_valid: bool = False
    normalized_sql: str | None = None
    tables: list[str] = Field(default_factory=list)
    columns: list[dict] = Field(default_factory=list)
    statement_type: str = 'SELECT'
    policy_decision: str = 'allow'
    policy_reason_code: str | None = None
    denied_columns: list[str] = Field(default_factory=list)
    masked_columns: list[str] = Field(default_factory=list)
    row_scope_enforced: bool = False
    errors: list[ValidationIssue] = Field(default_factory=list)
    warnings: list[ValidationIssue] = Field(default_factory=list)
    validated_query: ValidatedQuery | None = Field(default=None, exclude=True)


class ExecutionResult(BaseModel):
    success: bool = False
    approved_preview: bool = Field(default=False, exclude=True)
    data: list[dict[str, Any]] = Field(default_factory=list)
    columns: list[dict[str, str]] = Field(default_factory=list)
    row_count: int = 0
    execution_time_ms: float = 0
    truncated: bool = False
    masked_columns: list[str] = Field(default_factory=list)
    error_code: str | None = None
    error_message: str | None = None


class ToolError(Exception):
    def __init__(self, code, message='Không thể xử lý công cụ dữ liệu.'):
        self.code = code
        super().__init__(message)
