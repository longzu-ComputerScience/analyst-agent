"""After npm run build, run python tests/uc03_browser.py with Playwright Chromium installed."""
import unittest
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import expect, sync_playwright


DIST = Path(__file__).resolve().parents[1] / "dist"
USER = {"id": "owner", "display_name": "Owner", "role": "marketing_analyst", "region_scope": "all"}
ROWS = [{"month": f"2025-{month:02}", "orders": month + 10} for month in (3, 1, 2)]
ROWS.extend({"month": f"{2025 + i // 12}-{1 + i % 12:02}", "orders": 100 + i} for i in range(3, 51))
CLAIM = "Tháng 3 năm 2029 ghi nhận 150 đơn."
TRACE_CASES = {
    "line": ({"type": "scatter", "mode": "lines+markers", "x": ["2025-01", "2025-02", "2025-03", "2025-04"], "y": [11, 12, None, 14]}, ".scatterlayer .js-line"),
    "bar": ({"type": "bar", "x": ["T1", "T2"], "y": [11, 12]}, ".barlayer .point path"),
    "pie": ({"type": "pie", "labels": ["T1", "T2"], "values": [11, 12]}, ".pielayer .slice path.surface"),
    "scatter": ({"type": "scatter", "mode": "markers", "x": [1, 2], "y": [11, 12]}, ".scatterlayer .point"),
}


class ChatReportTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not (DIST / "index.html").is_file():
            raise RuntimeError("Build the frontend with npm run build first.")
        cls.playwright = sync_playwright().start()
        cls.browser = cls.playwright.chromium.launch()

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls.playwright.stop()

    def setUp(self):
        self.page = self.browser.new_page()
        self.addCleanup(self.page.close)
        self.access = 200
        self.full_reads = []
        self.page.add_init_script("sessionStorage.setItem('vietket.demo-user', 'owner')")
        self.page.route("http://uc03.test/**", self.respond)

    def respond(self, route):
        path = urlsplit(route.request.url).path
        if path.startswith("/assets/"):
            asset = DIST / "assets" / Path(path).name
            return route.fulfill(path=asset)
        if not path.startswith("/api/v1/"):
            return route.fulfill(path=DIST / "index.html", content_type="text/html")
        if path.endswith("/results/saved"):
            self.full_reads.append(route.request.headers.get("x-demo-user-id"))
            if self.access != 200:
                return route.fulfill(status=self.access, json={"error": {
                    "message": "Kết quả đã hết hạn." if self.access == 410 else "Không có quyền truy cập.",
                }})
            data = {"result_id": "saved", "columns": [{"name": c, "type": "unknown"} for c in ROWS[0]], "rows": ROWS}
        elif path.endswith("/demo-users"):
            data = [USER]
        elif path.endswith("/runs/r"):
            data = self.run_view
        elif path.endswith("/sessions/s"):
            data = {"session_id": "s", "title": "UC03", "messages": [
                {"role": "user", "run_id": "r", "id": "q", "content_safe": "Question"},
                {"role": "assistant", "run_id": "r", "id": "a", "content_safe": "Answer"},
            ], "runs": [self.run_view]}
        else:
            data = {"items": []}
        return route.fulfill(json=data)

    def open_report(self, chart_type="table"):
        trace = TRACE_CASES[chart_type][0] if chart_type in TRACE_CASES else None
        fields = {"labels": "category", "values": "orders"} if chart_type == "pie" else {
            "x": {"line": "month", "bar": "category", "scatter": "visits"}.get(chart_type, "month"), "y": "orders",
        }
        preview = ROWS[:50]
        if trace:
            axes = list(fields)
            preview = [dict(zip(fields.values(), pair)) for pair in zip(trace[axes[0]], trace[axes[1]])]
        report = {
            "chart_spec": {"type": chart_type, "fields": fields if trace else {}, "data": [trace] if trace else []},
            "chart_reason": "So sánh các giá trị quan sát được.", "caveats": [],
            "insights": [] if trace else [
                {"claim": "Tháng 3 có 13 đơn.", "evidence": [
                    {"row_key": 0, "column": "month", "value": "2025-03"},
                    {"row_key": 0, "column": "orders", "value": 13},
                ]},
                {"claim": CLAIM, "evidence": [
                    {"row_key": 50, "column": "month", "value": "2029-03"},
                    {"row_key": 50, "column": "orders", "value": 150},
                ]},
            ],
        }
        self.run_view = {"run_id": "r", "request_id": "q", "session_id": "s", "status": "succeeded", "result": {
            "sql_answer": {"status": "ok", "answer_text": "Answer", "result_preview": preview, "result_id": "saved"},
            "insight_report": report,
        }}
        self.page.goto("http://uc03.test/chat/s")
        expect(self.page.get_by_text(report["chart_reason"], exact=True)).to_be_visible()

    def test_plotly_render(self):
        for kind, (trace, selector) in TRACE_CASES.items():
            with self.subTest(kind=kind):
                self.open_report(kind)
                graph = self.page.get_by_role("img", name="Biểu đồ kết quả phân tích")
                expect(graph.locator(selector).first).to_be_visible()
                for key, value in trace.items():
                    self.assertEqual(graph.evaluate("(node, key) => node._fullData[0][key]", key), value)
                if kind == "scatter":
                    expect(graph.locator(".js-line")).to_have_count(0)
                self.page.get_by_role("button", name="Bảng dữ liệu").click()
                expect(self.page.locator(".table-card table")).to_be_visible()

    def test_evidence_uses_source_rows_and_rechecks_access_on_open(self):
        for status in (403, 410):
            with self.subTest(status=status):
                self.access = 200
                self.full_reads.clear()
                self.open_report()
                expect(self.page.locator(".table-card tbody tr").first).to_have_text("2025-0111")
                buttons = self.page.get_by_role("button", name="Dẫn chứng")
                buttons.first.click()
                cells = self.page.get_by_role("table", name="Các ô dữ liệu dẫn chứng")
                expect(cells.get_by_role("row").nth(1)).to_have_text("1month2025-03")
                self.assertEqual(self.full_reads, [])
                self.page.get_by_role("button", name="Đóng cửa sổ").click()
                buttons.last.click()
                expect(cells.get_by_role("row").nth(2)).to_have_text("51orders150")
                self.page.get_by_role("button", name="Đóng cửa sổ").click()
                self.access = status
                buttons.last.click()
                expect(self.page.get_by_text("Kết quả đã hết hạn." if status == 410 else "Không có quyền truy cập.", exact=True)).to_be_visible()
                expect(self.page.get_by_text(CLAIM, exact=True)).to_have_count(0)
                self.assertEqual(self.full_reads, ["owner", "owner"])


if __name__ == "__main__":
    unittest.main()
