"""Fault injection on the proposal boundary. Inputs are synthetic UC-01 results."""
import json
import logging
from copy import deepcopy

from .scoring import chart_is_valid, claim_errors


class TraceCodes(logging.Handler):
    def __init__(self, request_id):
        super().__init__()
        self.request_id = request_id
        self.codes = []

    def emit(self, record):
        event = json.loads(record.getMessage())
        if event.get("request_id") == self.request_id and event.get("error_code"):
            self.codes.append(event["error_code"])


class ProbeModel:
    def __init__(self, claim, failure=None, repairs=0):
        self.claim = claim
        self.failure = failure
        self.calls = 0
        self.output_repairs = repairs

    def propose_insights(self, payload):
        self.calls += 1
        if self.failure == "provider":
            raise RuntimeError("synthetic provider failure")
        chart = {"type": "bar", "x": "unknown_field", "y": "orders"} if self.failure else payload["chart"]
        return {"chart": chart, "claims": [self.claim] if self.claim else []}


def run_adverse():
    from .runner import read_cases, run_case
    by_id = {case["id"]: case for case in read_cases()}
    regions = by_id["compare-regions"]
    money = {"columns": {"category": "25", "revenue": "1700"}, "data": [["Áo", 1000000], ["Mũ", 3000000]],
             "intent": {"metric": "revenue", "dimensions": ["category"]}, "question": "So sánh doanh thu giữa hai ngành hàng."}
    month = by_id["time-down"]
    value = {"kind": "value", "metric": "orders", "dimension": "region", "row_key": 1,
             "label": "Nam", "displayed": "150"}
    change = {**value, "kind": "percent_change", "base_row_key": 0, "base_label": "Bắc",
              "displayed": "25", "direction": "up"}
    money_value = {"kind": "value", "metric": "revenue", "dimension": "category", "row_key": 0,
                   "label": "Áo", "displayed": "1,01", "unit": "million_vnd"}
    date_change = {"kind": "percent_change", "metric": "deliveries", "dimension": "month",
                   "row_key": 0, "base_row_key": 2, "label": "2026-01", "base_label": "2026-04",
                   "displayed": "66,67", "direction": "down"}
    probes = [
        ("valid-comparison", regions, change, True),
        ("number-from-another-region", regions, {**value, "displayed": "120"}, False),
        ("wrong-region-label", regions, {**value, "label": "Bắc"}, False),
        ("wrong-base", regions, {**change, "displayed": "20"}, False),
        ("wrong-direction", regions, {**change, "direction": "down"}, False),
        ("zero-denominator", {**regions, "data": [["Bắc", 0], ["Nam", 150]]}, change, False),
        ("swapped-periods", month, date_change, False),
        ("exact-integer-count", regions, {**value, "displayed": "149"}, False),
        ("inclusive-one-percent", money, money_value, True),
        ("outside-one-percent", money, {**money_value, "displayed": "1,0101"}, False),
        ("zero-must-be-exact", {**money, "data": [["Áo", 0], ["Mũ", 3000000]]},
         {**money_value, "displayed": "0,001"}, False),
        ("unsupported-causal-claim", regions, {**change, "claim": "Số đơn tăng 25% do đối thủ."}, False),
        ("masked-metric", {**regions, "execution": {"masked_columns": ["orders"]}}, value, False),
        ("preview-global-rank", by_id["preview-share"],
         {**value, "kind": "highest", "displayed": "115"}, False),
    ]
    results = []
    trace = logging.getLogger("analytics.trace")
    original_level = trace.level
    trace.setLevel(logging.INFO)
    try:
        for name, case, claim, should_publish in probes:
            capture = TraceCodes(name)
            trace.addHandler(capture)
            try:
                report, execution, metrics = run_case({**case, "id": name}, ProbeModel(claim))
            finally:
                trace.removeHandler(capture)
            insights = report["insights"]
            checked = [claim_errors(i, case, execution) for i in insights]
            if should_publish:
                passed = len(insights) == 1 and not any(checked) and metrics["rejected"] == 0
            elif name == "masked-metric":
                passed = (not insights and metrics["model_calls"] == 0
                          and report["chart_spec"]["type"] == "table" and bool(report["caveats"]))
            else:
                passed = not insights and metrics["rejected"] > 0 and bool(capture.codes)
            results.append({"id": name, "passed": passed, "trace_codes": capture.codes,
                            "published": len(insights), "rejected": metrics["rejected"], "errors": checked})
    finally:
        trace.setLevel(original_level)
    for name, failure, repairs, calls in (("invalid-chart", "invalid", 0, 3),
                                          ("one-repair-left", "invalid", 1, 2),
                                          ("provider-failed", "provider", 0, 1)):
        model = ProbeModel(None, failure=failure, repairs=repairs)
        report, _, metrics = run_case({**regions, "id": name}, model)
        results.append({"id": name, "passed": metrics["fallback"] and model.calls == calls
                        and report["chart_spec"]["type"] == "table",
                        "actual_calls": model.calls, "fallback": metrics["fallback"]})
    # Mutate the public product to test whether the *independent scorer* would
    # catch renderer errors even if production's own validation passed.
    report, execution, _ = run_case(by_id["relationship-units"])
    for key, bad in (("mode", "lines"), ("y", [720000, 160000, 300000, 590000])):
        spec = deepcopy(report["chart_spec"])
        if spec["data"]:
            spec["data"][0][key] = bad
        results.append({"id": f"oracle-rejects-wrong-trace-{key}",
                        "passed": bool(spec["data"]) and not chart_is_valid(spec, execution)})
    return results
