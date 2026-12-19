import json
from copy import deepcopy
from pydantic import BaseModel, Field, ConfigDict
from psycopg.types.json import Jsonb
from analytics_db_tools.output_safety import scan_output, safe_trace
from analytics_backend.database import checkpoints
from .analysis_state import AnalysisState
from .preferences import Preferences, defaults


class SummaryText(BaseModel):
    model_config = ConfigDict(extra='forbid')
    goal: str = Field(max_length=1200)
    conclusions: list[str] = Field(max_length=10)
    open_questions: list[str] = Field(max_length=10)


def tokens(value):
    text = json.dumps(value, ensure_ascii=False, default=str)
    try:
        import tiktoken
        return len(tiktoken.get_encoding('cl100k_base').encode(text))
    except Exception:
        # Conservative offline fallback: never assume Vietnamese is 4 chars/token.
        return len(text.encode('utf-8'))


def compact(history, previous, state, model):
    frozen = deepcopy(state)
    summary = model.summarize_context(history=history, previous_summary=previous,
                                      analysis_state=frozen)
    result = SummaryText.model_validate(summary).model_dump()
    result['analysis_state'] = frozen
    scan_output(result)
    if state != frozen:
        raise ValueError('Compaction changed analysis state')
    return result


def prepare(db, run, principal, model, settings):
    actor, sid = str(run['requested_by']), str(run['session_id'])
    preferences = defaults(Preferences(db).list(actor), principal)
    with db.connect() as conn:
        session = conn.execute("SELECT id FROM sessions WHERE id=%s AND user_id=%s AND status='active'", (sid, actor)).fetchone()
        if not session:
            raise ValueError('Session unavailable')
        memory = conn.execute('SELECT * FROM session_memory WHERE session_id=%s', (sid,)).fetchone() or {}
        allowed = memory.get('principal_snapshot') == principal.model_dump()
        state = checkpoints.get(conn, memory.get('checkpoint_ref')) if allowed else None
        summary = memory.get('summary') if allowed else None
        through = memory.get('summary_through', 0) if allowed else 0
        # Exclude runs whose scope differs from the current account, including old conclusions.
        rows = conn.execute('''SELECT r.id,r.question,r.status,
            (SELECT content_safe FROM messages m WHERE m.run_id=r.id AND m.role='assistant'
             ORDER BY m.created_at DESC,m.id DESC LIMIT 1) AS answer,
            (SELECT payload_safe->'graph'->'principal_snapshot' FROM run_events e
             WHERE e.run_id=r.id AND e.type='uc01.state' ORDER BY event_id DESC LIMIT 1) AS scope
            FROM runs r WHERE r.session_id=%s AND r.id<>%s AND r.status IN ('succeeded','failed','cancelled')
            ORDER BY r.created_at,r.id''', (sid, run['id'])).fetchall()
    history = [{'seq': i, 'run_id': str(row['id']), 'question': row['question'], 'answer': row['answer'] or ''}
               for i, row in enumerate(rows, 1) if row['scope'] == principal.model_dump() and i > through]
    base = AnalysisState.model_validate(state or {}).model_dump()
    context = {'analysis_state': base, 'summary': summary, 'recent_turns': history, 'preferences': preferences}
    budget = max(1000, int(settings.get('UC04_INPUT_BUDGET', 32000)))
    # Include static system/skill and schema as well as the evolving context in the estimate.
    static = getattr(model, 'context_overhead', lambda: '')()
    before = tokens([static, context, run['question']])
    stats = {'before_tokens': before, 'trigger': None, 'compacted': False, 'summarized_turns': 0}
    if len(history) >= 6 or before > budget * .6:
        stats['trigger'] = 'turns' if len(history) >= 6 else 'tokens'
        older = history[:-2]
        if older:
            try:
                # Summarize a bounded prefix; the monotonic watermark leaves the
                # remaining turns available to the next compaction pass.
                while len(older) > 1 and tokens([static, older, summary, base]) > budget * .6:
                    older = older[:max(1, len(older)//2)]
                if tokens([static, older, summary, base]) > budget:
                    raise ValueError('Summary input exceeds budget')
                candidate = compact(older, summary, base, model)
                mark = older[-1]['seq']
                with db.connect() as conn:
                    # A summary remains usable even if this run subsequently fails.
                    conn.execute('''INSERT INTO session_memory(session_id,principal_snapshot,summary,summary_through)
                        VALUES(%s,%s,%s,%s) ON CONFLICT(session_id) DO UPDATE SET
                        summary=EXCLUDED.summary,summary_through=EXCLUDED.summary_through,
                        checkpoint_ref=CASE WHEN session_memory.principal_snapshot=EXCLUDED.principal_snapshot
                            THEN session_memory.checkpoint_ref ELSE NULL END,
                        principal_snapshot=EXCLUDED.principal_snapshot,updated_at=now()
                        WHERE session_memory.summary_through<EXCLUDED.summary_through''',
                        (sid, Jsonb(principal.model_dump()), Jsonb(candidate), mark))
                context['summary'] = candidate
                stats.update(compacted=True, summarized_turns=len(older), summary_through=mark)
                output_format = getattr(model, 'last_output_format', None)
                if output_format in ('tool_call', 'json_content'):
                    stats['summary_output_format'] = output_format
            except Exception as exc:
                if getattr(exc, 'worker_control', False):
                    raise
                safe_trace(request_id=str(run['id']), stage='compaction', error_code='SUMMARY_FALLBACK')
                stats['error_type'] = type(exc).__name__
                if getattr(exc, 'diagnostics', None):
                    stats['output_diagnostics'] = exc.diagnostics
                if isinstance(exc, ValueError) and str(exc) in ('PII_OUTPUT_BLOCKED', 'Summary input exceeds budget', 'Compaction changed analysis state'):
                    stats['error_code'] = str(exc)
        context['recent_turns'] = history[-2:]
    # Even without a successful summarizer the latest committed state remains authoritative.
    while context['recent_turns'] and tokens([static, context, run['question']]) > budget * .6:
        context['recent_turns'].pop(0)
    if tokens([static, context, run['question']]) > budget:
        context['summary'] = None
    stats.update(after_tokens=tokens([static, context, run['question']]), retained_turns=len(context['recent_turns']))
    model.uc04_context_stats = stats
    safe_trace(request_id=str(run['id']), stage='uc04.context', tokens=stats)
    return context
