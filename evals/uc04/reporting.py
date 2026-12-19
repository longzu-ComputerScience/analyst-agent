"""Offline UC04 reporting. Never imports a provider or connects to a database."""
import argparse
import hashlib
import json
import math
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
METADATA = json.loads((Path(__file__).parent / 'question' / 'case_metadata.json').read_text(encoding='utf-8'))


def difficulty_for(case_id, turn):
    labels = METADATA['turn_difficulty'].get(case_id, [])
    return labels[turn-1] if 0 < turn <= len(labels) else None


def suite_fingerprint(cases):
    return hashlib.sha256(json.dumps({'cases': cases, 'metadata': METADATA},
        ensure_ascii=False, sort_keys=True).encode()).hexdigest()


def summarize(report, prices=None):
    rows = report['cases']
    followups = [r for r in rows if r['expected'] == 'sql' and r.get('followup')]
    def accuracy(items):
        return {'passed': sum(bool(r.get('passed')) for r in items), 'total': len(items),
                'ex': sum(bool(r.get('passed')) for r in items) / len(items) if items else None}
    groups = {}
    for row in followups:
        label = row.get('difficulty') or difficulty_for(row['conversation'], row['turn']) or 'unclassified'
        groups.setdefault(label, []).append(row)
    durations = [r['duration_ms'] for r in rows if isinstance(r.get('duration_ms'), (int, float))
                 and math.isfinite(r['duration_ms']) and r['duration_ms'] >= 0]
    token_keys = ('input_tokens', 'output_tokens', 'total_tokens')
    measured = [r for r in rows if r.get('usage_complete', True) and all(isinstance(r.get('tokens', {}).get(k), (int, float))
                                      and math.isfinite(r['tokens'][k]) and r['tokens'][k] >= 0 for k in token_keys)]
    totals = {k: sum(r['tokens'][k] for r in measured) for k in token_keys}
    cost = None
    if prices is not None:
        if any(not math.isfinite(prices[k]) or prices[k] < 0 for k in ('input', 'output')):
            raise ValueError('Prices must be finite and nonnegative')
        if len(measured) == len(rows) and rows:
            total = (totals['input_tokens'] * prices['input'] + totals['output_tokens'] * prices['output']) / 1_000_000
            cost = {'currency': prices.get('currency', 'USD'), 'estimated_total': total,
                    'estimated_mean_per_turn': total / len(rows), 'prices_per_million': prices,
                    'assumption': 'All reported tokens billed at supplied rates; cache discounts and router fees unknown.'}
    return {'turns': len(rows), 'followup_sql': accuracy(followups),
            'followup_sql_by_difficulty': {k: accuracy(v) for k, v in sorted(groups.items())},
            'difficulty_rubric': METADATA['version'],
            'latency_ms': {'measured_turns': len(durations), 'missing_turns': len(rows)-len(durations),
                           'mean': sum(durations)/len(durations) if durations else None},
            'tokens': {'measured_turns': len(measured), 'missing_turns': len(rows)-len(measured),
                       'total': totals, 'mean_per_measured_turn': {k: v/len(measured) if measured else None for k, v in totals.items()}},
            'cost': cost, 'cost_status': 'estimated' if cost is not None else 'not_estimated_missing_prices_or_usage'}


def compare(baseline, candidate, cases, prices=None):
    expected = {(c['id'], i) for c in cases for i in range(1, len(c['turns'])+1)}
    def complete(report):
        actual = [(r['conversation'], r['turn']) for r in report['cases']]
        return (report.get('coverage_complete') is True and len(actual) == len(set(actual))
                and set(actual) == expected and len(cases) >= 5
                and all(4 <= len(c['turns']) <= 6 for c in cases))
    fingerprint = suite_fingerprint(cases)
    comparable = (all(complete(r) and r.get('suite_fingerprint') == fingerprint for r in (baseline, candidate))
                  and baseline.get('snapshot') is not None and baseline.get('snapshot') == candidate.get('snapshot')
                  and all(r.get('evaluation_id') for r in (baseline, candidate))
                  and baseline['evaluation_id'] != candidate['evaluation_id'])
    before, after = summarize(baseline, prices), summarize(candidate, prices)
    def delta(a, b):
        return b-a if a is not None and b is not None else None
    return {'comparison_verified': comparable,
            'status': 'two_complete_same_suite_runs' if comparable else 'insufficient_full_run_or_fingerprint_evidence',
            'baseline': before, 'candidate': after,
            'configuration': {k: {'baseline': baseline.get(k), 'candidate': candidate.get(k)}
                              for k in ('model', 'snapshot', 'narration', 'commit')},
            'provisional_deltas': {'followup_ex': delta(before['followup_sql']['ex'], after['followup_sql']['ex']),
                'mean_latency_ms': delta(before['latency_ms']['mean'], after['latency_ms']['mean']),
                'mean_tokens': delta(before['tokens']['mean_per_measured_turn']['total_tokens'],
                                     after['tokens']['mean_per_measured_turn']['total_tokens'])}}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--report', required=True, help='Raw runner report, not the merged acceptance report')
    parser.add_argument('--candidate', help='Second complete runner report for before/after comparison')
    parser.add_argument('--cases', default='evals/uc04/question/conversations.jsonl')
    parser.add_argument('--output', required=True)
    parser.add_argument('--input-price-per-million', type=float)
    parser.add_argument('--output-price-per-million', type=float)
    parser.add_argument('--currency', default='USD')
    parser.add_argument('--change-note', default='')
    args = parser.parse_args()
    if (args.input_price_per_million is None) != (args.output_price_per_million is None):
        parser.error('Supply both input and output prices, or neither')
    prices = None if args.input_price_per_million is None else {
        'input': args.input_price_per_million, 'output': args.output_price_per_million, 'currency': args.currency}
    report = json.loads((ROOT / args.report).read_text(encoding='utf-8'))
    result = {'scope': 'offline_summary_no_model_calls', 'source': args.report,
              'metrics': summarize(report, prices), 'change_note': args.change_note}
    if args.candidate:
        candidate = json.loads((ROOT / args.candidate).read_text(encoding='utf-8'))
        cases = [json.loads(line) for line in (ROOT / args.cases).read_text(encoding='utf-8').splitlines() if line.strip()]
        result['comparison'] = compare(report, candidate, cases, prices)
        result['candidate_source'] = args.candidate
    path = ROOT / args.output
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
    print(f'Offline report written: {path}; model calls=0')


if __name__ == '__main__':
    main()
