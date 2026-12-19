"""Sanitized LangGraph snapshots on the application's transaction.

No raw graph/result cells are serialized. UC07 can share this store, but its
approval/recovery state machine is independent of the committed analysis pointer.
"""
from contextlib import contextmanager
from langgraph.checkpoint.base import empty_checkpoint
from langgraph.checkpoint.postgres import PostgresSaver
from analytics_db_tools.output_safety import scan_output


@contextmanager
def saver(conn):
    before = conn.execute('SHOW search_path').fetchone()
    path = next(iter(before.values())) if isinstance(before, dict) else before[0]
    conn.execute("SELECT set_config('search_path','agent_checkpoints,public',true)")
    try:
        yield PostgresSaver(conn)
    finally:
        conn.execute("SELECT set_config('search_path',%s,true)", (path,))


def put(conn, run_id, namespace, payload):
    scan_output(payload)
    checkpoint = empty_checkpoint()
    checkpoint['channel_values'] = {'state': payload}
    checkpoint['channel_versions'] = {'state': checkpoint['id']}
    config = {'configurable': {'thread_id': str(run_id), 'checkpoint_ns': namespace}}
    with saver(conn) as store:
        return store.put(config, checkpoint, {'source': 'update', 'step': 0, 'parents': {}},
                         checkpoint['channel_versions'])['configurable']


def get(conn, reference):
    if not reference:
        return None
    with saver(conn) as store:
        saved = store.get_tuple({'configurable': reference})
    if saved is None:
        raise ValueError('Published checkpoint is missing')
    return saved.checkpoint['channel_values']['state']
