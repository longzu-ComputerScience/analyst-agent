import argparse
from pathlib import Path
import sys

from .common import Config, DATABASES, DEFAULT_SOURCE, ROOT, IngestionError, emit, ingestion_lock, safe_error
from .resources import choose_workers
from .schema import build_indexes, parse_plan, prepare
from .seed_app import seed
from .validate import validate_business
from .vietket import Source, load_dataset, reload_dataset


def main():
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8')
    parser = argparse.ArgumentParser(description='PostgreSQL ingestion; no command runs automatically.')
    parser.add_argument('command', choices=['check', 'sample', 'load', 'reload', 'validate', 'seed-app', 'schema'])
    parser.add_argument('--source', type=Path, help='overrides INGESTION_SOURCE; relative to repository root')
    parser.add_argument('--env-file', type=Path, default=ROOT / '.env')
    parser.add_argument('--workers', help='overrides INGESTION_WORKERS; auto or a positive integer')
    parser.add_argument('--orders', type=int, default=100, help='sample only: number of source orders, 1..1000')
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--mode', choices=['auto', 'new', 'resume'], help='load only; overrides INGESTION_MODE')
    mode.add_argument('--resume', dest='mode', action='store_const', const='resume', help='alias for --mode resume')
    parser.add_argument('--reset-password', action='store_true', help='seed-app only; reset all six demo passwords from env')
    parser.add_argument('--confirm-database', help='reload only: must be vietket_analytics')
    parser.add_argument('--database', choices=['business', 'app'], default='business', help='schema only')
    args = parser.parse_args()
    try:
        if args.mode and args.command != 'load':
            raise IngestionError('--mode/--resume is supported only by load')
        if args.reset_password and args.command != 'seed-app':
            raise IngestionError('--reset-password is supported only by seed-app')
        if args.command == 'reload' and args.confirm_database != DATABASES['business']:
            raise IngestionError('reload requires --confirm-database vietket_analytics')
        if args.confirm_database and args.command != 'reload':
            raise IngestionError('--confirm-database is supported only by reload')
        config = Config.read(args.env_file)
        source_path = config.source_path(args.source)
        workers = config.workers(args.workers)
        if args.command == 'sample':
            from .sample import run_sample
            run_sample(config, source_path, args.orders, workers)
            return 0
        if args.command == 'seed-app' or (args.command == 'schema' and args.database == 'app'):
            role, database = 'app', DATABASES['app']
        else:
            role, database = 'business', DATABASES['business']
        plan = parse_plan(database)
        with config.connect(role, database) as conn:
            if args.command == 'check':
                Source(source_path, plan).headers()
                # Parse the other handed-off SQL too, without executing it.
                parse_plan(DATABASES['app'])
                parse_plan(DATABASES['rag'])
                emit('resource_profile', **choose_workers(conn, workers))
                emit('preflight_passed', csv_tables=len(plan.tables), mode=config.mode(args.mode), rag_skipped=True)
            elif args.command == 'validate':
                validate_business(conn, Source(source_path, plan))
            else:
                with ingestion_lock(conn):
                    if args.command == 'schema':
                        prepare(conn, plan)
                        if role == 'app':
                            build_indexes(conn, plan)
                        emit('schema_ready', database=database, business_secondary_indexes_deferred=role == 'business')
                    elif args.command == 'seed-app':
                        seed(conn, plan, config, args.reset_password)
                    elif args.command in ('load', 'reload'):
                        profile = choose_workers(conn, workers)
                        emit('resource_profile', **profile)
                        source = Source(source_path, plan)
                        if args.command == 'reload':
                            reload_dataset(config, database, source, conn, profile['workers'], config.state_path(database), args.confirm_database)
                        else:
                            selected_mode = config.mode(args.mode)
                            load_dataset(config, database, source, conn, profile['workers'],
                                         config.state_path(database), resume=selected_mode == 'resume', auto=selected_mode == 'auto')
        return 0
    except KeyboardInterrupt:
        emit('stopped', message='Interrupted; committed tables are recorded. Check journal before --resume.')
        return 130
    except Exception as exc:
        emit('failed', message=safe_error(exc))
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
