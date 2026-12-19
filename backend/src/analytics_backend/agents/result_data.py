"""Safe result-table payloads for model calls."""
import json

from analytics_db_tools.output_safety import CONTACT, UUID_TOKEN, scan_output
from sqlglot import exp, parse_one
from sqlglot.errors import ParseError


MAX_MODEL_PAYLOAD_BYTES = 64 * 1024
ALWAYS_RESTRICTED_FIELDS = {
    "customer_name", "customer_phone", "customer_email", "customer_address",
    "employee_name", "employee_phone", "employee_email", "salary",
}
AGGREGABLE_ID_FIELDS = {"customer_id", "customer_unique_id", "employee_id"}
RESTRICTED_FIELDS = ALWAYS_RESTRICTED_FIELDS | AGGREGABLE_ID_FIELDS


def _column_only_inside_count(column: exp.Column) -> bool:
    parent = column.parent
    while parent is not None:
        if isinstance(parent, exp.Count):
            return True
        if isinstance(parent, (exp.Select, exp.Where, exp.Group, exp.Order)):
            return False
        parent = parent.parent
    return False


class UnsafeResultPayload(ValueError):
    def __init__(self, reason):
        self.reason = reason
        super().__init__(reason)


def model_result_table(execution, sql):
    if execution.masked_columns:
        raise UnsafeResultPayload("masked")
    if not sql:
        raise UnsafeResultPayload("sql_unavailable")
    try:
        tree = parse_one(sql, read="postgres")
    except ParseError as exc:
        raise UnsafeResultPayload("sql_unavailable") from exc
    for column in tree.find_all(exp.Column):
        col_name = column.name.casefold()
        if col_name in ALWAYS_RESTRICTED_FIELDS:
            raise UnsafeResultPayload("restricted_field")
        if col_name in AGGREGABLE_ID_FIELDS and not _column_only_inside_count(column):
            raise UnsafeResultPayload("restricted_field")
    if execution.data and any(
        str(column).casefold() in RESTRICTED_FIELDS for column in execution.data[0]
    ):
        raise UnsafeResultPayload("restricted_field")
    try:
        serialized = json.dumps(execution.data, ensure_ascii=False, default=str)
    except (TypeError, ValueError) as exc:
        raise UnsafeResultPayload("serialization") from exc
    if CONTACT.search(serialized) or UUID_TOKEN.search(serialized):
        raise UnsafeResultPayload("sensitive")
    try:
        scan_output(execution.data)
    except ValueError as exc:
        raise UnsafeResultPayload("sensitive") from exc
    if len(serialized.encode("utf-8")) > MAX_MODEL_PAYLOAD_BYTES:
        raise UnsafeResultPayload("too_large")
    return json.loads(serialized)


def validate_model_payload(payload):
    try:
        serialized = json.dumps(payload, ensure_ascii=False, default=str)
    except (TypeError, ValueError) as exc:
        raise UnsafeResultPayload("serialization") from exc
    if CONTACT.search(serialized) or UUID_TOKEN.search(serialized):
        raise UnsafeResultPayload("sensitive")
    try:
        scan_output(payload)
    except ValueError as exc:
        raise UnsafeResultPayload("sensitive") from exc
    if len(serialized.encode("utf-8")) > MAX_MODEL_PAYLOAD_BYTES:
        raise UnsafeResultPayload("too_large")


def result_table_fallback(row_count, english=False):
    if english:
        return (
            f"The query returned {row_count} rows. The full result was withheld from "
            "language-model review for safety or size; I cannot verify claims that "
            "depend on the complete table. Please review the table or narrow the query."
        )
    return (
        f"Truy vấn trả về {row_count} dòng. Vì giới hạn an toàn hoặc kích thước, "
        "toàn bộ bảng chưa được đưa vào bước diễn đạt và thẩm định; mình chưa thể "
        "xác nhận nhận xét cần đối chiếu tất cả các dòng. Bạn hãy xem bảng kết quả "
        "hoặc thu hẹp truy vấn."
    )
