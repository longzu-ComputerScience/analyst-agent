from datetime import date, datetime
from decimal import Decimal
from time import perf_counter
import threading
import psycopg
from .contracts import ExecutionResult, ValidatedQuery, CostAuthorization, ToolError
from .explain_tool import ExplainQueryTool, cost_action, cost_limits
from .output_safety import scan_output


REVIEW_PROBE_TIMEOUT = '750ms'
REVIEW_PROBE_COST = 1000
REVIEW_PROBE_SCAN_ROWS = 10000


def json_value(value):
    if isinstance(value, Decimal):
        return int(value) if value == value.to_integral_value() else float(value)
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    if isinstance(value, dict):
        return {k: json_value(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [json_value(v) for v in value]
    return value


class ExecuteSQLTool:
    def __init__(self, database, cost_settings=None):
        self.database = database
        self.cost_threshold, self.scan_threshold = cost_limits(cost_settings)
        self._active = None
        self._lock = threading.Lock()

    def cancel(self):
        with self._lock:
            if self._active is not None:
                self._active.cancel()

    def explain(self, validated_query, request_id):
        """Cost estimate for a validated query.

        The default reads this executor's own database. An adapter that runs the
        query elsewhere (the MCP client adapter, for instance) overrides this so
        the estimate comes from the same place the query will run, letting the
        caller stay unaware of the transport.
        """
        return ExplainQueryTool(self.database).run(validated_query, request_id)

    def run_review_probe(self, validated_query, request_id, masked_columns=None):
        return self.run(validated_query, request_id, masked_columns=masked_columns, review_probe=True)

    def run(self, validated_query, request_id, masked_columns=None, authorization=None, *, review_probe=False):
        if not isinstance(validated_query, ValidatedQuery) or not validated_query.verify(request_id):
            return ExecutionResult(error_code='PERMISSION_DENIED', error_message='Truy vấn chưa được xác thực.')
        start = perf_counter()
        try:
            if review_probe:
                if authorization is not None or validated_query.max_rows != 1:
                    return ExecutionResult(error_code='PERMISSION_DENIED')
                estimate = ExplainQueryTool(self.database).run(
                    validated_query, request_id, statement_timeout=REVIEW_PROBE_TIMEOUT)
                action = cost_action(estimate, min(self.cost_threshold, REVIEW_PROBE_COST),
                                     min(self.scan_threshold, REVIEW_PROBE_SCAN_ROWS))
                if action != 'allow':
                    return ExecutionResult(error_code='CARTESIAN_JOIN_BLOCKED' if action == 'block' else 'APPROVAL_REQUIRED')
            elif authorization is not None:
                if not isinstance(authorization, CostAuthorization) or not authorization.verify(validated_query):
                    return ExecutionResult(error_code='PERMISSION_DENIED')
            else:
                estimate = self.explain(validated_query, request_id)
                action = cost_action(estimate, self.cost_threshold, self.scan_threshold)
                if action != 'allow':
                    return ExecutionResult(error_code='CARTESIAN_JOIN_BLOCKED' if action == 'block' else 'APPROVAL_REQUIRED')
            with self.database.connect() as conn:
                with self._lock:
                    self._active = conn
                if review_probe:
                    conn.execute("SELECT set_config('statement_timeout', %s, true)", (REVIEW_PROBE_TIMEOUT,))
                cursor = conn.execute(validated_query.sql)
                names = [d.name for d in cursor.description]
                if len(set(names)) != len(names):
                    return ExecutionResult(error_code='QUERY_ERROR', error_message='Tên cột kết quả bị trùng.')
                rows = cursor.fetchmany(validated_query.max_rows + 1)
                data = json_value(rows[:validated_query.max_rows])
                try:
                    scan_output(data)
                except ValueError:
                    return ExecutionResult(error_code='PII_OUTPUT_BLOCKED', error_message='Kết quả chứa dữ liệu liên hệ chưa được phép.')
                return ExecutionResult(success=True, data=data,
                    columns=[{'name': d.name, 'type': str(d.type_code)} for d in cursor.description],
                    row_count=min(len(rows), validated_query.max_rows),
                    truncated=len(rows) > validated_query.max_rows or bool(authorization and authorization.preview),
                    execution_time_ms=(perf_counter()-start)*1000, masked_columns=masked_columns or [])
        except ToolError as exc:
            return ExecutionResult(error_code=exc.code)
        except psycopg.Error as exc:
            code = 'QUERY_TIMEOUT' if exc.sqlstate == '57014' else 'PERMISSION_DENIED' if exc.sqlstate == '42501' else 'DB_CONNECTION_ERROR' if isinstance(exc, psycopg.OperationalError) else 'QUERY_ERROR'
            return ExecutionResult(error_code=code, error_message='Không thể thực thi truy vấn an toàn.', execution_time_ms=(perf_counter()-start)*1000)
        finally:
            with self._lock:
                self._active = None
