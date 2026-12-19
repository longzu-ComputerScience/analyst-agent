"""UC1 state in existing JSON event payloads; no application schema changes."""
from copy import deepcopy
from psycopg.types.json import Jsonb
from analytics_backend.agents.text_to_sql.answer_text import column_labels

STATE_EVENT = 'uc01.state'


def event_cursor(conn, run_id):
    return conn.execute('SELECT COALESCE(max(event_id),0) AS seq FROM run_events WHERE run_id=%s',
                        (run_id,)).fetchone()['seq']


def append_event(conn, run_id, kind, payload):
    # Serialize allocation using the original runs row; event IDs need no new column.
    conn.execute('SELECT id FROM runs WHERE id=%s FOR UPDATE', (run_id,))
    seq = event_cursor(conn, run_id) + 1
    conn.execute('INSERT INTO run_events(run_id,event_id,type,payload_safe) VALUES(%s,%s,%s,%s)',
                 (run_id, seq, kind, Jsonb(payload)))
    return seq


def load_state(conn, run_id):
    row = conn.execute('SELECT payload_safe FROM run_events WHERE run_id=%s AND type=%s ORDER BY event_id DESC LIMIT 1',
                       (run_id, STATE_EVENT)).fetchone()
    return deepcopy(row['payload_safe']) if row else {'version': 1, 'graph': {}, 'options': {}}


def save_state(conn, run_id, state):
    append_event(conn, run_id, STATE_EVENT, state)


def hydrate_run(conn, row):
    row = dict(row)
    state = load_state(conn, row['id'])
    row['uc01'] = state
    answer = deepcopy(state.get('answer'))
    if answer:
        # Result values and answer text belong to their original application tables,
        # never the internal event feed or SSE payloads.
        message = conn.execute("SELECT content_safe FROM messages WHERE run_id=%s AND role='assistant' ORDER BY created_at DESC,id DESC LIMIT 1",
                               (row['id'],)).fetchone()
        answer['answer_text'] = message['content_safe'] if message else ''
        result = conn.execute('''SELECT rows_safe, columns_json, scope_snapshot, expires_at <= now() AS expired
            FROM results WHERE id=%s AND run_id=%s AND owner_id=%s''',
            (row['result_id'], row['id'], row['requested_by'])).fetchone() if row['result_id'] else None
        if result and state.get('uc03', {}).get('result_id') == str(row['result_id']):
            # Transient only. The public view checks the caller's scope before rendering.
            row['insight_source'] = result
        if 'kind' not in answer:
            answer['result_preview'] = result['rows_safe'][:50] if result else []
            answer['column_labels'] = column_labels(answer['result_preview'])
    row['answer'] = answer
    return row
