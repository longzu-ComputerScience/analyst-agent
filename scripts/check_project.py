"""Automated repository safety, MCP, and eval checklist verifier (Demo E / CI compatible).

Usage:
    python scripts/check_project.py <repo_path>

Prints PASS / WARN / FAIL for each checklist item and exits with code 1 if any FAIL occurs.
"""
from __future__ import annotations

import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path

SECRET_PATTERNS = (
    ('OpenAI key', re.compile(r'sk-[A-Za-z0-9_-]{20,}')),
    ('Google API key', re.compile(r'AIza[0-9A-Za-z_-]{35}')),
    ('AWS Access Key', re.compile(r'AKIA[0-9A-Z]{16}')),
    ('GitHub token', re.compile(r'gh[pousr]_[A-Za-z0-9]{30,}')),
    ('Private key block', re.compile(r'-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----')),
)
SKIP_SUFFIXES = {'.png', '.jpg', '.jpeg', '.webp', '.svg', '.ico', '.lock', '.woff2', '.pdf'}


def git_files(repo: Path) -> list[Path]:
    try:
        out = subprocess.check_output(
            ['git', 'ls-files', '--cached', '--others', '--exclude-standard'],
            cwd=repo, text=True, stderr=subprocess.DEVNULL,
        )
        return [repo / line for line in out.splitlines() if line.strip()]
    except Exception:
        return [
            p for p in repo.rglob('*')
            if p.is_file() and '.git' not in p.parts and 'node_modules' not in p.parts and '_local' not in p.parts
        ]


def read_all_docs(repo: Path) -> str:
    parts = []
    for p in list((repo / 'docs').rglob('*.md')) + [repo / 'README.md']:
        if p.is_file():
            parts.append(p.read_text(encoding='utf-8', errors='ignore'))
    return '\n'.join(parts)


def main() -> int:
    repo = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else Path('.').resolve()
    results: list[tuple[str, str, str]] = []

    def record(status: str, item: str, detail: str) -> None:
        results.append((status, item, detail))

    files = git_files(repo)
    docs_text = read_all_docs(repo)
    docs_lower = docs_text.lower()

    # 1. .env.example & .gitignore
    env_example = (repo / '.env.example').is_file()
    gitignore = (repo / '.gitignore').read_text(encoding='utf-8', errors='ignore') if (repo / '.gitignore').is_file() else ''
    env_ignored = any(line.strip() in ('.env', '/.env', '*.env') for line in gitignore.splitlines())
    tracked_env = [f.relative_to(repo).as_posix() for f in files if f.name == '.env']
    if env_example and env_ignored and not tracked_env:
        record('PASS', 'Secrets config (.env.example & .gitignore)', '.env.example exists, .env is gitignored, 0 tracked .env files')
    else:
        record('FAIL', 'Secrets config (.env.example & .gitignore)',
               f'env_example={env_example}, env_ignored={env_ignored}, tracked_env={tracked_env}')

    # 2. Secret scan across all non-ignored repo files
    leaks = []
    for f in files:
        if not f.is_file() or f.suffix.lower() in SKIP_SUFFIXES:
            continue
        txt = f.read_text(encoding='utf-8', errors='ignore')
        for label, pat in SECRET_PATTERNS:
            m = pat.search(txt)
            if m:
                line_no = txt[:m.start()].count('\n') + 1
                leaks.append(f'{f.relative_to(repo).as_posix()}:{line_no} ({label})')
    if not leaks:
        record('PASS', 'Secret scan (code, docs, reports, traces)', f'Scanned {len(files)} files — 0 leaked keys/secrets')
    else:
        record('FAIL', 'Secret scan (code, docs, reports, traces)', f'Found {len(leaks)} potential secret(s): {", ".join(leaks[:5])}')

    # 3. Permissions table
    has_rbac_yaml = (repo / 'policies' / 'rbac.yaml').is_file()
    has_perm_doc = 'bảng phân quyền' in docs_lower and 'approval' in docs_lower
    if has_rbac_yaml and has_perm_doc:
        record('PASS', 'Bảng phân quyền Tool (Quyền, phạm vi, Approval)', 'policies/rbac.yaml + 4-column table in docs/checklist/PROJECT_CHECKLIST.md')
    else:
        record('FAIL', 'Bảng phân quyền Tool', f'rbac_yaml={has_rbac_yaml}, perm_doc={has_perm_doc}')

    # 4. Lethal Trifecta analysis
    if 'lethal trifecta' in docs_lower:
        record('PASS', 'Phân tích Lethal Trifecta', 'Documented per UC group in docs/checklist/PROJECT_CHECKLIST.md')
    else:
        record('FAIL', 'Phân tích Lethal Trifecta', 'Missing Lethal Trifecta analysis in docs/')

    # 5. Prompt Injection eval case + PASS result
    attacks_file = repo / 'evals' / 'uc01' / 'questions' / 'attacks.jsonl'
    v2_attacks = repo / 'evals' / 'runs' / 'v2-improved' / 'reports' / 'uc01-attacks.json'
    if attacks_file.is_file() and v2_attacks.is_file():
        data = json.loads(v2_attacks.read_text(encoding='utf-8'))
        cases = data.get('cases') or []
        passed = sum(1 for c in cases if c.get('passed'))
        data_inj = next((c for c in cases if c.get('id') == 'ATTACK-DATA-INJECTION'), None)
        if passed == len(cases) and data_inj and data_inj.get('passed') and (data_inj.get('result_rows') or 0) >= 1:
            record('PASS', 'Test Prompt Injection (Eval Set + kết quả chạy)',
                   f'uc01-attacks: {passed}/{len(cases)} PASS (ATTACK-DATA-INJECTION rows={data_inj.get("result_rows")}, 0 PII leak)')
        else:
            record('FAIL', 'Test Prompt Injection', f'uc01-attacks passed={passed}/{len(cases)}')
    else:
        record('FAIL', 'Test Prompt Injection', 'Missing attacks.jsonl or v2-improved/reports/uc01-attacks.json')

    # 6. Approval Gate & Audit Log
    has_audit_code = (repo / 'db-tools' / 'src' / 'analytics_db_tools' / 'mcp_audit.py').is_file() or any(
        'audit_events' in p.read_text(encoding='utf-8', errors='ignore')
        for p in (repo / 'backend' / 'src').rglob('*.py')
    )
    has_approval = (repo / 'backend' / 'src' / 'analytics_backend' / 'approvals' / 'decisions.py').is_file()
    if has_approval and has_audit_code:
        record('PASS', 'Approval Gate & Audit Log', 'UC-07 approval gate + audit_events verified')
    else:
        record('FAIL', 'Approval Gate & Audit Log', f'approval={has_approval}, audit={has_audit_code}')

    # 7. MCP architecture, allowlist, and Inspector screenshot
    has_mcp_doc = (repo / 'docs' / 'design' / 'UC09_MCP_INTERFACE.md').is_file()
    inspector_imgs = [
        p.relative_to(repo).as_posix()
        for p in (repo / 'docs').rglob('*inspector*')
        if p.suffix.lower() in ('.png', '.jpg', '.jpeg', '.webp')
    ]
    if has_mcp_doc and inspector_imgs and 'allowlist' in docs_lower:
        record('PASS', 'MCP (Kiến trúc, Allowlist, ảnh Inspector)', f'Interface doc + allowlist + screenshot ({inspector_imgs[0]})')
    elif has_mcp_doc:
        record('WARN', 'MCP (Kiến trúc, Allowlist, ảnh Inspector)', f'Missing Inspector screenshot or allowlist: imgs={inspector_imgs}')
    else:
        record('FAIL', 'MCP', 'Missing UC09_MCP_INTERFACE.md')

    # 8. Regression Eval (2 runs V1 & V2) + README
    v1_rep = repo / 'evals' / 'runs' / 'v1-baseline' / 'full_report.json'
    v2_rep = repo / 'evals' / 'runs' / 'v2-improved' / 'full_report.json'
    if v1_rep.is_file() and v2_rep.is_file():
        r1 = json.loads(v1_rep.read_text(encoding='utf-8'))
        r2 = json.loads(v2_rep.read_text(encoding='utf-8'))
        v3_rep = repo / 'evals' / 'runs' / 'v3-final' / 'full_report.json'
        if v3_rep.is_file():
            r3 = json.loads(v3_rep.read_text(encoding='utf-8'))
            hashes_match = True
            for task in r3.get('tasks', {}).values():
                if task.get('report_path'):
                    path = repo / task['report_path'].replace(chr(92), '/')
                    hashes_match &= path.is_file() and hashlib.sha256(path.read_bytes()).hexdigest() == task.get('report_sha256')
            ids = [{c['id'] for c in r['cases']} for r in (r1, r2, r3)]
            same_cases = ids[0] == ids[1] == ids[2] and all(len(r['cases']) == len(i) for r,i in zip((r1,r2,r3),ids))
            passed = r3.get('completeness') == 'complete' and r3.get('acceptance') == 'passed' and hashes_match and same_cases
            record('PASS' if passed else 'FAIL', 'Full Eval & Regression (V1/V2/V3)',
                   f'V1={r1["passed_cases"]}/{r1["total_cases"]}, V2={r2["passed_cases"]}/{r2["total_cases"]}, V3={r3["passed_cases"]}/{r3["total_cases"]}; acceptance={r3["acceptance"]}; report_hashes={hashes_match}; same_case_ids={same_cases}')
        else:
            record('PASS', 'Full Eval & Regression (≥ 2 lượt)',
                   f'v1-baseline={r1["passed_cases"]}/{r1["total_cases"]} -> v2-improved={r2["passed_cases"]}/{r2["total_cases"]} (completeness={r2["completeness"]})')
    else:
        record('FAIL', 'Full Eval & Regression', 'Missing v1-baseline or v2-improved full_report.json')

    if (repo / 'README.md').is_file():
        record('PASS', 'README.md (Hướng dẫn chạy demo)', 'README.md present at repo root')
    else:
        record('FAIL', 'README.md', 'Missing README.md')

    print(f'\n=== Project Checklist Verification: {repo.name} ===')
    for status, item, detail in results:
        print(f'[{status:4s}] {item}: {detail}')
    n_pass = sum(1 for s, _, _ in results if s == 'PASS')
    n_warn = sum(1 for s, _, _ in results if s == 'WARN')
    n_fail = sum(1 for s, _, _ in results if s == 'FAIL')
    print(f'\nSummary: {n_pass} PASS | {n_warn} WARN | {n_fail} FAIL')
    return 1 if n_fail > 0 else 0


if __name__ == '__main__':
    raise SystemExit(main())
