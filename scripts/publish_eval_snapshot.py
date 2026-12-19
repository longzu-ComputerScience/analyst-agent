"""Publish a metadata-only dashboard snapshot from an existing evaluation report."""
import argparse
import json
from pathlib import Path

from analytics_backend.config import Settings
from evals.dashboard import SUPPORTED_UCS, publish, publish_assembled_full


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('report', type=Path)
    parser.add_argument('--uc', choices=SUPPORTED_UCS, required=True)
    parser.add_argument('--version', default=None, help='Actual commit of the source evaluation, not current HEAD')
    args = parser.parse_args()
    report = json.loads(args.report.read_text(encoding='utf-8'))
    settings = Settings.read()
    if args.uc == 'FULL':
        manifest_path = args.report.with_name('manifest.json')
        manifest = json.loads(manifest_path.read_text(encoding='utf-8')) if manifest_path.is_file() else {}
        snapshot_id = manifest.get('dashboard_id') if manifest.get('run_id') == report.get('run_id') else None
        publish_assembled_full(report, settings, version=args.version or report.get('commit'),
                               snapshot_id=snapshot_id)
    else:
        publish(report, args.uc, settings, version=args.version)


if __name__ == '__main__':
    main()
