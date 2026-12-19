import hashlib
import os
from pathlib import Path
from typing import TypedDict
from uuid import uuid4
import sqlglot
from sqlglot import exp
from langgraph.graph import StateGraph, START, END
from langgraph.types import interrupt
from analytics_backend.config import ROOT
from analytics_db_tools.output_safety import CONTACT


def display_sql(sql):
    tree = sqlglot.parse_one(sql, read='postgres')
    for node in tree.walk():
        node.comments = None
    for literal in tree.find_all(exp.Literal):
        if literal.is_string or CONTACT.search(literal.this):
            literal.replace(exp.Literal.string('[ẩn giá trị]'))
    return tree.sql(dialect='postgres', pretty=True)


class QueryStore:
    """Content-addressed private files; DB/checkpoints carry references only."""
    def __init__(self, root=None):
        self.root = Path(root or os.environ.get('UC07_QUERY_STORE', ROOT / '_local/protected/uc07'))

    def put(self, sql):
        ref = hashlib.sha256(sql.encode()).hexdigest()
        self.root.mkdir(parents=True, exist_ok=True)
        path = self.root / ref
        if path.exists():
            if self.get(ref) != sql:
                raise ValueError('QUERY_SNAPSHOT_INVALID')
            return ref
        temporary = self.root / ('.tmp-' + uuid4().hex)
        try:
            with temporary.open('x', encoding='utf-8') as out:
                os.chmod(temporary, 0o600)
                out.write(sql)
                out.flush()
                os.fsync(out.fileno())
            os.replace(temporary, path)
        finally:
            temporary.unlink(missing_ok=True)
        return ref

    def get(self, ref):
        if len(ref) != 64 or any(c not in '0123456789abcdef' for c in ref):
            raise ValueError('QUERY_SNAPSHOT_INVALID')
        text = (self.root / ref).read_text(encoding='utf-8')
        if hashlib.sha256(text.encode()).hexdigest() != ref:
            raise ValueError('QUERY_SNAPSHOT_INVALID')
        return text


class ApprovalState(TypedDict, total=False):
    approval_id: str
    query_ref: str
    resumed: bool


def approval_graph(checkpointer):
    def wait(state):
        response = interrupt({'approval_id': state['approval_id']})
        if response != {'approval_id': state['approval_id']}:
            raise ValueError('APPROVAL_CONFLICT')
        return {'resumed': True}
    builder = StateGraph(ApprovalState)
    builder.add_node('wait', wait)
    builder.add_edge(START, 'wait')
    builder.add_edge('wait', END)
    return builder.compile(checkpointer=checkpointer)


class ApprovalPaused(Exception):
    worker_control = True
