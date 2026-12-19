from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path
from threading import Event, Lock
import csv
import json
import hashlib
import re

from psycopg import sql

from .common import IngestionError, digest, emit
from .schema import build_indexes, check_existing_index, check_layout, prepare, table_counts


@dataclass
class Source:
    path: Path
    plan: object
    sample: dict | None = None

    def file(self, table):
        return self.path / f'vietket_{table}.csv'

    def headers(self):
        for name, table in self.plan.tables.items():
            try:
                with self.file(name).open(encoding='utf-8-sig', newline='') as stream:
                    header = next(csv.reader(stream))
            except (OSError, StopIteration):
                raise IngestionError(f'Missing/unreadable CSV: {name}') from None
            if header != [c.name for c in table.columns]:
                raise IngestionError(f'CSV header differs from SQL: {name}')

    def rows(self, table):
        if self.sample is not None:
            yield from self.sample[table]
        else:
            with self.file(table).open(encoding='utf-8-sig', newline='') as stream:
                reader = csv.reader(stream)
                next(reader)
                yield from reader

    def identity(self):
        result = {}
        for name in self.plan.tables:
            if self.sample is not None:
                encoded = json.dumps(self.sample[name], ensure_ascii=False, separators=(',', ':')).encode('utf-8')
                result[name] = hashlib.sha256(encoded).hexdigest()
            else:
                result[name] = digest(self.file(name))
            emit('source_fingerprinted', table=name)
        return result


def convert(row, table):
    if len(row) != len(table.columns):
        raise IngestionError(f'CSV row width differs: {table.name}')
    values = []
    for raw, col in zip(row, table.columns):
        try:
            if raw == '':
                if col.required:
                    raise ValueError('required')
                value = None
            elif col.kind in ('int2', 'int4', 'int8'):
                number = Decimal(raw)
                if not number.is_finite() or number != number.to_integral_value():
                    raise ValueError('not an integer')
                value = int(number)
                bits = {'int2': 16, 'int4': 32, 'int8': 64}[col.kind]
                if not -(2**(bits - 1)) <= value < 2**(bits - 1):
                    raise ValueError('out of range')
            elif col.kind == 'numeric':
                value = Decimal(raw)
                if not value.is_finite():
                    raise ValueError('not finite')
            elif col.kind in ('timestamp', 'date'):
                value = datetime.fromisoformat(raw)
                if value.tzinfo is not None:
                    raise ValueError('unexpected timezone')
                if col.kind == 'date':
                    value = value.date()
            else:
                if col.modifiers and len(raw) > col.modifiers[0]:
                    raise ValueError('too long')
                value = raw
        except (ValueError, InvalidOperation, OverflowError):
            raise IngestionError(f'Invalid value in {table.name}.{col.name}; value hidden') from None
        values.append(value)
    return values


class Progress:
    """Local resume journal. No credentials, row values or PII are recorded."""

    def __init__(self, path, identity, resume):
        self.path = path
        self.lock = Lock()
        self.data = {'identity': identity, 'loaded': {}, 'status': 'loading'}
        if path and path.exists():
            previous = json.loads(path.read_text(encoding='utf-8'))
            if not resume:
                raise IngestionError('A journal already exists; use --resume after checking the previous run')
            if previous.get('identity') != identity:
                raise IngestionError('SQL, CSV, database identity or ingestion format changed; cannot resume')
            self.data = previous
        elif resume:
            raise IngestionError('No matching journal for --resume')

    def save(self):
        if self.path:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix('.tmp')
            tmp.write_text(json.dumps(self.data, indent=2), encoding='utf-8')
            tmp.replace(self.path)

    def record(self, table, count):
        with self.lock:
            self.data['loaded'][table] = count
            self.save()


def copy_table(config, database, source, name, stop):
    table = source.plan.tables[name]
    query = sql.SQL('COPY public.{} ({}) FROM STDIN').format(
        sql.Identifier(name), sql.SQL(', ').join(sql.Identifier(c.name) for c in table.columns))
    count = 0
    with config.connect('loader', database) as conn:
        with conn.transaction():
            # Fail on a competing writer rather than silently mixing datasets.
            conn.execute("SET LOCAL lock_timeout = '10s'")
            conn.execute(sql.SQL('LOCK TABLE public.{} IN SHARE ROW EXCLUSIVE MODE').format(sql.Identifier(name)))
            if conn.execute(sql.SQL('SELECT EXISTS (SELECT 1 FROM public.{})').format(sql.Identifier(name))).fetchone()[0]:
                raise IngestionError(f'Table is not empty: {name}')
            with conn.cursor().copy(query) as copy:
                for row in source.rows(name):
                    if count % 1000 == 0 and stop.is_set():
                        raise IngestionError(f'Cancelled table: {name}')
                    copy.write_row(convert(row, table))
                    count += 1
        # Context has committed the whole table; children may now start.
    return count


def load_dataset(config, database, source, control, workers, journal=None, resume=False, auto=False):
    source.headers()
    db_oid = control.execute('SELECT oid FROM pg_database WHERE datname=current_database()').fetchone()[0]
    identity = {'format': 1, 'database_oid': db_oid, 'sql': source.plan.sha256,
                'csv': source.identity() if journal else 'sample'}
    progress = Progress(journal, identity, resume or bool(auto and journal and journal.exists()))
    existing_counts = table_counts(control, source.plan)
    # Do not touch any pre-existing nonempty table unless this exact journal owns it.
    for name, count in existing_counts.items():
        recorded = progress.data['loaded'].get(name)
        if (recorded is None and count) or (recorded is not None and recorded != count):
            raise IngestionError(f'Unrecorded or changed data: {name}; no data was deleted')
    if progress.data['loaded'] and set(existing_counts) != set(source.plan.tables):
        raise IngestionError('Journal exists but schema is missing/incomplete')
    prepare(control, source.plan)
    if auto and progress.data['status'] == 'complete' and set(progress.data['loaded']) == set(source.plan.tables):
        build_indexes(control, source.plan)
        emit('dataset_already_complete', database=database, rows=sum(progress.data['loaded'].values()))
        return progress.data['loaded']
    # Temporary sample DBs do not inherit the bootstrap's database-local defaults.
    with control.transaction():
        control.execute('GRANT USAGE ON SCHEMA public TO data_loader')
        control.execute('GRANT SELECT, INSERT, UPDATE, DELETE, TRUNCATE ON ALL TABLES IN SCHEMA public TO data_loader')
    progress.save()
    done = set(progress.data['loaded'])
    pending = set(source.plan.tables) - done
    stop = Event()
    failure = None

    def task(name):
        count = copy_table(config, database, source, name, stop)
        progress.record(name, count)
        emit('table_loaded', table=name, rows=count)
        return name

    futures = {}
    with ThreadPoolExecutor(max_workers=workers) as pool:
        try:
            while pending or futures:
                ready = sorted(name for name in pending if source.plan.tables[name].dependencies <= done)
                while ready and len(futures) < workers and not stop.is_set():
                    name = ready.pop(0)
                    pending.remove(name)
                    futures[pool.submit(task, name)] = name
                if not futures:
                    if pending:
                        raise IngestionError('Cannot resolve table dependencies')
                    break
                finished, _ = wait(futures, return_when=FIRST_COMPLETED)
                for future in finished:
                    name = futures.pop(future)
                    try:
                        done.add(future.result())
                    except Exception as exc:
                        if failure is None:
                            failure = exc
                        stop.set()
                if failure:
                    break
        except BaseException:
            stop.set()
            raise
        finally:
            if failure:
                stop.set()
            # Already committed workers journal their own success even during failure.
    if failure:
        raise failure
    build_indexes(control, source.plan)
    check_layout(control, source.plan)
    from .validate import validate_business
    validate_business(control, source, progress.data['loaded'])
    for table in source.plan.tables:
        control.execute(sql.SQL('ANALYZE public.{}').format(sql.Identifier(table)))
    progress.data['status'] = 'complete'
    progress.save()
    emit('dataset_complete', database=database, rows=sum(progress.data['loaded'].values()))
    return progress.data['loaded']


def reload_dataset(config, database, source, control, workers, journal, confirmation):
    sample_database = re.fullmatch(r'ingestion_sample_business_[0-9a-f]{12}', database)
    if source.plan.database != 'vietket_analytics' or (database != 'vietket_analytics' and not sample_database) or confirmation != database:
        raise IngestionError('reload requires --confirm-database vietket_analytics')
    source.headers()
    source.identity()  # Verify readable source before a destructive operation.
    prepare(control, source.plan)
    with control.transaction():
        control.execute("SET LOCAL lock_timeout = '10s'")
        for name, statement in source.plan.indexes:
            if check_existing_index(control, name, statement):
                control.execute(sql.SQL('DROP INDEX public.{}').format(sql.Identifier(name)))
        # A single explicit table list satisfies internal FKs; never CASCADE to other tables.
        control.execute(sql.SQL('TRUNCATE TABLE {}').format(
            sql.SQL(', ').join(sql.Identifier('public', name) for name in source.plan.tables)))
    if journal:
        journal.unlink(missing_ok=True)
    emit('business_reload_started', database=database, tables=len(source.plan.tables))
    return load_dataset(config, database, source, control, workers, journal)


def sample_source(source, limit):
    """Select orders, all of their children and their required parent records."""
    if not 1 <= limit <= 1000:
        raise IngestionError('Sample must contain between 1 and 1000 orders')
    source.headers()
    selected = {}
    orders = []
    for row in source.rows('orders'):
        orders.append(row)
        if len(orders) == limit:
            break
    selected['orders'] = orders

    def values(table, column):
        pos = [c.name for c in source.plan.tables[table].columns].index(column)
        return {row[pos] for row in selected[table]}

    order_ids = values('orders', 'order_id')
    for table in ('order_items', 'payments', 'reviews', 'order_promotions'):
        pos = [c.name for c in source.plan.tables[table].columns].index('order_id')
        selected[table] = [r for r in source.rows(table) if r[pos] in order_ids]
    required = {
        'customers': ('customer_id', values('orders', 'customer_id')),
        'products': ('product_id', values('order_items', 'product_id')),
        'sellers': ('seller_id', values('order_items', 'seller_id')),
    }
    for table, (column, ids) in required.items():
        pos = [c.name for c in source.plan.tables[table].columns].index(column)
        selected[table] = [r for r in source.rows(table) if r[pos] in ids]
    for table in source.plan.tables:
        if table not in selected:
            selected[table] = list(source.rows(table))
    return Source(source.path, source.plan, selected)
