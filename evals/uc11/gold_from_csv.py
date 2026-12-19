"""Prepare proposed gold from the source CSV snapshot without importing report code."""
import argparse
import csv
from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal, ROUND_HALF_UP
import hashlib
import json
from pathlib import Path

SOURCE = Path(__file__).resolve().parent / 'question' / 'cases.jsonl'
DAY = timedelta(days=1)
REGIONS = {'north': 'BAC', 'central': 'TRUNG', 'south': 'NAM'}


def rounded(value):
    return float(value.quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)) if value is not None else None


def rows(path):
    with path.open(encoding='utf-8-sig', newline='') as stream:
        yield from csv.DictReader(stream)


def digest(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--csv-dir', type=Path, required=True)
    parser.add_argument('--snapshot', required=True)
    parser.add_argument('--coverage-start', type=date.fromisoformat, required=True)
    parser.add_argument('--cutoff', type=date.fromisoformat, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    paths = {name: args.csv_dir / f'vietket_{name}.csv' for name in ('orders', 'order_items', 'business_events')}
    cases = [json.loads(line) for line in SOURCE.read_text(encoding='utf-8').splitlines()]
    item_prices = defaultdict(Decimal)
    for row in rows(paths['order_items']):
        item_prices[row['order_id']] += Decimal(row['price'])
    orders_by_day = defaultdict(list)
    for row in rows(paths['orders']):
        if row['order_purchase_timestamp']:
            day = date.fromisoformat(row['order_purchase_timestamp'][:10])
            orders_by_day[day].append(row)

    def aggregate(first, length, scope):
        last = first + (length - 1) * DAY
        if not args.coverage_start <= first <= last <= args.cutoff:
            return [None, None, None]
        orders = [row for offset in range(length) for row in orders_by_day[first + offset * DAY]
                  if scope == 'all' or row['region_id'] == REGIONS[scope]]
        if not orders:
            return [None, None, None]
        eligible = [row for row in orders if row['order_status'].casefold() in {'delivered', 'returned'}]
        gmv = sum((item_prices[row['order_id']] for row in eligible), Decimal(0))
        refund = sum((Decimal(row['refund_amount']) for row in eligible), Decimal(0))
        cancellations = sum(row['order_status'].casefold() in {'canceled', 'cancelled'} for row in orders)
        return [gmv, gmv - refund, Decimal(cancellations * 100) / len(orders)]

    output = {}
    canonical_events = list(rows(paths['business_events']))
    for case in cases:
        first = date.fromisoformat(case['period']['start_date'])
        last = date.fromisoformat(case['period']['end_date'])
        length = (min(last, args.cutoff) - first).days + 1
        if length != case.get('days', 7) or first < args.coverage_start:
            raise SystemExit(f'Snapshot does not provide the expected coverage for {case["id"]}')
        year, week, _ = first.isocalendar()
        periods = [first, first - 7 * DAY, date.fromisocalendar(year - 1, week, 1)]
        numbers = [aggregate(period, length, case['scope']) for period in periods]
        metrics = {}
        for name, (now, prior, yoy) in zip(('gmv', 'net_gmv', 'cancel_rate'), zip(*numbers)):
            change = (now / prior - 1) * 100 if prior and now is not None else None
            metrics[name] = [rounded(value) for value in (now, prior, yoy, change)]
        matching = [row['event_id'] for row in canonical_events
                    if first.isoformat() <= row['event_date'] <= min(last, args.cutoff).isoformat()
                    and (case['scope'] == 'all' or row['region_id'] == REGIONS[case['scope']])]
        if set(case['events']) != set(matching):
            raise SystemExit(f'Review canonical event labels for {case["id"]}')
        output[case['id']] = dict(period=case['period'], scope=case['scope'], gold=metrics, events=case['events'])
    args.output.write_text(json.dumps(
        dict(snapshot=args.snapshot, coverage=[args.coverage_start.isoformat(), args.cutoff.isoformat()],
             source_sha256={name: digest(path) for name, path in paths.items()}, cases=output),
        ensure_ascii=False, indent=2) + '\n', encoding='utf-8')


if __name__ == '__main__':
    main()

