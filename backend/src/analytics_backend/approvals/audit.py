from psycopg.types.json import Jsonb
from analytics_db_tools.output_safety import scan_output


def audit(conn, actor, run_id, action, **payload):
    scan_output(payload)
    conn.execute('''INSERT INTO audit_events(actor_id,run_id,action,payload_safe)
        VALUES(%s,%s,%s,%s)''', (actor, run_id, action, Jsonb(payload)))
