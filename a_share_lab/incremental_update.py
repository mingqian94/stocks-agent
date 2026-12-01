"""Build an isolated, resumable incremental BaoStock snapshot."""
from __future__ import annotations

import argparse
from concurrent.futures import ProcessPoolExecutor
import json
from pathlib import Path
import shutil
import sqlite3
import time
import pandas as pd

from .data import (default_cache_dir, validate_cache_coverage, _sha256,
                   _baostock_socket_timeout, _baostock_network_guard,
                   fetch_symbol_history, fetch_benchmark, _query_with_retry)


def worker(shard, codes, source, target, start, end, active_codes):
    import baostock as bs
    source, target = Path(source), Path(target)
    receipts = target / 'receipts'
    with _baostock_socket_timeout(12), _baostock_network_guard(12):
        login = bs.login()
        if login.error_code != '0':
            raise RuntimeError('BaoStock login failed')
        try:
            for i, code in enumerate(codes):
                receipt = receipts / (code.replace('.', '_') + '.json')
                path = target / 'prices' / (code.replace('.', '_') + '.csv.gz')
                if receipt.exists() and path.exists():
                    saved = json.loads(receipt.read_text(encoding='utf-8'))
                    if (saved.get('price_sha256') == _sha256(path)
                            and saved.get('start') == start and saved.get('end') == end
                            and (source / 'prices' / path.name).exists()
                            and saved.get('source_sha256') == _sha256(source / 'prices' / path.name)):
                        if code in active_codes:
                            current = pd.read_csv(path, usecols=['date'])
                            if not (pd.to_datetime(current.date) >= pd.Timestamp(start)).any():
                                raise RuntimeError(f'{code}: current member has no new bars')
                        continue
                old = source / 'prices' / path.name
                old_prices = pd.read_csv(old, parse_dates=['date']) if old.exists() else pd.DataFrame()
                begin = start if not old_prices.empty else '2020-08-14'
                recent = fetch_symbol_history(bs, code, begin, end)
                if old_prices.empty and recent.empty:
                    raise RuntimeError(f'{code}: missing historical prices')
                if code in active_codes and recent.empty:
                    raise RuntimeError(f'{code}: current member has no new bars; verify suspension or data source')
                merged = pd.concat([old_prices, recent], ignore_index=True).sort_values('date')
                if merged.duplicated(['date', 'code']).any():
                    raise RuntimeError(f'{code}: overlapping daily data')
                tmp = path.with_suffix('.tmp.gz')
                merged.to_csv(tmp, index=False, compression='gzip')
                tmp.replace(path)
                from .data import _query_rows
                for attempt in range(5):
                    query = bs.query_dividend_data(code=code, year='2026', yearType='operate')
                    try:
                        rows = _query_rows(query)
                        break
                    except RuntimeError:
                        if attempt == 4:
                            raise
                        bs.logout()
                        time.sleep(min(2 ** attempt, 8))
                        if bs.login().error_code != '0':
                            raise RuntimeError('BaoStock relogin failed')
                actions = [dict(zip(query.fields, row)) for row in rows]
                receipt.write_text(json.dumps({'code': code, 'price_sha256': _sha256(path),
                                               'start': start, 'end': end,
                                               'source_sha256': _sha256(old) if old.exists() else None,
                                               'actions_2026': actions}, ensure_ascii=False), encoding='utf-8')
                if (i + 1) % 20 == 0:
                    print(f'shard {shard}: {i + 1}/{len(codes)}', flush=True)
        finally:
            bs.logout()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--target', type=Path, required=True)
    parser.add_argument('--end', default='2026-11-30')
    parser.add_argument('--workers', type=int, default=4)
    args = parser.parse_args()
    source = default_cache_dir()
    target = args.target
    if source.resolve() == target.resolve():
        raise ValueError('target must be a separate cache')
    meta = validate_cache_coverage(source, '2021-01-01', '2026-10-31')
    start = (pd.Timestamp(meta['end_date']) + pd.Timedelta(days=1)).strftime('%Y-%m-%d')
    if pd.Timestamp(args.end) < pd.Timestamp(start):
        raise ValueError('end date must extend the original cache')
    (target / 'prices').mkdir(parents=True, exist_ok=True)
    (target / 'receipts').mkdir(exist_ok=True)
    # The independent, previously fetched membership snapshot must exist.
    member_path = target / 'memberships.csv.gz'
    if not member_path.exists():
        raise FileNotFoundError('A separately fetched membership snapshot is required')
    members = pd.read_csv(member_path, parse_dates=['snapshot_date'])
    old_members = pd.read_csv(source / 'memberships.csv.gz', parse_dates=['snapshot_date'])
    if not set(old_members.code).issubset(set(members.code)):
        raise ValueError('new membership does not cover the original universe')
    if members.snapshot_date.max() < pd.Timestamp(args.end):
        raise ValueError('membership snapshot does not reach end date')
    members = pd.concat([old_members, members[members.snapshot_date > pd.Timestamp(meta['end_date'])]],
                        ignore_index=True).drop_duplicates(['snapshot_date', 'index_name', 'code'])
    members.to_csv(member_path, index=False, compression='gzip')
    codes = sorted(members.code.unique())
    active_codes = set(members.loc[members.snapshot_date == members.snapshot_date.max(), 'code'])
    print(f'Updating {len(codes)} symbols from {start}, workers={args.workers}', flush=True)
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        futures = [pool.submit(worker, i, codes[i::args.workers], str(source), str(target), start, args.end, active_codes)
                   for i in range(args.workers)]
        for future in futures:
            future.result()
    import baostock as bs
    with _baostock_socket_timeout(12), _baostock_network_guard(12):
        if bs.login().error_code != '0':
            raise RuntimeError('benchmark login failed')
        try:
            benchmark_new = fetch_benchmark(bs, start, args.end)
        finally:
            bs.logout()
    benchmark_old = pd.read_csv(source / 'benchmark_csi800.csv.gz', parse_dates=['date'])
    benchmark = pd.concat([benchmark_old, benchmark_new]).sort_values('date')
    if benchmark.date.duplicated().any() or benchmark.date.max() < pd.Timestamp(args.end):
        raise ValueError('benchmark dates overlap or do not reach end date')
    benchmark.to_csv(target / 'benchmark_csi800.csv.gz', index=False, compression='gzip')
    # Copy old audit database; replace only the newly retrieved year.
    db = target / 'corporate_actions.sqlite3'
    shutil.copy2(source / 'corporate_actions.sqlite3', db)
    manifest = []
    with sqlite3.connect(db) as connection:
        for code in codes:
            receipt_path = target / 'receipts' / (code.replace('.', '_') + '.json')
            receipt = json.loads(receipt_path.read_text(encoding='utf-8'))
            path = target / 'prices' / (code.replace('.', '_') + '.csv.gz')
            if _sha256(path) != receipt['price_sha256']:
                raise ValueError(f'{code}: receipt hash mismatch')
            frame = pd.read_csv(path, parse_dates=['date'])
            if code in active_codes and not (frame.date >= pd.Timestamp(start)).any():
                raise ValueError(f'{code}: current member has no recent bars')
            manifest.append({'code': code, 'rows': len(frame), 'min_date': frame.date.min().date().isoformat(),
                             'max_date': frame.date.max().date().isoformat(), 'adjustflag': 3,
                             'sha256': receipt['price_sha256']})
            connection.execute('INSERT OR REPLACE INTO queries (code, year, payload) VALUES (?, ?, ?)',
                               (code, 2026, json.dumps(receipt['actions_2026'], ensure_ascii=False)))
    pd.DataFrame(manifest).to_csv(target / 'manifest.csv', index=False, encoding='utf-8-sig')
    meta.update(end_date=args.end, symbols=len(codes), rows=sum(r['rows'] for r in manifest),
                failed_symbols=[], membership_sha256=_sha256(member_path),
                benchmark_sha256=_sha256(target / 'benchmark_csi800.csv.gz'),
                incremental_from=meta['end_date'])
    (target / 'metadata.json').write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding='utf-8')
    validate_cache_coverage(target, '2021-01-01', args.end)
    print('Completed incremental snapshot; validate corporate-action coverage separately', flush=True)


if __name__ == '__main__':
    main()
