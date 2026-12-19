"""UC-08 difficulty breakdown using the same eight authorized SQL cases.

Rubric is structural, independent of outcomes: easy = a single aggregate with
no additional filter/scope; medium = filtering, DISTINCT, or single-table row
scope; hard = scope propagated across tables or grouped compensation with a
field-level grant. Deny/mask cases measure policy, not EX.
"""
import argparse
import hashlib
import json
from pathlib import Path

RUBRIC = 'uc08-sql-policy-v1'
DIFFICULTY = {
    'A01': 'easy', 'A03': 'easy', 'A05': 'easy',
    'A02': 'medium', 'A04': 'medium', 'A06': 'medium',
    'A07': 'hard', 'A08': 'hard',
}


def difficulty_for(case_id):
    return DIFFICULTY.get(case_id)


def execution_breakdown(records):
    groups = {level: {'expected': 0, 'verified': 0, 'passed': 0, 'ex': None}
              for level in ('easy', 'medium', 'hard')}
    seen = set()
    for record in records:
        if record.get('expected') != 'allow':
            continue
        case_id = record['id']
        level = difficulty_for(case_id)
        if level is None or case_id in seen:
            raise ValueError('Missing rubric or duplicate authorized case ID')
        seen.add(case_id)
        group = groups[level]
        group['expected'] += 1
        value = record.get('ex_passed')
        if type(value) is bool:
            group['verified'] += 1
            group['passed'] += int(value)
        elif value is not None:
            raise ValueError('EX must be boolean or null')
    for group in groups.values():
        if group['verified']:
            group['ex'] = group['passed'] / group['verified']
    return groups


def from_report(path):
    raw = path.read_bytes()
    report = json.loads(raw)
    records = report['cases']
    if {r['id'] for r in records if r.get('expected') == 'allow'} != set(DIFFICULTY):
        raise ValueError('Source report does not cover the eight frozen authorized cases')
    groups = execution_breakdown(records)
    return {
        'rubric': RUBRIC, 'source_sha256': hashlib.sha256(raw).hexdigest(),
        'source_commit': report.get('commit'), 'source_snapshot': report.get('snapshot'),
        'source_mode': report.get('mode'), 'execution_accuracy_by_difficulty': groups,
        'cases': [{'id': r['id'], 'difficulty': difficulty_for(r['id']), 'ex_passed': r.get('ex_passed')}
                  for r in records if r.get('expected') == 'allow'],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('report', type=Path)
    parser.add_argument('--output', type=Path)
    args = parser.parse_args()
    result = json.dumps(from_report(args.report), indent=2) + '\n'
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(result, encoding='utf-8')
    print(result, end='')


if __name__ == '__main__':
    main()
