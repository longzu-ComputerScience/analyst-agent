"""Compare UC-01 EX on metric-definition cases with UC-02 context off/on."""
import argparse
import json
import statistics
from datetime import datetime, timezone
from pathlib import Path

from evals.checkpoint import is_infra_error


def load_report(target: Path) -> dict:
    path = Path(target)
    if path.is_file():
        return json.loads(path.read_text(encoding='utf-8'))
    reports = sorted(path.glob('full-*.json'), key=lambda item: item.stat().st_mtime)
    if not reports:
        raise ValueError(f'No full benchmark report found in {path}')
    return json.loads(reports[-1].read_text(encoding='utf-8'))


def load_metric_cases(report: dict) -> dict[str, dict]:
    """Extract metric_definition cases from either a tag-filtered report or a full UC-01 report."""
    cases = report.get('cases') or []
    if report.get('tag_filter') == ['metric_definition']:
        return {case['id']: case for case in cases}
    filtered = {
        case['id']: case
        for case in cases
        if 'metric_definition' in (case.get('tags') or [])
    }
    if not filtered:
        raise ValueError('Report does not contain metric_definition cases')
    return filtered


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--without', type=Path, required=True, help='JSON report file or folder for no-semantic-context run')
    parser.add_argument('--with-context', type=Path, required=True, help='JSON report file (e.g. uc01-full.json) or folder for semantic-context run')
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    before, after = load_report(args.without), load_report(args.with_context)
    left, right = load_metric_cases(before), load_metric_cases(after)
    if before.get('dataset_snapshot') != after.get('dataset_snapshot') or before.get('schema_version') != after.get('schema_version'):
        parser.error('EX comparison reports use different dataset/schema snapshots')
    if before.get('model') and after.get('model') and before.get('model') != after.get('model'):
        parser.error('EX comparison reports use different models')
    if before.get('transport') and after.get('transport') and before.get('transport') != after.get('transport'):
        parser.error('EX comparison reports use different transports')
    if before.get('semantic_context_enabled') or not after.get('semantic_context_enabled'):
        parser.error('Expected semantic context off in baseline and on in comparison')
    if set(left) != set(right) or len(left) < 5:
        parser.error('The two runs must contain the same metric-definition cases (at least five)')

    infra_off = [k for k in left if is_infra_error(left[k]) or left[k].get('ex_passed') is None]
    infra_on = [k for k in right if is_infra_error(right[k]) or right[k].get('ex_passed') is None]
    if infra_off or infra_on:
        parser.error(
            f'Cannot score UC-02 EX delta with infra/unmeasured cases: '
            f'off={len(infra_off)}, on={len(infra_on)}'
        )

    ex_off = statistics.mean(bool(left[key]['ex_passed']) for key in left)
    ex_on = statistics.mean(bool(right[key]['ex_passed']) for key in right)
    result = {
        'suite': 'uc02-ex-semantic-context',
        'timestamp': datetime.now(timezone.utc).isoformat(),
        'dataset_snapshot': before['dataset_snapshot'],
        'schema_version': before['schema_version'],
        'knowledge_release': after.get('knowledge_release'),
        'model': after.get('model'),
        'reused_with_context_from_full': after.get('tag_filter') is None,
        'completeness': 'complete',
        'case_count': len(left),
        'execution_accuracy_without_semantic_context': ex_off,
        'execution_accuracy_with_semantic_context': ex_on,
        'improvement_percentage_points': round((ex_on - ex_off) * 100, 2),
        'target_percentage_points': 15,
        'target_met': ex_on - ex_off >= 0.15,
        'cases': [
            {
                'id': key,
                'ex_without_context': left[key]['ex_passed'],
                'ex_with_context': right[key]['ex_passed'],
            }
            for key in sorted(left)
        ],
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(f"UC-02 paired EX: off={ex_off:.1%}, on={ex_on:.1%}, delta={result['improvement_percentage_points']}pp")
    return 0 if result['target_met'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
