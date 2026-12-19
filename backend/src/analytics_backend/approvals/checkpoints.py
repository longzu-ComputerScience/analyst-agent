"""LangGraph approval-reference checkpoints in existing internal run_events."""
import base64
from langgraph.checkpoint.base import BaseCheckpointSaver, CheckpointTuple, WRITES_IDX_MAP
from analytics_backend.database.run_state import append_event

PREFIX = 'uc07.internal.'


class EventCheckpointer(BaseCheckpointSaver):
    # Only the small approval_graph uses this saver: no SQL, model output or results.
    def __init__(self, db, guard=None, scope=''):
        super().__init__()
        self.db, self.guard, self.scope = db, guard, scope

    def _pack(self, value):
        kind, data = self.serde.dumps_typed(value)
        return [kind, base64.b64encode(data).decode('ascii')]

    def _unpack(self, value):
        return self.serde.loads_typed((value[0], base64.b64decode(value[1])))

    def _rows(self, config, kind):
        with self.db.connect() as conn:
            rows = conn.execute('''SELECT payload_safe FROM run_events
                WHERE run_id=%s AND type=%s ORDER BY event_id''',
                (config['configurable']['thread_id'], PREFIX + kind)).fetchall()
            return [r for r in rows if r['payload_safe'].get('scope', '') == self.scope]

    def _save(self, config, kind, payload):
        with self.db.connect() as conn:
            if self.guard:
                self.guard(conn)
            append_event(conn, config['configurable']['thread_id'], PREFIX + kind, {**payload, 'scope': self.scope})

    def put(self, config, checkpoint, metadata, new_versions):
        cfg = config['configurable']
        result = {'configurable': {'thread_id': cfg['thread_id'],
            'checkpoint_ns': cfg.get('checkpoint_ns', ''), 'checkpoint_id': checkpoint['id']}}
        self._save(config, 'checkpoint', dict(ns=cfg.get('checkpoint_ns', ''),
            id=checkpoint['id'], parent=cfg.get('checkpoint_id'),
            checkpoint=self._pack(checkpoint), metadata=self._pack(metadata)))
        return result

    def put_writes(self, config, writes, task_id, task_path=''):
        cfg = config['configurable']
        self._save(config, 'writes', dict(ns=cfg.get('checkpoint_ns', ''), id=cfg['checkpoint_id'],
            writes=[[task_id, WRITES_IDX_MAP.get(channel, i), channel, self._pack(value)]
                    for i, (channel, value) in enumerate(writes)]))

    def get_tuple(self, config):
        cfg = config['configurable']
        saved = [r['payload_safe'] for r in self._rows(config, 'checkpoint')
            if r['payload_safe']['ns'] == cfg.get('checkpoint_ns', '')
            and (not cfg.get('checkpoint_id') or r['payload_safe']['id'] == cfg['checkpoint_id'])]
        if not saved:
            return None
        entry = saved[-1]
        current = {'configurable': {'thread_id': cfg['thread_id'],
            'checkpoint_ns': entry['ns'], 'checkpoint_id': entry['id']}}
        pending = {}
        for row in self._rows(config, 'writes'):
            body = row['payload_safe']
            if body['ns'] == entry['ns'] and body['id'] == entry['id']:
                for task, index, channel, value in body['writes']:
                    key = (task, index)
                    if index < 0 or key not in pending:
                        pending[key] = (task, channel, self._unpack(value))
        parent = {**current, 'configurable': {**current['configurable'], 'checkpoint_id': entry['parent']}} if entry['parent'] else None
        return CheckpointTuple(current, self._unpack(entry['checkpoint']),
            self._unpack(entry['metadata']), parent, list(pending.values()))

    def list(self, config, *, filter=None, before=None, limit=None):
        count = 0
        for row in reversed(self._rows(config, 'checkpoint')):
            entry = row['payload_safe']
            if entry['ns'] != config['configurable'].get('checkpoint_ns', ''):
                continue
            if before and entry['id'] >= before['configurable']['checkpoint_id']:
                continue
            item = self.get_tuple({'configurable': {**config['configurable'], 'checkpoint_id': entry['id']}})
            if filter and any(item.metadata.get(k) != v for k, v in filter.items()):
                continue
            if limit is not None and count >= limit:
                return
            yield item
            count += 1
