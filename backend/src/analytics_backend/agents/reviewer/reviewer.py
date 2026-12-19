"""Independent UC-06 review harness with no DB executor or privileged tool."""
import logging

from analytics_db_tools.output_safety import CONTACT, UUID_TOKEN, scan_output

from analytics_backend.agents.result_data import (
    MAX_MODEL_PAYLOAD_BYTES, UnsafeResultPayload, model_result_table,
    result_table_fallback, validate_model_payload,
)
from .fanout import order_payments_finding
from .rules import redact_sql, structural_findings
from .schemas import ChartReviewReport, ReviewFinding, ReviewReport


def safe_text(value, limit=500):
    return UUID_TOKEN.sub("[id]", CONTACT.sub("[redacted]", str(value)))[:limit]


def safe_value(value):
    """Keep intent structure without exporting contact literals or long user text."""
    if isinstance(value, dict):
        return {safe_text(k, 60): safe_value(v) for k, v in list(value.items())[:30]}
    if isinstance(value, list):
        return [safe_value(v) for v in value[:30]]
    if isinstance(value, str):
        return safe_text(value, 120)
    return value


def _local_review(signals, draft_answer, row_count):
    safe_fallbacks = (
        result_table_fallback(row_count),
        result_table_fallback(row_count, english=True),
    )
    has_safe_fallback = any(draft_answer.endswith(text) for text in safe_fallbacks)
    findings = list(signals)
    findings.append(ReviewFinding(
        category="unsupported_claim",
        severity="warning" if has_safe_fallback else "error",
        evidence=("The full result table was withheld; only the deterministic limitation notice was reviewed."
                  if has_safe_fallback else
                  "The full result table was withheld, so the draft's data-dependent claims could not be verified."),
        suggestion=("Review the result table or narrow the query to enable full-table verification."
                    if has_safe_fallback else
                    "Remove data-dependent claims or narrow the query so the complete result can be checked."),
    ))
    blocking = any(f.severity == "error" for f in findings)
    return ReviewReport(
        verdict="request_changes" if blocking else "approve",
        source="rules_only",
        summary=("Không thể xác minh các nhận xét phụ thuộc vào toàn bộ bảng."
                 if blocking else
                 "Đã kiểm tra cục bộ; không gửi toàn bộ bảng cho Reviewer vì giới hạn an toàn hoặc kích thước."),
        findings=findings[:8],
    )


class SqlReviewer:
    def __init__(self, model):
        """Model has only review(payload), not query/executor access."""
        self.model = model

    def review_chart(self, question, answer, execution, report):
        try:
            payload = {
                "question": safe_text(question, 8000),
                "result_table": model_result_table(execution, answer.sql),
                "chart_spec": report["chart_spec"],
                "caveats": report["caveats"],
            }
            validate_model_payload(payload)
            review = ChartReviewReport.model_validate(self.model.review_chart(payload))
            scan_output(review.model_dump())
            return review
        except Exception as exc:
            if getattr(exc, "worker_control", False):
                raise
            return ReviewReport(verdict="request_changes", source="unavailable",
                summary="Mình chưa thể xác minh biểu đồ. Bạn có thể xem bảng dữ liệu đã kiểm tra.",
                findings=[ReviewFinding(category="other", evidence="Chart review unavailable.",
                                        suggestion="Keep the approved table.")])

    def review(self, question, sql, intent, execution, draft_answer, *, fanout_checked=False, fanout_counts=None):
        signals = structural_findings(sql, intent)
        if fanout_checked:
            finding = order_payments_finding(fanout_counts)
            if finding is not None:
                signals.insert(0, finding)
        try:
            result_table = model_result_table(execution, sql)
        except UnsafeResultPayload:
            return _local_review(signals, draft_answer, execution.row_count)
        payload = {
            "question": safe_text(question, MAX_MODEL_PAYLOAD_BYTES),
            "sql_structure": redact_sql(sql),
            "intent": safe_value(intent),
            "columns": [safe_text(name, 60) for name in (execution.data[0] if execution.data else {})],
            "result_table": result_table,
            "row_count": execution.row_count,
            "truncated": execution.truncated,
            "draft_answer": safe_text(draft_answer, MAX_MODEL_PAYLOAD_BYTES),
            "structural_evidence": [f.model_dump() for f in signals],
        }
        if execution.approved_preview:
            payload["approved_preview"] = True
            payload["approved_scope"] = "The approver selected the outer SQL LIMIT for this preview of the original request."
        if fanout_counts is not None:
            payload["fanout_counts"] = {
                "joined_rows": fanout_counts.joined_rows, "distinct_orders": fanout_counts.distinct_orders,
            }
        try:
            validate_model_payload(payload)
        except UnsafeResultPayload:
            return _local_review(signals, draft_answer, execution.row_count)
        try:
            report = ReviewReport.model_validate(self.model.review(payload))
        except Exception as exc:
            limited = (getattr(exc, "status_code", None) == 429 or
                       "usage limit has been reached" in str(exc).lower())
            logging.getLogger(__name__).warning("Reviewer unavailable: type=%s status=%s",
                type(exc).__name__, getattr(exc, "status_code", None))
            return ReviewReport(
                verdict="request_changes", source="unavailable",
                summary=("Model thẩm định đã chạm giới hạn sử dụng. Hãy thử lại khi hạn mức được cấp lại."
                         if limited else "Không thể xác minh vì Reviewer không khả dụng."),
                findings=[ReviewFinding(category="other",
                    evidence="The Reviewer model did not return a valid structured report.",
                    suggestion="Retry validation when the Reviewer model is available.")],
            )
        # Keep structural findings even when the model fills all report slots.
        keys = {(f.category, f.evidence) for f in signals}
        findings = [*signals, *(f for f in report.findings if (f.category, f.evidence) not in keys)][:8]
        clean = [ReviewFinding(category=f.category, severity=f.severity, repair_target=f.repair_target,
                 evidence=safe_text(f.evidence, 500), suggestion=safe_text(f.suggestion, 400))
                 for f in findings]
        verdict = "request_changes" if any(f.severity == "error" for f in clean) else report.verdict
        if verdict == "request_changes" and not clean:
            clean = [ReviewFinding(category="other",
                evidence="Reviewer requested a change without a checkable finding.",
                suggestion="Inspect SQL and run an evidence-based review.")]
        result = ReviewReport(verdict=verdict, findings=clean,
                              source="rules_only" if report.source == "rules_only" else "llm_and_rules",
                              summary=safe_text(report.summary, 500))
        scan_output(result.model_dump())
        return result
