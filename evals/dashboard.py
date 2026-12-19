"""Publish the dashboard's metadata-only projection of a runner report."""
from datetime import datetime, timezone
from hashlib import sha256
from uuid import UUID, uuid4

from pydantic import ValidationError

from analytics_backend.evaluation_dashboard import MAX_CASE_SPANS, MAX_FILE, Case, ReviewEvidence, Snapshot, directory
from analytics_backend.observability import clean_span, numeric, usage


SUPPORTED_UCS = ('UC-01', 'UC-02', 'UC-03', 'UC-04', 'UC-05', 'UC-06', 'UC-07', 'UC-08', 'UC-09', 'UC-11', 'FULL')


def _normalize_mode(raw_mode):
    if raw_mode in ('offline', 'live', 'postgres'):
        return raw_mode
    if raw_mode in ('integrated', 'full', 'db'):
        return 'postgres'
    if raw_mode in ('retrieval', 'api', 'e2e'):
        return 'live'
    return 'offline'


def _uc11_trace(raw):
    checks = raw.get('checks')
    if not isinstance(checks, dict):
        return []
    spans = []
    mapping = (
        ('scope', 'uc11.scope'),
        ('gold', 'uc11.kpis'),
        ('events', 'uc11.events'),
        ('recall', 'uc11.events'),
        ('schema', 'uc11.verify'),
    )
    for key, stage in mapping:
        if key in checks:
            span = {'stage': stage}
            if not checks[key]:
                span['error_code'] = 'EVAL_ERROR'
            spans.append(span)
    if raw.get('latency_ms') is not None:
        spans.append({'stage': 'finished', 'duration_ms': raw['latency_ms']})
    return spans


def convert(report, uc, version):
    if uc not in SUPPORTED_UCS:
        raise ValueError(f'Unsupported evaluation suite: {uc}')
    suite = uc.replace('-', '')
    dataset = report.get('snapshot')
    if uc == 'FULL':
        mode = 'mixed'
        suite = 'FULL'
    elif uc == 'UC-01':
        mode = 'postgres'
        dataset = report.get('dataset_snapshot')
        if report['suite'] in ('full', 'smoke'):
            suite += '-' + report['suite']
    elif uc == 'UC-02':
        mode = 'live'
        dataset = report.get('knowledge_version') or report.get('knowledge_snapshot')
    elif uc == 'UC-04':
        mode = 'postgres'
        suite += '-full' if report['coverage_complete'] else '-smoke'
    elif uc == 'UC-05':
        mode = 'postgres'
        suite += '-full'
    elif uc == 'UC-06' and report.get('dataset_snapshot'):
        mode = 'postgres'
        dataset = report['dataset_snapshot']
        suite += '-full' if report.get('suite') == 'full' else '-smoke'
    elif uc == 'UC-11':
        raw_mode = report.get('mode', 'offline')
        mode = _normalize_mode(raw_mode)
        suite += '-full' if raw_mode == 'integrated' else f'-{mode}'
    else:
        mode = _normalize_mode(report.get('mode'))
        if report.get('suite') in ('full', 'smoke'):
            suite += '-' + report['suite']

    raw_cases = report.get('cases') if isinstance(report.get('cases'), list) else report.get('results') or []
    if uc == 'UC-02' and not raw_cases and isinstance(report.get('case_results'), dict):
        by_strategy = report['case_results']
        raw_cases = by_strategy.get('hybrid') or next(iter(by_strategy.values()), [])

    cases = []
    for index, raw in enumerate(raw_cases, start=1):
        if raw.get('skipped'):
            continue
        case_id = str(raw.get('id') or raw.get('case_id') or f'case-{index}')
        passed = raw.get('passed') is True or raw.get('status') == 'passed'
        ex = None
        review = None
        tokens = None
        latency = raw.get('duration_ms') if raw.get('duration_ms') is not None else raw.get('latency_ms')
        if latency is None and raw.get('seconds') is not None:
            latency = round(float(raw['seconds']) * 1000, 2)
        if uc == 'UC-01':
            if 'ex_passed' in raw:
                ex = raw['ex_passed']
            elif raw.get('gold_row_count') is not None or (
                report['suite'] == 'full' and raw.get('difficulty') in ('easy', 'medium', 'hard')
            ):
                # Full legacy reports scored these cases against gold, including failed executions.
                ex = passed
        elif uc == 'UC-02':
            passed = (
                'error_code' not in raw
                and raw.get('answer_passed') is not False
                and raw.get('unknown_clarification_passed', raw.get('unknown_abstention_passed')) is not False
                and raw.get('recall_hit_at_5') is not False
            )
        elif uc == 'UC-03':
            if 'passed' not in raw:
                passed = bool(
                    raw.get('chart_correct')
                    and raw.get('axes_correct')
                    and raw.get('chart_valid')
                    and raw.get('claim_count_ok')
                    and raw.get('caveat_ok')
                    and raw.get('claims_verified') == raw.get('claims_published')
                )
            if isinstance(raw.get('input_tokens'), int) and isinstance(raw.get('output_tokens'), int):
                tokens = raw['input_tokens'] + raw['output_tokens']
        elif uc == 'UC-04':
            case_id = f"{raw['conversation']}-{raw['turn']}"
            if raw['expected'] == 'sql' and raw.get('followup'):
                ex = passed
            if raw.get('usage_complete') is True:
                tokens = raw.get('tokens', {}).get('total_tokens')
        elif uc == 'UC-06':
            if isinstance(raw.get('with_review'), dict):
                reviewed = raw['with_review']
                ex = reviewed.get('ex')
                passed = ex is True
                latency = reviewed.get('latency_ms', latency)
                total_tokens = (reviewed.get('tokens') or {}).get('total_tokens')
                tokens = total_tokens if isinstance(total_tokens, int) else None
            else:
                predicted = raw.get('predicted')
                passed = predicted is not None and predicted == raw['expected'] and raw.get('source') != 'unavailable'
                try:
                    review = ReviewEvidence(expected=raw['expected'], predicted=predicted,
                                            source=raw.get('source'), expected_category=raw.get('expected_category'),
                                            observed_categories=raw.get('observed_categories', []))
                except ValidationError:
                    # Earlier reports may predate the allowlisted Reviewer fields.
                    pass
        elif uc == 'UC-11':
            checks = raw.get('checks') or {}
            if mode == 'postgres' and 'gold' in checks:
                ex = bool(checks['gold']) and bool(checks.get('replay', True))
            usage_tokens = (raw.get('usage') or {}).get('tokens') or {}
            if isinstance(usage_tokens.get('total_tokens'), int):
                tokens = usage_tokens['total_tokens']
        else:
            ex = raw.get('ex_passed') if mode != 'offline' else None
        trace = raw.get('trace') or []
        trace_truncated = bool(raw.get('trace_truncated', False))
        if not trace and uc == 'UC-06' and isinstance(raw.get('with_review'), dict):
            trace = raw['with_review'].get('trace') or []
            trace_truncated = bool(raw['with_review'].get('trace_truncated', False))
        if not trace:
            if uc == 'UC-11':
                trace = _uc11_trace(raw)
            elif uc == 'UC-03':
                trace = [{'stage': 'uc03_select'}, {'stage': 'uc03_report', **({'duration_ms': latency} if latency is not None else {})}]
            elif uc == 'UC-05':
                trace = [{'stage': 'uc05.plan'}, {'stage': 'uc05_finished' if passed else 'uc05_error', **({'duration_ms': latency} if latency is not None else {})}]
            elif uc in ('UC-02', 'UC-07') and latency is not None:
                trace = [{'stage': 'eval_case', 'duration_ms': latency}]
        cases.append(Case(id=case_id, uc=uc, passed=passed, ex_passed=ex, latency_ms=latency, tokens=tokens,
                          review=review, trace=trace[:MAX_CASE_SPANS],
                          trace_truncated=trace_truncated or len(trace) > MAX_CASE_SPANS))

    if not cases:
        raise ValueError('The report contains no scored cases')
    ts = report.get('timestamp')
    created_at = datetime.fromisoformat(ts.replace('Z', '+00:00')) if isinstance(ts, str) else datetime.now(timezone.utc)
    return Snapshot(schema_version=1, id=uuid4(), version=version,
                    created_at=created_at,
                    mode=mode, suite=suite, cases=cases,
                    dataset_snapshot=sha256(dataset.encode()).hexdigest() if dataset else None)


def publish(report, uc, settings, *, version=None, snapshot_id=None):
    snapshot = convert(report, uc, version or report.get('commit') or 'unknown')
    if snapshot_id is not None:
        snapshot.id = UUID(str(snapshot_id))
    payload = snapshot.model_dump_json(exclude_defaults=True).encode('utf-8')
    if len(payload) > MAX_FILE:
        raise ValueError('Dashboard snapshot exceeds the file size limit')
    root = directory(settings)
    root.mkdir(parents=True, exist_ok=True)
    path = root / f'{snapshot.id}.json'
    temporary = path.with_suffix('.tmp')
    temporary.write_bytes(payload)
    temporary.replace(path)
    print(f'Published {snapshot.id}: {snapshot.suite}, {len(snapshot.cases)} cases, {snapshot.mode}, {snapshot.version}')


def _estimate_cost_vnd(raw_case, settings):
    """Do not present partial/missing token capture as a complete case estimate."""
    if raw_case.get('cost_vnd') is not None:
        return numeric(raw_case['cost_vnd'])
    trace = raw_case.get('trace') or []
    if raw_case.get('trace_truncated') or len(trace) > MAX_CASE_SPANS:
        return None
    if any(not isinstance(span, dict) for span in trace):
        return None
    spans = [clean_span(span) for span in trace]
    observed = usage(spans, settings)
    cost = observed['estimated_cost_vnd']
    if cost is None:
        return None
    # Where a runner supplies aggregate tokens, require agreement with the trace.
    total = raw_case.get('tokens')
    if total is not None and observed['tokens']['total_tokens'] != total:
        return None
    return round(cost, 2) if numeric(cost) is not None else None


def publish_assembled_full(assembled_report, settings, *, version=None, snapshot_id=None):
    """Publish a unified FULL snapshot preserving each case's real UC for the existing /evaluations UI."""
    import re
    raw_cases = assembled_report.get('cases') or []
    cases = []
    seen = set()
    for index, raw in enumerate(raw_cases, start=1):
        uc = raw.get('uc', 'FULL')
        if uc not in SUPPORTED_UCS:
            uc = 'FULL'
        raw_id = re.sub(r'[^A-Za-z0-9_-]+', '_', str(raw.get('id') or f'case_{index}')).strip('_')[:40] or f'case_{index}'
        key = (uc, raw_id)
        if key in seen:
            suffix = f'_{index}'
            raw_id = (raw_id[: 40 - len(suffix)] + suffix)
            key = (uc, raw_id)
        seen.add(key)
        review = None
        if isinstance(raw.get('review'), dict):
            try:
                review = ReviewEvidence(**raw['review'])
            except ValidationError:
                review = None
        trace = raw.get('trace') or []
        cases.append(
            Case(
                id=raw_id,
                uc=uc,
                passed=bool(raw.get('passed')),
                ex_passed=raw.get('ex_passed'),
                latency_ms=raw.get('latency_ms'),
                tokens=raw.get('tokens'),
                cost_vnd=_estimate_cost_vnd(raw, settings),
                review=review,
                trace=trace[:MAX_CASE_SPANS],
                trace_truncated=bool(raw.get('trace_truncated', False) or len(trace) > MAX_CASE_SPANS),
            )
        )
    if not cases:
        raise ValueError('Assembled report contains no cases to publish')
    ts = assembled_report.get('assembled_at') or assembled_report.get('timestamp')
    created_at = datetime.fromisoformat(ts.replace('Z', '+00:00')) if isinstance(ts, str) else datetime.now(timezone.utc)
    dataset = assembled_report.get('dataset_snapshot')
    ver = version or assembled_report.get('commit') or 'unknown'
    if not re.fullmatch(r'(?:[0-9a-f]{7,40}|unknown)', ver):
        ver = 'unknown'
    snapshot = Snapshot(
        schema_version=1,
        id=UUID(str(snapshot_id)) if snapshot_id is not None else uuid4(),
        version=ver,
        created_at=created_at,
        mode='mixed',
        suite='FULL',
        cases=cases[:1000],
        dataset_snapshot=sha256(dataset.encode()).hexdigest() if dataset else None,
    )
    payload = snapshot.model_dump_json(exclude_defaults=True).encode('utf-8')
    if len(payload) > MAX_FILE:
        raise ValueError('Assembled dashboard snapshot exceeds the file size limit')
    root = directory(settings)
    root.mkdir(parents=True, exist_ok=True)
    path = root / f'{snapshot.id}.json'
    temporary = path.with_suffix('.tmp')
    temporary.write_bytes(payload)
    temporary.replace(path)
    print(f'Published FULL {snapshot.id}: {len(snapshot.cases)} cases across UCs, dataset={dataset or "none"}')
    return snapshot.id
