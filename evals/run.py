"""Modular, resumable, fingerprint-safe Full Eval orchestrator and report assembler."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from analytics_backend.config import ROOT as PROJECT_ROOT, Settings
from evals.checkpoint import TEMPFAIL_QUOTA, is_infra_error
from evals.dashboard import convert, publish_assembled_full

ROOT = PROJECT_ROOT
RUNS_DIR = ROOT / 'evals' / 'runs'
PYTHONPATH = os.pathsep.join((str(ROOT / 'backend' / 'src'), str(ROOT / 'db-tools' / 'src'), str(ROOT)))

# Scientific/behavioral settings only — credentials (API keys) and hostnames are
# intentionally excluded so rotating keys on quota exhaustion preserves --resume.
CONFIG_KEYS = (
    'AGENT_MODEL',
    'AGENT_ENDPOINT',
    'UC02_CHAT_MODEL',
    'UC02_CHAT_ENDPOINT',
    'EMBEDDING_MODEL',
    'EMBEDDING_ENDPOINT',
    'EMBEDDING_DIMENSIONS',
    'UC02_RERANKER_MODEL',
    'MCP_DEMO_USER_ID',
    'UC02_ENABLED',
    'UC02_SQL_CONTEXT_ENABLED',
    'UC02_INDEXER_ENABLED',
    'MCP_EXECUTOR_ENABLED',
    'UC07_COST_THRESHOLD',
    'UC07_SCAN_ROWS_THRESHOLD',
)

GROUP_ORDER = ('free', 'core', 'semantic-review', 'agents')


def config_fingerprint() -> str:
    values = {key: os.environ[key] for key in CONFIG_KEYS if key in os.environ}
    env_file = ROOT / '.env'
    if env_file.exists():
        for raw_line in env_file.read_text(encoding='utf-8').splitlines():
            line = raw_line.strip()
            if not line or line.startswith('#') or '=' not in line:
                continue
            key, value = line.split('=', 1)
            if key.strip() in CONFIG_KEYS and key.strip() not in values:
                values[key.strip()] = value.strip().strip('"').strip("'")
    return hashlib.sha256(json.dumps(values, sort_keys=True).encode()).hexdigest()


def digest(paths) -> str:
    value = hashlib.sha256()
    for path in paths:
        source = Path(path)
        source = source if source.is_absolute() else ROOT / source
        if not source.exists():
            value.update((source.as_posix() + ':MISSING').encode())
            continue
        files = (
            sorted(
                file_path
                for file_path in source.rglob('*')
                if file_path.is_file() and '__pycache__' not in file_path.parts
            )
            if source.is_dir()
            else [source]
        )
        for file_path in files:
            value.update(file_path.as_posix().encode())
            value.update(file_path.read_bytes())
    return value.hexdigest()


def git_commit() -> str:
    try:
        return subprocess.run(
            ['git', 'rev-parse', 'HEAD'], cwd=ROOT, capture_output=True, text=True, check=True
        ).stdout.strip()
    except Exception:
        return 'unknown'


def _latest_json(folder: Path, pattern: str = '*.json') -> Path | None:
    if not folder.exists():
        return None
    matches = sorted(folder.glob(pattern), key=lambda p: p.stat().st_mtime)
    return matches[-1] if matches else None


def make_tasks(args, run_dir: Path):
    """Build task definitions with isolated outputs under evals/runs/<run_id>/."""
    env = dict(os.environ, PYTHONPATH=PYTHONPATH)
    reports_dir = run_dir / 'reports'
    reports_dir.mkdir(parents=True, exist_ok=True)
    uc01_gold = ROOT / '_local/artifacts/uc01/gold' / (args.dataset_snapshot or 'unspecified')
    uc04_gold = ROOT / '_local/artifacts/uc04/gold' / (args.uc04_snapshot or args.dataset_snapshot or 'unspecified')
    uc01_full_report = reports_dir / 'uc01-full.json'
    uc02_off_report = reports_dir / 'uc02-ex-without-semantic.json'
    uc02_on_report = uc01_full_report if not args.no_reuse else reports_dir / 'uc02-ex-with-semantic.json'

    def add(name, group, uc, command, inputs, *, report_file=None, report_dir=None, report_glob='*.json',
            supports_checkpoint=False, live_provider=False, junit=False):
        return {
            'name': name,
            'group': group,
            'uc': uc,
            'command': command,
            'inputs': list(inputs),
            'report_file': report_file,
            'report_dir': report_dir,
            'report_glob': report_glob,
            'supports_checkpoint': supports_checkpoint,
            'live_provider': live_provider,
            'junit': junit,
        }

    tasks = [
        # --- Group 0: free (offline / DB-only / pytest — 0 LLM calls) ---
        add(
            'uc01-repair-loop', 'free', 'UC-01',
            [sys.executable, '-m', 'pytest', '-q', 'backend/tests/test_agent.py',
             '-k', 'controlled_correction_suite', f'--junitxml={reports_dir / "uc01-repair.xml"}'],
            ['backend/tests/test_agent.py', 'evals/uc01/questions/correction_eval.jsonl',
             'backend/src/analytics_backend/agents/text_to_sql'],
            report_file=reports_dir / 'uc01-repair.xml', junit=True,
        ),
        add(
            'uc02-revision', 'free', 'UC-02',
            [sys.executable, '-m', 'pytest', '-q', 'tests/test_knowledge_revision.py',
             f'--junitxml={reports_dir / "uc02-revision.xml"}'],
            ['tests/test_knowledge_revision.py', 'backend/src/analytics_backend/retrieval'],
            report_file=reports_dir / 'uc02-revision.xml', junit=True,
        ),
        add(
            'uc03-offline', 'free', 'UC-03',
            [sys.executable, '-m', 'evals.uc03.runner', '--mode', 'offline',
             '--output', str(reports_dir / 'uc03-offline.json')],
            ['evals/uc03/runner.py', 'evals/uc03/cases.jsonl', 'evals/uc03/adverse.py',
             'backend/src/analytics_backend/agents/insights'],
            report_file=reports_dir / 'uc03-offline.json',
        ),
        add(
            'uc05-live', 'free', 'UC-05',
            [sys.executable, '-m', 'evals.uc05.runner', '--out', str(reports_dir / 'uc05.json')],
            ['evals/uc05/runner.py', 'evals/uc05/cases.jsonl',
             'backend/src/analytics_backend/agents/root_cause',
             'backend/src/analytics_backend/agents/text_to_sql', 'db-tools/src/analytics_db_tools'],
            report_file=reports_dir / 'uc05.json',
        ),
        add(
            'uc06-reviewer-offline', 'free', 'UC-06',
            [sys.executable, '-m', 'evals.uc06.runner', '--mode', 'offline',
             '--output', str(reports_dir / 'reviewer-offline')],
            ['evals/uc06/runner.py', 'evals/uc06/cases.jsonl',
             'backend/src/analytics_backend/agents/reviewer'],
            report_dir=reports_dir / 'reviewer-offline', report_glob='uc06-offline-*.json',
        ),
        add(
            'uc07-cost-runtime', 'free', 'UC-07',
            [sys.executable, '-m', 'evals.uc07.run', '--execute', '--repeats', '3',
             '--output', str(reports_dir / 'uc07')],
            ['evals/uc07/run.py', 'evals/uc07/queries.jsonl', 'db-tools/src/analytics_db_tools'],
            report_file=reports_dir / 'uc07' / 'report.json',
        ),
        add(
            'uc07-workflow', 'free', 'UC-07',
            [sys.executable, '-m', 'pytest', '-q', 'tests/test_tools_postgres.py',
             '-k', 'not test_uc07_eval_runner_executes_all_sample_queries',
             f'--junitxml={reports_dir / "uc07-workflow.xml"}'],
            ['tests/test_tools_postgres.py', 'db-tools/src/analytics_db_tools'],
            report_file=reports_dir / 'uc07-workflow.xml', junit=True,
        ),
        add(
            'uc08-policy-postgres', 'free', 'UC-08',
            [sys.executable, '-m', 'evals.uc08.runner', '--mode', 'postgres',
             '--snapshot', args.dataset_snapshot or '',
             '--output', str(reports_dir / 'uc08')],
            ['evals/uc08/runner.py', 'evals/uc08/reporting.py', 'evals/uc08/cases.jsonl',
             'db-tools/src/analytics_db_tools', 'policies'],
            report_dir=reports_dir / 'uc08', report_glob='report-*.json',
        ),
        add(
            'uc09-mcp-client', 'free', 'UC-09',
            [sys.executable, 'scripts/mcp_client_demo.py', '--sql', 'SELECT region_name FROM regions LIMIT 3'],
            ['scripts/mcp_client_demo.py', 'db-tools/src/analytics_db_tools'],
        ),
        add(
            'uc09-mcp-contract-eval', 'free', 'UC-09',
            [sys.executable, '-m', 'pytest', '-q', 'tests/test_uc09_eval.py',
             f'--junitxml={reports_dir / "uc09.xml"}'],
            ['tests/test_uc09_eval.py', 'db-tools/src/analytics_db_tools',
             'backend/src/analytics_backend/mcp_client'],
            report_file=reports_dir / 'uc09.xml', junit=True,
        ),
        add(
            'uc11-offline', 'free', 'UC-11',
            [sys.executable, '-m', 'evals.uc11.runner', '--mode', 'offline',
             '--output', (reports_dir / 'uc11-offline.json').as_posix()],
            ['evals/uc11/runner.py', 'evals/uc11/question/cases.jsonl',
             'backend/src/analytics_backend/retrieval', 'backend/src/analytics_backend/agents/business_report'],
            report_file=reports_dir / 'uc11-offline.json',
        ),

        # --- Group 1: core (UC-01 full + 6 safety attacks) ---
        add(
            'uc01-full', 'core', 'UC-01',
            [sys.executable, '-m', 'evals.uc01.runner', '--suite', 'full',
             '--snapshot', args.dataset_snapshot or '',
             '--gold-dir', str(uc01_gold),
             '--knowledge-release', args.knowledge_snapshot,
             '--report-path', str(uc01_full_report)],
            ['evals/uc01/runner.py', 'evals/uc01/questions/full_benchmark.jsonl',
             'backend/src/analytics_backend/agents/text_to_sql', 'backend/src/analytics_backend/retrieval',
             'backend/src/analytics_backend/config.py', 'db-tools/src/analytics_db_tools', uc01_gold],
            report_file=uc01_full_report, supports_checkpoint=True, live_provider=True,
        ),
        add(
            'uc01-attacks', 'core', 'UC-01',
            [sys.executable, '-m', 'evals.uc01.runner', '--suite', 'attacks',
             '--snapshot', args.dataset_snapshot or '',
             '--report-path', str(reports_dir / 'uc01-attacks.json')],
            ['evals/uc01/runner.py', 'evals/uc01/questions/attacks.jsonl',
             'backend/src/analytics_backend/agents/text_to_sql', 'backend/src/analytics_backend/retrieval',
             'backend/src/analytics_backend/config.py', 'db-tools/src/analytics_db_tools'],
            report_file=reports_dir / 'uc01-attacks.json', supports_checkpoint=True, live_provider=True,
        ),

        # --- Group 2: semantic-review (UC-02 + UC-06 with safe baseline reuse) ---
        add(
            'uc02-retrieval', 'semantic-review', 'UC-02',
            [sys.executable, '-m', 'evals.uc02.runner',
             '--cases', 'evals/uc02/questions/retrieval.jsonl',
             '--strategies', args.uc02_strategies,
             '--knowledge-snapshot', args.knowledge_snapshot,
             '--report-path', str(reports_dir / 'uc02-retrieval.json')],
            ['evals/uc02/runner.py', 'evals/uc02/questions/retrieval.jsonl',
             'backend/src/analytics_backend/retrieval', 'backend/src/analytics_backend/config.py'],
            report_file=reports_dir / 'uc02-retrieval.json', supports_checkpoint=True, live_provider=True,
        ),
        add(
            'uc02-ex-without-semantic', 'semantic-review', 'UC-02',
            [sys.executable, '-m', 'evals.uc01.runner', '--suite', 'full', '--tag', 'metric_definition',
             '--snapshot', args.dataset_snapshot or '',
             '--gold-dir', str(uc01_gold),
             '--no-semantic-context',
             '--report-path', str(uc02_off_report)],
            ['evals/uc01/runner.py', 'evals/uc01/questions/full_benchmark.jsonl',
             'backend/src/analytics_backend/agents/text_to_sql', 'db-tools/src/analytics_db_tools', uc01_gold],
            report_file=uc02_off_report, supports_checkpoint=True, live_provider=True,
        ),
    ]

    if args.no_reuse:
        tasks.append(
            add(
                'uc02-ex-with-semantic', 'semantic-review', 'UC-02',
                [sys.executable, '-m', 'evals.uc01.runner', '--suite', 'full', '--tag', 'metric_definition',
                 '--snapshot', args.dataset_snapshot or '',
                 '--gold-dir', str(uc01_gold),
                 '--require-semantic-context',
                 '--knowledge-release', args.knowledge_snapshot,
                 '--report-path', str(uc02_on_report)],
                ['evals/uc01/runner.py', 'evals/uc01/questions/full_benchmark.jsonl',
                 'backend/src/analytics_backend/agents/text_to_sql',
                 'backend/src/analytics_backend/retrieval', 'db-tools/src/analytics_db_tools', uc01_gold],
                report_file=uc02_on_report, supports_checkpoint=True, live_provider=True,
            )
        )

    tasks.extend([
        add(
            'uc02-ex-delta', 'semantic-review', 'UC-02',
            [sys.executable, '-m', 'evals.uc02.compare_ex',
             '--without', str(uc02_off_report),
             '--with-context', str(uc02_on_report),
             '--output', str(reports_dir / 'uc02-ex-delta.json')],
            ['evals/uc02/compare_ex.py', uc02_off_report, uc02_on_report],
            report_file=reports_dir / 'uc02-ex-delta.json',
        ),
        add(
            'uc06-reviewer-live', 'semantic-review', 'UC-06',
            [sys.executable, '-m', 'evals.uc06.runner', '--mode', 'live',
             '--output', str(reports_dir / 'reviewer-live')],
            ['evals/uc06/runner.py', 'evals/uc06/cases.jsonl',
             'backend/src/analytics_backend/agents/reviewer'],
            report_dir=reports_dir / 'reviewer-live', report_glob='uc06-live-*.json', live_provider=True,
        ),
        add(
            'uc06-ex-full-paired', 'semantic-review', 'UC-06',
            [sys.executable, '-m', 'evals.uc06.compare', '--suite', 'full',
             '--snapshot', args.dataset_snapshot or '',
             '--knowledge-release', args.knowledge_snapshot,
             *(['--baseline-from', str(uc01_full_report)] if not args.no_reuse else []),
             '--report-path', str(reports_dir / 'uc06-ex-full-paired.json')],
            ['evals/uc06/compare.py', 'evals/uc01/questions/full_benchmark.jsonl',
             'backend/src/analytics_backend/agents/reviewer',
             'backend/src/analytics_backend/agents/text_to_sql',
             'backend/src/analytics_backend/retrieval', 'db-tools/src/analytics_db_tools', uc01_gold],
            report_file=reports_dir / 'uc06-ex-full-paired.json', supports_checkpoint=True, live_provider=True,
        ),

        # --- Group 3: agents (UC-03 live, UC-04, UC-11 live) ---
        add(
            'uc03-live', 'agents', 'UC-03',
            [sys.executable, '-m', 'evals.uc03.runner', '--mode', 'live',
             '--output', str(reports_dir / 'uc03-live.json')],
            ['evals/uc03/runner.py', 'evals/uc03/cases.jsonl', 'evals/uc03/adverse.py',
             'backend/src/analytics_backend/agents/insights'],
            report_file=reports_dir / 'uc03-live.json', live_provider=True,
        ),
        add(
            'uc04-conversations', 'agents', 'UC-04',
            [sys.executable, '-m', 'evals.uc04.runner',
             '--snapshot', args.uc04_snapshot or args.dataset_snapshot or '',
             '--gold-dir', str(uc04_gold),
             '--economy',
             '--output', str(reports_dir / 'uc04')],
            ['evals/uc04/runner.py', 'evals/uc04/question/conversations.jsonl',
             'backend/src/analytics_backend/memories', 'backend/src/analytics_backend/agents/text_to_sql',
             'backend/src/analytics_backend/api', 'backend/src/analytics_backend/worker.py',
             'db-tools/src/analytics_db_tools', uc04_gold],
            report_dir=reports_dir / 'uc04', report_glob='report-*.json', live_provider=True,
        ),
        add(
            'uc04-compaction', 'agents', 'UC-04',
            [sys.executable, '-m', 'evals.uc04.runner',
             '--snapshot', args.uc04_snapshot or args.dataset_snapshot or '',
             '--gold-dir', str(uc04_gold),
             '--suite', 'compaction',
             '--economy',
             '--output', str(reports_dir / 'uc04-compaction')],
            ['evals/uc04/runner.py', 'evals/uc04/question/compaction.jsonl',
             'backend/src/analytics_backend/memories', uc04_gold],
            report_dir=reports_dir / 'uc04-compaction', report_glob='report-*.json', live_provider=True,
        ),
        add(
            'uc04-clarification', 'agents', 'UC-04',
            [sys.executable, '-m', 'evals.uc04.runner',
             '--snapshot', args.uc04_snapshot or args.dataset_snapshot or '',
             '--gold-dir', str(uc04_gold),
             '--suite', 'clarification',
             '--economy',
             '--output', str(reports_dir / 'uc04-clarification')],
            ['evals/uc04/runner.py', 'evals/uc04/question/clarification.jsonl',
             'backend/src/analytics_backend/memories', uc04_gold],
            report_dir=reports_dir / 'uc04-clarification', report_glob='report-*.json', live_provider=True,
        ),
    ])

    assemble_only = getattr(args, 'assemble', False) and not (
        getattr(args, 'all', False) or getattr(args, 'group', None) or getattr(args, 'task', None)
    )
    if (args.uc11_gold and args.uc11_csv_dir and args.uc11_event_release) or assemble_only:
        tasks.append(
            add(
                'uc11-full-acceptance', 'agents', 'UC-11',
                [sys.executable, '-m', 'evals.uc11.acceptance',
                 '--gold', str(args.uc11_gold or ''),
                 '--csv-dir', str(args.uc11_csv_dir or ''),
                 '--event-release', args.uc11_event_release or '',
                 '--output-dir', str(reports_dir / 'uc11')],
                ['evals/uc11/acceptance.py', 'evals/uc11/runner.py', 'evals/uc11/live.py',
                 'evals/uc11/question/cases.jsonl', 'evals/uc11/question/event_questions.jsonl',
                 *[p for p in (args.uc11_gold, args.uc11_csv_dir) if p]],
                report_file=reports_dir / 'uc11' / 'integrated.json', live_provider=True,
            )
        )
    return tasks, env


def _resolve_report_path(task_def: dict) -> Path | None:
    if task_def.get('report_file'):
        p = Path(task_def['report_file'])
        return p if p.is_file() else None
    if task_def.get('report_dir'):
        return _latest_json(Path(task_def['report_dir']), task_def.get('report_glob', '*.json'))
    return None


def _eval_case_span(duration_ms: float | None, *, passed: bool) -> dict:
    """Minimal metadata-only span for non-traced eval cases (never fabricates policy_decision)."""
    span: dict = {'stage': 'eval_case'}
    if duration_ms is not None:
        span['duration_ms'] = duration_ms
    if not passed:
        span['error_code'] = 'EVAL_ERROR'
    return span


def _extract_dashboard_cases(task_def: dict, report_path: Path, task_meta: dict) -> list[dict]:
    """Convert a task's report artifact into dashboard-ready cases preserving real UC."""
    uc = task_def['uc']
    name = task_def['name']
    if task_def.get('junit') and report_path.suffix == '.xml':
        root = ET.parse(report_path).getroot()
        out = []
        for idx, tc in enumerate(root.iter('testcase'), start=1):
            failed = tc.find('failure') is not None or tc.find('error') is not None
            skipped = tc.find('skipped') is not None
            if skipped:
                continue
            dur_ms = round(float(tc.get('time') or 0.0) * 1000, 2)
            out.append({
                'id': f'{name}_{idx}',
                'uc': uc,
                'passed': not failed,
                'ex_passed': None,
                'latency_ms': dur_ms,
                'tokens': None,
                'trace': [_eval_case_span(dur_ms, passed=not failed)],
            })
        if not out:
            raise ValueError(f'JUnit report {report_path} contains no executed testcases')
        return out

    raw = json.loads(report_path.read_text(encoding='utf-8'))
    # Summary-only reports without per-case arrays (e.g. uc07/report.json, uc02-ex-delta.json)
    if name in ('uc07-cost-runtime', 'uc02-ex-delta'):
        required_key = 'meets_target' if name == 'uc07-cost-runtime' else 'target_met'
        if not isinstance(raw, dict) or not isinstance(raw.get(required_key), bool):
            raise ValueError(f'{name} summary report missing required boolean field {required_key!r}')
        passed = raw[required_key]
        dur_ms = task_meta.get('duration_ms')
        return [{
            'id': name.replace('-', '_'),
            'uc': uc,
            'passed': passed,
            'ex_passed': None,
            'latency_ms': dur_ms,
            'tokens': None,
            'trace': [_eval_case_span(dur_ms, passed=passed)],
        }]

    snap = convert(raw, uc, raw.get('commit') or 'unknown')

    prefix = '' if name in ('uc01-full', 'uc02-retrieval', 'uc05-live', 'uc08-policy-postgres') else f'{name}_'
    extracted = []
    for case in snap.cases:
        item = case.model_dump(exclude_none=False)
        item['id'] = f'{prefix}{case.id}'
        # Do not double-count tokens on reused arms (uc02-ex-delta / uc06 baseline)
        if name == 'uc06-ex-full-paired' and raw.get('reused_baseline_from'):
            # convert() already takes with_review arm tokens only, which is the non-reused arm.
            pass
        extracted.append(item)
    return extracted


def assemble_run(run_dir: Path, manifest: dict, task_defs: list[dict], settings: Settings, *, publish_dashboard: bool = True) -> dict:
    """Validate completeness vs acceptance, write full_report.json + full_report.md, and publish FULL snapshot."""
    tasks_state = manifest.get('tasks', {})
    selected = manifest.get('selected_tasks') or [t['name'] for t in task_defs]
    by_name = {t['name']: t for t in task_defs}

    all_cases: list[dict] = []
    task_summaries: dict[str, dict] = {}
    blocked_tasks: list[str] = []
    missing_tasks: list[str] = []
    failed_tasks: list[str] = []
    infra_error_tasks: list[str] = []
    missing_report_tasks: list[str] = []
    report_error_tasks: list[str] = []

    for name in selected:
        tdef = by_name.get(name)
        tstate = tasks_state.get(name)
        if not tdef or not tstate:
            missing_tasks.append(name)
            task_summaries[name] = {'status': 'missing'}
            continue
        status = tstate.get('status')
        if status == 'blocked':
            blocked_tasks.append(name)
        elif status != 'passed':
            failed_tasks.append(name)

        expects_report = bool(tdef.get('report_file') or tdef.get('report_dir'))
        report_path = _resolve_report_path(tdef)
        sha = hashlib.sha256(report_path.read_bytes()).hexdigest() if report_path else None
        task_summaries[name] = {
            'uc': tdef['uc'],
            'group': tdef['group'],
            'status': status,
            'return_code': tstate.get('return_code'),
            'duration_ms': tstate.get('duration_ms'),
            'report_path': str(report_path.relative_to(ROOT)) if report_path and report_path.is_relative_to(ROOT) else (str(report_path) if report_path else None),
            'report_sha256': sha,
        }
        if report_path:
            parse_ok = True
            if report_path.suffix == '.json':
                try:
                    payload = json.loads(report_path.read_text(encoding='utf-8'))
                    if payload.get('infra_error_count', 0) > 0 or payload.get('completeness') == 'incomplete':
                        infra_error_tasks.append(name)
                    if isinstance(payload.get('cases'), list) and any(is_infra_error(c) for c in payload['cases'] if isinstance(c, dict)):
                        if name not in infra_error_tasks:
                            infra_error_tasks.append(name)
                except Exception as exc:
                    parse_ok = False
                    report_error_tasks.append(name)
                    task_summaries[name]['report_error'] = type(exc).__name__
            if parse_ok:
                try:
                    all_cases.extend(_extract_dashboard_cases(tdef, report_path, tstate))
                except Exception as exc:
                    report_error_tasks.append(name)
                    task_summaries[name]['report_error'] = type(exc).__name__
        elif expects_report:
            missing_report_tasks.append(name)
            task_summaries[name]['report_missing'] = True
        else:
            # CLI smoke task that intentionally produces no report file (e.g. uc09-mcp-client).
            passed = status == 'passed'
            dur_ms = tstate.get('duration_ms')
            all_cases.append({
                'id': name.replace('-', '_'),
                'uc': tdef['uc'],
                'passed': passed,
                'ex_passed': None,
                'latency_ms': dur_ms,
                'tokens': None,
                'trace': [_eval_case_span(dur_ms, passed=passed)],
            })

    completeness = (
        'complete'
        if (
            not missing_tasks
            and not blocked_tasks
            and not infra_error_tasks
            and not missing_report_tasks
            and not report_error_tasks
        )
        else 'incomplete'
    )
    acceptance = 'passed' if (completeness == 'complete' and not failed_tasks) else 'failed'

    assembled = {
        'run_id': manifest.get('run_id'),
        'assembled_at': datetime.now(timezone.utc).isoformat(),
        'commit': git_commit(),
        'dataset_snapshot': manifest.get('dataset_snapshot'),
        'knowledge_snapshot': manifest.get('knowledge_snapshot'),
        'config_fingerprint': manifest.get('config_fingerprint'),
        'completeness': completeness,
        'acceptance': acceptance,
        'missing_tasks': missing_tasks,
        'blocked_tasks': blocked_tasks,
        'infra_error_tasks': infra_error_tasks,
        'missing_report_tasks': missing_report_tasks,
        'report_error_tasks': report_error_tasks,
        'failed_tasks': failed_tasks,
        'total_cases': len(all_cases),
        'passed_cases': sum(1 for c in all_cases if c.get('passed')),
        'tasks': task_summaries,
        'cases': all_cases,
    }

    json_out = run_dir / 'full_report.json'
    json_out.write_text(json.dumps(assembled, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')

    md_lines = [
        f"# Full Eval Report — `{assembled['run_id']}`",
        '',
        f"- **Assembled at:** `{assembled['assembled_at']}`",
        f"- **Commit:** `{assembled['commit']}`",
        f"- **Dataset snapshot:** `{assembled['dataset_snapshot']}`",
        f"- **Knowledge snapshot:** `{assembled['knowledge_snapshot']}`",
        f"- **Completeness:** `{completeness}` (missing={len(missing_tasks)}, blocked={len(blocked_tasks)}, infra_errors={len(infra_error_tasks)}, missing_reports={len(missing_report_tasks)}, report_errors={len(report_error_tasks)})",
        f"- **Acceptance:** `{acceptance}` (passed_cases={assembled['passed_cases']}/{assembled['total_cases']})",
        '',
        '| Task | Group | UC | Status | Duration (ms) | Report |',
        '| --- | --- | --- | --- | ---: | --- |',
    ]
    for name, info in task_summaries.items():
        md_lines.append(
            f"| `{name}` | `{info.get('group', '-')}` | `{info.get('uc', '-')}` | "
            f"**{info.get('status')}** | {info.get('duration_ms') or '-'} | `{info.get('report_path') or '-'}` |"
        )
    (run_dir / 'full_report.md').write_text('\n'.join(md_lines) + '\n', encoding='utf-8')

    if publish_dashboard and all_cases:
        dash_id = publish_assembled_full(
            assembled,
            settings,
            version=assembled['commit'],
            snapshot_id=manifest.get('dashboard_id'),
        )
        manifest['dashboard_id'] = str(dash_id)

    print(
        f"Assembled {json_out.relative_to(ROOT) if json_out.is_relative_to(ROOT) else json_out}: "
        f"completeness={completeness}, acceptance={acceptance}, cases={assembled['passed_cases']}/{assembled['total_cases']}"
    )
    return assembled


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--all', action='store_true', help='Run all configured acceptance eval tasks and assemble')
    parser.add_argument('--group', action='append', choices=GROUP_ORDER, help='Run task group(s): free, core, semantic-review, agents')
    parser.add_argument('--task', action='append', help='Run selected task(s), repeatable')
    parser.add_argument('--run-id', default='full_eval', help='Isolated run directory name under evals/runs/<run-id>/')
    parser.add_argument('--assemble', action='store_true', help='Assemble saved task reports for --run-id without running new tasks')
    parser.add_argument('--no-publish', action='store_true', help='Skip publishing assembled FULL snapshot to dashboard')
    parser.add_argument('--no-reuse', action='store_true', help='Disable reusing uc01-full for UC-02 ON and UC-06 baseline')
    parser.add_argument('--dataset-snapshot', help='Fixed business-database snapshot label')
    parser.add_argument('--uc04-snapshot', help='UC-04 fixed gold snapshot; defaults to --dataset-snapshot')
    parser.add_argument('--knowledge-snapshot', default='current')
    parser.add_argument('--uc02-strategies', default='hybrid')
    parser.add_argument('--uc11-gold', type=Path, help='Reviewed independent UC-11 JSON gold')
    parser.add_argument('--uc11-csv-dir', type=Path, help='Directory containing the three UC-11 source CSVs')
    parser.add_argument('--uc11-event-release', help='Published UC-11 event release ID')
    parser.add_argument('--resume', action='store_true', help='Reuse matching completed tasks and fingerprint-scoped checkpoints')
    parser.add_argument('--list', action='store_true', help='List task IDs and groups without running')
    args = parser.parse_args()

    if not any((args.all, args.group, args.task, args.assemble, args.list)):
        parser.error('choose --all, --group GROUP, --task TASK, --assemble, or --list')
    if '/' in args.run_id or '\\' in args.run_id or args.run_id in ('.', '..'):
        parser.error('--run-id must be a single path segment')

    run_dir = RUNS_DIR / args.run_id
    manifest_path = run_dir / 'manifest.json'
    checkpoints_dir = run_dir / 'checkpoints'
    logs_dir = run_dir / 'logs'
    run_dir.mkdir(parents=True, exist_ok=True)
    checkpoints_dir.mkdir(parents=True, exist_ok=True)
    logs_dir.mkdir(parents=True, exist_ok=True)

    task_defs, env = make_tasks(args, run_dir)
    if args.list:
        for t in task_defs:
            print(f"{t['group']:16s} {t['uc']:6s} {t['name']}")
        return 0

    settings = Settings.read()
    prior_manifest = json.loads(manifest_path.read_text(encoding='utf-8')) if manifest_path.exists() else {}

    if args.assemble and not (args.all or args.group or args.task):
        if not prior_manifest:
            parser.error(f'No manifest found at {manifest_path}; run at least one group/task first.')
        assembled = assemble_run(run_dir, prior_manifest, task_defs, settings, publish_dashboard=not args.no_publish)
        manifest_path.write_text(json.dumps(prior_manifest, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
        return 0 if assembled['acceptance'] == 'passed' else 1

    # Select tasks
    by_name = {t['name']: t for t in task_defs}
    if args.all:
        selected_names = [t['name'] for t in task_defs]
    else:
        selected_names = []
        if args.group:
            wanted_groups = set(args.group)
            selected_names.extend(t['name'] for t in task_defs if t['group'] in wanted_groups)
        if args.task:
            unknown = set(args.task) - set(by_name)
            if unknown:
                parser.error('unknown task: ' + ', '.join(sorted(unknown)))
            for name in args.task:
                if name not in selected_names:
                    selected_names.append(name)

    selected_set = set(selected_names)
    needs_dataset = selected_set & {
        'uc01-full', 'uc01-attacks', 'uc02-ex-without-semantic', 'uc02-ex-with-semantic',
        'uc06-ex-full-paired', 'uc08-policy-postgres',
    }
    if needs_dataset and not args.dataset_snapshot:
        parser.error('--dataset-snapshot is required for the selected tasks')
    if (selected_set & {'uc04-conversations', 'uc04-compaction', 'uc04-clarification'}) and not (args.uc04_snapshot or args.dataset_snapshot):
        parser.error('--dataset-snapshot or --uc04-snapshot is required for UC-04')
    if any((args.uc11_gold, args.uc11_csv_dir, args.uc11_event_release)) and not all((args.uc11_gold, args.uc11_csv_dir, args.uc11_event_release)):
        parser.error('UC-11 integrated acceptance requires --uc11-gold, --uc11-csv-dir, and --uc11-event-release together')
    if args.all and not all((args.uc11_gold, args.uc11_csv_dir, args.uc11_event_release)):
        parser.error('--all requires --uc11-gold, --uc11-csv-dir, and --uc11-event-release')

    cfg_fp = config_fingerprint()
    prior_tasks = prior_manifest.get('tasks', {}) if (args.resume or prior_manifest) else {}
    manifest = {
        'run_id': args.run_id,
        'started_at': prior_manifest.get('started_at') or datetime.now(timezone.utc).isoformat(),
        'dataset_snapshot': args.dataset_snapshot or prior_manifest.get('dataset_snapshot'),
        'knowledge_snapshot': args.knowledge_snapshot,
        'config_fingerprint': cfg_fp,
        'dashboard_id': prior_manifest.get('dashboard_id') or str(uuid4()),
        'selected_tasks': sorted(set(prior_manifest.get('selected_tasks', [])) | selected_set) if (args.group or args.task) else selected_names,
        'tasks': dict(prior_tasks) if (args.resume or args.group or args.task) else {},
    }

    provider_blocked = False
    for name in selected_names:
        tdef = by_name[name]
        if provider_blocked and tdef['live_provider']:
            print(f'SKIP {name}: provider blocked by earlier quota/auth error; fix key/quota and re-run with --resume')
            manifest['tasks'][name] = {
                'status': 'blocked',
                'return_code': TEMPFAIL_QUOTA,
                'updated_at': datetime.now(timezone.utc).isoformat(),
            }
            continue

        base_cmd = list(tdef['command'])
        input_hash = hashlib.sha256((digest(tdef['inputs']) + cfg_fp).encode()).hexdigest()
        cmd_hash = hashlib.sha256(json.dumps(base_cmd).encode()).hexdigest()

        old = prior_tasks.get(name, {})
        if args.resume and old.get('status') == 'passed' and old.get('command_hash') == cmd_hash and old.get('input_hash') == input_hash:
            print(f'SKIP {name}: matching completed snapshot')
            continue

        cmd = list(base_cmd)
        if tdef['supports_checkpoint']:
            ckpt_path = checkpoints_dir / f'{name}.{input_hash[:12]}.jsonl'
            cmd.extend(['--checkpoint', str(ckpt_path)])
            if args.resume and ckpt_path.is_file():
                cmd.append('--resume')

        print(f'RUN [{tdef["group"]}] {name}')
        began = datetime.now(timezone.utc).isoformat()
        result = subprocess.run(cmd, cwd=ROOT, env=env, text=True, capture_output=True)
        return_code = result.returncode

        if result.stderr:
            (logs_dir / f'{name}.stderr.log').write_text(result.stderr, encoding='utf-8')
        if result.stdout:
            (logs_dir / f'{name}.stdout.log').write_text(result.stdout, encoding='utf-8')

        if return_code == 0 and tdef['junit'] and tdef.get('report_file'):
            suite_root = ET.parse(tdef['report_file']).getroot()
            skipped = sum(int(suite.get('skipped', 0)) for suite in suite_root.iter('testsuite'))
            if skipped:
                return_code = 1
                print(f'FAILED {name}: {skipped} required eval tests were skipped')

        if return_code == TEMPFAIL_QUOTA:
            status = 'blocked'
            provider_blocked = True
        elif return_code == 0:
            status = 'passed'
        else:
            status = 'failed'

        manifest['tasks'][name] = {
            'status': status,
            'return_code': return_code,
            'command': cmd,
            'command_hash': cmd_hash,
            'input_hash': input_hash,
            'started_at': began,
            'finished_at': datetime.now(timezone.utc).isoformat(),
            'duration_ms': round((datetime.now(timezone.utc) - datetime.fromisoformat(began)).total_seconds() * 1000, 2),
        }
        manifest['updated_at'] = datetime.now(timezone.utc).isoformat()
        manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')

        if status == 'blocked':
            print(f'BLOCKED {name} (exit {TEMPFAIL_QUOTA} — quota/provider error). Re-run with --resume after fixing quota/key.')
        elif status == 'failed':
            tail = '\n'.join((result.stderr or result.stdout or '').splitlines()[-15:])
            print(f'FAILED {name} (exit {return_code}); log: {logs_dir / f"{name}.stderr.log"}')
            if tail:
                print(tail)
        else:
            print(f'PASS {name}')

    manifest['finished_at'] = datetime.now(timezone.utc).isoformat()
    manifest['updated_at'] = manifest['finished_at']
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')

    if args.all or args.assemble:
        assemble_run(run_dir, manifest, task_defs, settings, publish_dashboard=not args.no_publish)
        manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')

    if provider_blocked:
        return TEMPFAIL_QUOTA
    return 1 if any(manifest['tasks'].get(n, {}).get('status') != 'passed' for n in selected_names) else 0


if __name__ == '__main__':
    raise SystemExit(main())
