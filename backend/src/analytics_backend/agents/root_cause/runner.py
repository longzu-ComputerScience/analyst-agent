"""Runs one UC-05 query under the same gates as UC-01: validator (UC-08), cost/approval (UC-07)."""
import time
from dataclasses import dataclass, field
from analytics_db_tools.contracts import ToolError

RETRYABLE = {'QUERY_TIMEOUT', 'DB_CONNECTION_ERROR', 'QUERY_ERROR'}
SAFE_MESSAGES = {
    'QUERY_TIMEOUT': 'Truy vấn vượt thời gian cho phép.',
    'DB_CONNECTION_ERROR': 'Không kết nối được cơ sở dữ liệu.',
    'QUERY_ERROR': 'Không thể thực thi truy vấn an toàn.',
    'QUERY_LIMIT': 'Đã dùng hết số truy vấn cho phép của phân tích.',
    'QUERY_REJECTED': 'Quản trị viên đã từ chối truy vấn.',
    'PERMISSION_DENIED': 'Truy vấn nằm ngoài quyền của tài khoản.',
}


@dataclass
class QueryOutcome:
    success: bool
    rows: list = field(default_factory=list)
    error_code: str | None = None
    attempts: int = 0
    sql: str | None = None
    fingerprint: str | None = None
    elapsed_ms: float = 0   # database execution time summed over attempts (excludes approval waits)

    @property
    def error_safe(self):
        return SAFE_MESSAGES.get(self.error_code, 'Truy vấn không hợp lệ theo chính sách dữ liệu.') if self.error_code else None


class StepQueryRunner:
    def __init__(self, validator, executor, schema, principal, request_id, *, approvals=None,
                 max_retries=2, backoff=(0.5, 1.0), sleep=time.sleep):
        self.validator, self.executor, self.schema = validator, executor, schema
        self.principal, self.request_id, self.approvals = principal, request_id, approvals
        self.max_retries, self.backoff, self.sleep = max_retries, backoff, sleep

    def _execute(self, query, validation, sql):
        result = self.executor.run(query, self.request_id, masked_columns=validation.masked_columns)
        if result.error_code == 'APPROVAL_REQUIRED' and self.approvals is not None:
            # UC-07: either pauses the run (ApprovalPaused propagates) or returns an authorization.
            estimate = self.executor.explain(query, self.request_id)
            authorization = self.approvals.authorize(query, self.request_id, self.principal, estimate, sql)
            result = self.executor.run(query, self.request_id, masked_columns=validation.masked_columns,
                                       authorization=authorization)
            self.approvals.completed(self.request_id, query, result)
        return result

    def run(self, sql, take_budget) -> QueryOutcome:
        validation = self.validator.run(sql, self.schema, self.principal, self.request_id)
        if not validation.is_valid:
            # Policy and syntax denials are hard stops: retrying cannot change them.
            code = validation.errors[0].code if validation.errors else 'VALIDATION_FAILED'
            return QueryOutcome(False, error_code=code)
        query = validation.validated_query
        outcome = QueryOutcome(False, sql=query.sql, fingerprint=query.fingerprint)
        for attempt in range(self.max_retries + 1):
            if not take_budget():
                outcome.error_code = outcome.error_code or 'QUERY_LIMIT'
                return outcome
            outcome.attempts = attempt + 1
            try:
                result = self._execute(query, validation, sql)
            except ToolError as exc:
                outcome.error_code = exc.code
                return outcome
            outcome.elapsed_ms += float(getattr(result, 'execution_time_ms', 0) or 0)
            if result.success:
                outcome.success, outcome.rows, outcome.error_code = True, result.data, None
                return outcome
            outcome.error_code = result.error_code or 'QUERY_ERROR'
            if outcome.error_code not in RETRYABLE:
                return outcome
            if attempt < self.max_retries:
                self.sleep(self.backoff[min(attempt, len(self.backoff) - 1)])
        return outcome
