"""Independent oracle for the published Vietnamese claims and Plotly traces."""
from decimal import Decimal
import re


def chart_is_valid(spec, execution):
    kind, fields, traces = spec["type"], spec["fields"], spec["data"]
    if kind in ("table", "none"):
        return fields == {} and traces == []
    if kind not in ("line", "bar", "pie", "scatter") or not traces or (kind != "line" and len(traces) != 1):
        return False
    keys = ("labels", "values") if kind == "pie" else ("x", "y")
    allowed = {col["name"] for col in execution.columns} - set(execution.masked_columns)
    if set(fields) != set(keys) or not set(fields.values()) <= allowed:
        return False
    x, y = (fields[key] for key in keys)
    expected = [(row[x], row[y]) for row in execution.data]
    if kind == "line":
        expected.sort(key=lambda pair: pair[0])
    elif kind == "scatter":
        expected = [(a, b) for a, b in expected if a is not None and b is not None]
    pairs = []
    for trace in traces:
        a, b = (trace.get(key) for key in keys)
        if not isinstance(a, list) or not isinstance(b, list) or not a or len(a) != len(b):
            return False
        if kind in ("line", "scatter"):
            mode = "lines+markers" if kind == "line" else "markers"
            if trace.get("type") != "scatter" or trace.get("mode") != mode:
                return False
        pairs.extend(zip(a, b))
    # Bar and pie can sort, provided each label remains attached to its source value.
    if kind in ("bar", "pie"):
        return traces[0].get("type") == kind and sorted(pairs, key=repr) == sorted(expected, key=repr)
    return pairs == expected


# Each label is tied to a source column. The generic labels are ordinal UC-01 aliases.
METRIC_NAMES = {
    "orders": "Số đơn hàng", "deliveries": "Số lượt giao hàng", "revenue": "Doanh thu",
    "tickets": "Số vé", "profit": "Lợi nhuận", "transactions": "Số giao dịch",
    "customers": "Số khách hàng", "quantity": "Số lượng", "duration_hours": "Thời gian xử lý",
    "shipping_cost": "Chi phí giao hàng", "units": "Số lượng", "cancel_rate": "Tỷ lệ hủy đơn",
}
AMOUNT = (r"(?P<amount>[+-]?(?:\d{1,3}(?:\.\d{3})+|\d+)(?:,\d+)?)"
          r"(?:\s*(?P<unit>điểm phần trăm|%|triệu đồng|tỷ đồng|đồng))?")
DIRECT = re.compile(r"(?P<metric>.+?)(?: tại «(?P<dim>[^»]+)» là | ghi nhận được là )" + AMOUNT + r"\.")
HIGHEST = re.compile(r"(?P<metric>.+?) tại «(?P<dim>[^»]+)» (?P<rank>.+?) trong các dòng có số liệu \("
                     + AMOUNT + r"\)\.")
CHANGE = re.compile(r"(?P<metric>.+?) tại «(?P<dim>[^»]+)» (?P<direction>cao hơn|thấp hơn|bằng) "
                    r"«(?P<base>[^»]+)» " + AMOUNT + r"\.")


def claim_errors(insight, case, execution):
    text, refs = insight["claim"], insight["evidence"]
    if not refs:
        return ["missing evidence"]
    allowed = set(case["columns"]) - set(execution.masked_columns)
    cells = {}
    for ref in refs:
        row, column = ref.get("row_key"), ref.get("column")
        if type(row) is not int or not 0 <= row < len(execution.data) or column not in allowed:
            return ["invalid evidence coordinate"]
        source_value = execution.data[row][column]
        if "value" not in ref or ref["value"] != source_value or type(ref["value"]) is not type(source_value):
            return ["evidence differs from fixture cell"]
        cells[row, column] = source_value
    match = DIRECT.fullmatch(text) or HIGHEST.fullmatch(text) or CHANGE.fullmatch(text)
    if not match:
        return ["claim does not match a supported, observational Vietnamese sentence"]
    details = match.groupdict()
    numerator = Decimal(details["amount"].replace(".", "").replace(",", "."))
    unit = details["unit"]
    if unit in ("triệu đồng", "tỷ đồng"):
        numerator *= 10**(6 if unit == "triệu đồng" else 9)
    metrics = {col for _, col in cells if col in METRIC_NAMES and details["metric"].casefold() in {
        METRIC_NAMES[col].casefold(), f"Chỉ số {list(case['columns']).index(col) + 1}".casefold(), col.replace("_", " ").casefold(),
    }}
    if len(metrics) != 1:
        return ["metric label does not match cited column"]
    metric = metrics.pop()
    numeric_cells = {r: Decimal(str(v)) for (r, c), v in cells.items()
                     if c == metric and isinstance(v, (int, float)) and not isinstance(v, bool)}
    dim = details.get("dim")

    def matching_rows(label):
        if label is None:
            return list(numeric_cells)
        return [r for r in numeric_cells if any(r == key and c != metric and str(v) == label
                                                for (key, c), v in cells.items())]

    targets = matching_rows(dim)
    if len(targets) != 1:
        return ["observation lacks an unambiguous value and matching dimension in the same row"]
    expected = numeric_cells[targets[0]]
    limited = execution.truncated or execution.approved_preview
    if details.get("rank"):
        values = [Decimal(str(row[metric])) for row in execution.data if row[metric] is not None]
        if expected != max(values) or limited:
            return ["unsupported maximum or result scope"]
        rank = details["rank"]
        if "cao nhất" not in rank or ("đồng hạng" in rank) != (values.count(expected) > 1):
            return ["incorrect rank including tie status"]
    comparison = bool(details.get("direction"))
    if comparison:
        bases = matching_rows(details["base"])
        if limited or len(bases) != 1 or targets == bases:
            return ["unsupported comparison or missing baseline"]
        base = numeric_cells[bases[0]]
        delta = expected - base
        direction = "cao hơn" if delta > 0 else "thấp hơn" if delta < 0 else "bằng"
        if details["direction"] != direction:
            return ["comparison direction does not match source values"]
        if unit == "điểm phần trăm" and metric.endswith("_rate"):
            expected = abs(delta)
        elif unit == "%" and base != 0:
            expected = abs(100 * delta / base)
        else:
            return ["invalid comparison unit or zero denominator"]
    if not comparison and unit and unit != "%" and metric not in ("revenue", "profit", "shipping_cost"):
        return ["unit does not match metric"]
    if not comparison and unit == "%" and not metric.endswith("_rate"):
        return ["percent displayed for a non-rate"]
    exact = expected == 0 or (not comparison and case["columns"][metric] in ("20", "21", "23"))
    ok = numerator == expected if exact else abs(numerator - expected) <= abs(expected) / 100
    return [] if ok else ["displayed number differs from the cited values or formula"]
