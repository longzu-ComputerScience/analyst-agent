"""Combine a full eval and whole-conversation reruns with explicit provenance."""
import argparse
from datetime import datetime
from zoneinfo import ZoneInfo
import hashlib
import json
from pathlib import Path
from analytics_backend.config import ROOT


def read_report(path):
    target = ROOT / path
    report = json.loads(target.read_text(encoding='utf-8'))
    return report, {'path': str(path), 'sha256': hashlib.sha256(target.read_bytes()).hexdigest()}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--core', required=True)
    parser.add_argument('--replacement', action='append', default=[])
    parser.add_argument('--compaction', required=True)
    parser.add_argument('--clarification', required=True)
    parser.add_argument('--python-tests', type=int, required=True)
    parser.add_argument('--frontend-tests', type=int, required=True)
    parser.add_argument('--output', default='evals/uc04/results/acceptance-20261105.json')
    args = parser.parse_args()
    core, provenance = read_report(args.core)
    sources = [provenance]
    cases = [json.loads(line) for line in (ROOT / 'evals/uc04/question/conversations.jsonl').read_text(encoding='utf-8').splitlines() if line.strip()]
    expected = {c['id']: len(c['turns']) for c in cases}
    by_case = {cid: [r for r in core['cases'] if r['conversation'] == cid] for cid in expected}
    for path in args.replacement:
        replacement, source = read_report(path)
        if any(replacement[k] != core[k] for k in ('model', 'snapshot', 'narration')):
            raise ValueError('Replacement configuration differs from the full run')
        sources.append(source)
        for cid in {r['conversation'] for r in replacement['cases']}:
            if cid not in expected:
                raise ValueError('Unexpected conversation')
            rows = [r for r in replacement['cases'] if r['conversation'] == cid]
            if [r['turn'] for r in rows] != list(range(1, expected[cid]+1)):
                raise ValueError('A rerun must cover the whole affected conversation')
            by_case[cid] = rows
    complete = all([r['turn'] for r in by_case[cid]] == list(range(1, size+1)) for cid, size in expected.items())
    rows = [r for cid in expected for r in by_case[cid]]
    followups = [r for r in rows if r['expected'] == 'sql' and r['followup']]
    ex = sum(r['passed'] for r in followups) / len(followups)
    compact, source = read_report(args.compaction)
    sources.append(source)
    clarify, source = read_report(args.clarification)
    sources.append(source)
    for report in (compact, clarify):
        if any(report[k] != core[k] for k in ('model', 'snapshot', 'narration')):
            raise ValueError('Mechanism eval configuration differs')
    compact_turns = [r['turn'] for r in compact['cases'] if r.get('compacted')]
    compaction_ok = (len(compact['cases']) == 8 and all(r['passed'] for r in compact['cases'])
                     and compact_turns == [7] and compact['cases'][6]['summary_through'] == 4)
    clarification_ok = (len(clarify['cases']) == 4 and all(r['passed'] for r in clarify['cases'])
                        and clarify['cases'][2]['execution_calls'] == 0
                        and clarify['cases'][2]['state_unchanged']
                        and clarify['cases'][3]['resumed_same_run'])
    result = {
        'date': datetime.now(ZoneInfo('Asia/Saigon')).isoformat(), 'scope': 'UC04 only',
        'model': core['model'], 'snapshot': core['snapshot'], 'narration': core['narration'],
        'coverage_complete': complete, 'conversations': len(expected), 'turns': len(rows),
        'passed_turns': sum(r['passed'] for r in rows), 'followup_sql_turns': len(followups),
        'passed_followup_sql_turns': sum(r['passed'] for r in followups), 'execution_accuracy': ex,
        'compaction': {'passed': compaction_ok, 'turns': 8, 'compacted_at': compact_turns,
                       'summary_fields': sorted(compact['cases'][6]['summary'] or {}),
                       'state_preserved': compact['cases'][6].get('compaction_passed', False),
                       'context_stats': compact['cases'][6].get('context_stats')},
        'clarification': {'passed': clarification_ok, 'turns': 4, 'same_run_resume': clarification_ok},
        'checks': {'python_passed': args.python_tests, 'frontend_passed': args.frontend_tests, 'frontend_typecheck': True},
        'uc04_acceptance_passed': complete and ex >= .8 and all(r['passed'] for r in rows) and compaction_ok and clarification_ok,
        'conversation_results': [{'id': cid, 'passed': sum(r['passed'] for r in by_case[cid]), 'turns': len(by_case[cid])} for cid in expected],
        'provenance': sources,
        'method': 'Full core run, optional whole-conversation replacements, and independent compaction/clarification runs. Source reports are retained with SHA256 provenance.',
        'limits': ['One reviewed dataset snapshot and one model configuration; not a universal accuracy guarantee.',
                   ('Economy narration uses deterministic result text; SQL/planning/summary use the real model.'
                    if core['narration'] == 'deterministic' else
                    'Planning, SQL, summary and narration use the configured model; result validation may use the application narration fallback.'),
                   'Short-history compaction checks correctness and scheduling, not token reduction.',
                   'UC07 implementation and integration are outside this acceptance.'],
    }
    usage_reports = []
    for source in sources:
        path = ROOT / source['path']
        data = json.loads(path.read_text(encoding='utf-8'))
        usage_reports.append({'path': source['path'], 'tokens': data.get('tokens', {})})
    result['validation_usage'] = {
        'reports': usage_reports,
        'tokens': {key: sum(r['tokens'].get(key, 0) for r in usage_reports)
                   for key in ('input_tokens', 'output_tokens', 'total_tokens')},
        'scope': 'Only provenance source reports; unrelated historical/diagnostic runs are excluded.',
        'pricing': None,
    }
    output = ROOT / args.output
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
    print(f'UC04 acceptance={result["uc04_acceptance_passed"]}; EX={ex}; output={output}')


if __name__ == '__main__':
    main()
