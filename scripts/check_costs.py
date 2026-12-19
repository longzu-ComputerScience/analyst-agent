import sys
sys.stdout.reconfigure(encoding='utf-8')
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend" / "src"))
sys.path.insert(0, str(ROOT / "db-tools" / "src"))

from analytics_backend.config import Settings
from analytics_db_tools.database.connection import ReadOnlyDatabase
from analytics_db_tools.explain_tool import ExplainQueryTool, cost_action
from analytics_db_tools.schema_tool import GetTableSchemaTool
from analytics_db_tools.validator_tool import ValidateSQLTool
from analytics_db_tools.contracts import PrincipalContext

s = Settings.read()
db = ReadOnlyDatabase(**s.db_kwargs(business=True))
schema = GetTableSchemaTool(db).run()
validator = ValidateSQLTool()
explain = ExplainQueryTool(db)
principal = PrincipalContext(actor_id='test', role='marketing_analyst', scopes=['business:read'])

queries = [
    ('Query 1: Danh sách kênh', 'SELECT channel_id, channel_name FROM channels;'),
    ('Query 2: Đơn hàng theo tháng (có lọc ngày)', "SELECT COUNT(*) FROM orders WHERE order_purchase_timestamp >= '2025-01-01' AND order_purchase_timestamp < '2025-02-01';"),
    ('Query 3: Đơn hàng theo năm (có lọc ngày 2025)', "SELECT COUNT(*) FROM orders WHERE order_purchase_timestamp >= '2025-01-01' AND order_purchase_timestamp < '2026-01-01';"),
    ('Query 4: Quét toàn sàn không điều kiện', "SELECT COUNT(*) FROM orders;"),
]

cost_thresh = float(s.get('UC07_COST_THRESHOLD', 50000))
scan_thresh = float(s.get('UC07_SCAN_ROWS_THRESHOLD', 1000000))
print(f"System default thresholds: cost={cost_thresh}, scan_rows={scan_thresh}\n")

for label, sql in queries:
    val = validator.run(sql, schema, principal, 'req')
    if val.is_valid:
        res = explain.run(val.validated_query, 'req')
        action = cost_action(res, cost_thresh, scan_thresh)
        print(f"{label}:")
        print(f"   total_cost={res['total_cost']}, max_scan_rows={res['max_scan_rows']}")
        print(f"   -> ACTION: {action}\n")
