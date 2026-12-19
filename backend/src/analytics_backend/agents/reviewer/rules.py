"""Conservative, deterministic checks based on Viet Ket's documented data grain."""
import re
from sqlglot import exp, parse_one

from .schemas import ReviewFinding


def structural_findings(sql: str, intent: dict | None) -> list[ReviewFinding]:
    try:
        tree = parse_one(sql, read="postgres")
    except Exception:
        return [ReviewFinding(category="other",
            evidence="The reviewed SQL could not be parsed independently.",
            suggestion="Generate valid SQL and re-run the validator.")]
    intent = intent or {}
    metric = str(intent.get("metric") or "").casefold()
    tables = {t.name.casefold() for t in tree.find_all(exp.Table)}
    direct_joins = {j.this.name.casefold() for j in tree.find_all(exp.Join) if isinstance(j.this, exp.Table)}
    columns = {c.name.casefold() for c in tree.find_all(exp.Column)}
    sums_price = any(any(c.name.casefold() == "price" for c in fn.find_all(exp.Column))
                     for fn in tree.find_all(exp.Sum))
    findings = []
    if "order_items" in tables and sums_price and direct_joins.intersection({"payments", "reviews"}):
        findings.append(ReviewFinding(category="join_fanout",
            evidence="SUM of item price is combined with a direct 1:N payments/reviews join; line-item amounts may be multiplied.",
            suggestion="Pre-aggregate the payment/review side by order_id before joining."))
    if metric in {"gmv", "net_gmv", "gross_merchandise_value", "net_gross_merchandise_value"}:
        if "orders" in tables and "order_status" not in columns:
            findings.append(ReviewFinding(category="missing_filter",
                evidence="GMV query uses orders but never references order_status; only delivered/returned orders qualify.",
                suggestion="Apply the eligible order-status filter before computing the aggregate."))
        if metric.startswith("net_") and "refund_amount" not in columns:
            findings.append(ReviewFinding(category="wrong_metric",
                evidence="Net GMV query does not reference orders.refund_amount; refunds must be deducted once per order.",
                suggestion="Aggregate item prices and order-level refunds separately."))
    period = intent.get("time_range") or {}
    if isinstance(period, dict) and (period.get("start") or period.get("end")):
        if "orders" in tables and not any("timestamp" in col or col.endswith("_date") or col.endswith("_at")
                                          for col in columns):
            findings.append(ReviewFinding(category="time_range",
                evidence="The intent specifies a period, but SQL does not reference a timestamp/date column.",
                suggestion="Apply inclusive start and exclusive end to the correct date column."))
    return findings


def redact_sql(sql: str) -> str:
    """Retain SQL structure, status and date filters; redact user-identifying literals."""
    try:
        tree = parse_one(sql, read="postgres")
        for literal in tree.find_all(exp.Literal):
            if literal.is_string:
                value = str(literal.this)
                if (isinstance(literal.parent, exp.Interval) and literal.parent.this is literal
                        and re.fullmatch(r"[+-]?[0-9]{1,6}", value)):
                    continue
                if value.casefold() in {"delivered", "returned", "canceled", "cancelled", "bac", "trung", "nam"}:
                    continue
                if re.fullmatch(r"\d{4}-\d{2}-\d{2}(?:[ t]\d{2}:\d{2}(?::\d{2})?)?", value, flags=re.I):
                    continue
                literal.set("this", "[redacted]")
            elif len(str(literal.this)) > 8:
                literal.set("this", "0")
        return tree.sql(dialect="postgres")[:10000]
    except Exception:
        return "[SQL structure unavailable]"
