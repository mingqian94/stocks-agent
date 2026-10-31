"""Resumable, per-symbol/year BaoStock dividend collection in a local SQLite file."""
from __future__ import annotations

import argparse
import json
import sqlite3
import time
from pathlib import Path

import pandas as pd

from .data import _baostock_network_guard, _baostock_socket_timeout, _query_rows, default_cache_dir


def load_complete_actions(cache_dir: Path, start_year: int, end_year: int) -> pd.DataFrame:
    """Require every requested symbol/year response before returning records."""
    members = pd.read_csv(cache_dir / 'memberships.csv.gz')
    required = {(str(code), year) for code in members.code.unique() for year in range(start_year, end_year + 1)}
    database = cache_dir / 'corporate_actions.sqlite3'
    if not database.exists():
        raise FileNotFoundError('Corporate action database missing; run corporate_action_download first')
    with sqlite3.connect(database) as connection:
        entries = connection.execute('SELECT code, year, payload FROM queries').fetchall()
    observed = {(code, year) for code, year, _ in entries}
    missing = required - observed
    if missing:
        raise RuntimeError(f'Corporate action coverage incomplete: {len(missing)}/{len(required)} queries missing')
    records = []
    for code, year, payload in entries:
        if (code, year) in required:
            records.extend(json.loads(payload))
    actions = pd.DataFrame(records).drop_duplicates()
    override_path = Path(__file__).resolve().parents[1] / 'research' / 'corporate_action_overrides.csv'
    if override_path.exists():
        overrides = pd.read_csv(override_path, dtype=str).fillna('')
        overrides = overrides[overrides['code'].isin(members['code'])]
        actions = pd.concat([actions, overrides], ignore_index=True)
    if actions.empty:
        raise RuntimeError('Corporate action source returned no records; refusing silent zero-action run')
    for field in ['dividRegistDate', 'dividOperateDate']:
        actions[field] = pd.to_datetime(actions[field], errors='coerce')
    actions = actions[actions['dividOperateDate'].between(pd.Timestamp(f'{start_year}-01-01'), pd.Timestamp(f'{end_year}-12-31'))].copy()
    missing_dates = actions['dividRegistDate'].isna()
    if missing_dates.any():
        raise RuntimeError(f'{missing_dates.sum()} executed corporate actions have no registration date')
    # BaoStock can repeat the same event with differing announcement metadata
    # or incomplete numeric fields. Deduplicate identical economic terms,
    # while retaining different distributions on the same ex date (which can
    # legitimately be two separately approved cash payments).
    economic = ['dividCashPsBeforeTax', 'dividStocksPs', 'dividReserveToStockPs']
    for field in economic:
        actions[field] = pd.to_numeric(actions[field], errors='coerce').fillna(0.0)
    actions = actions.sort_values(['dividPayDate', 'dividStockMarketDate'], ascending=False, na_position='last')
    actions = actions.drop_duplicates(['code', 'dividRegistDate', 'dividOperateDate', *economic])
    return actions


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--cache-dir', type=Path, default=default_cache_dir())
    parser.add_argument('--start-year', type=int, default=2021)
    parser.add_argument('--end-year', type=int, default=2026)
    parser.add_argument('--shards', type=int, default=1)
    parser.add_argument('--shard', type=int, default=0)
    args = parser.parse_args()
    import baostock as bs

    members = pd.read_csv(args.cache_dir / 'memberships.csv.gz')
    if args.shards < 1 or not 0 <= args.shard < args.shards:
        raise ValueError('invalid shard configuration')
    all_codes = sorted(members.code.unique())
    codes = [code for index, code in enumerate(all_codes) if index % args.shards == args.shard]
    database = args.cache_dir / 'corporate_actions.sqlite3'
    connection = sqlite3.connect(database)
    connection.execute('CREATE TABLE IF NOT EXISTS queries (code TEXT, year INTEGER, payload TEXT NOT NULL, PRIMARY KEY(code, year))')
    pending = [(code, year) for code in codes for year in range(args.start_year, args.end_year + 1)
               if connection.execute('SELECT 1 FROM queries WHERE code=? AND year=?', (code, year)).fetchone() is None]
    total = len(codes) * (args.end_year - args.start_year + 1)
    print(f'Completed {total-len(pending)}/{total}; remaining {len(pending)}', flush=True)
    with _baostock_socket_timeout(15), _baostock_network_guard(15):
        login = bs.login()
        if login.error_code != '0':
            raise RuntimeError(f'BaoStock login failed: {login.error_msg}')
        try:
            for index, (code, year) in enumerate(pending, 1):
                for attempt in range(3):
                    try:
                        result = bs.query_dividend_data(code=code, year=str(year), yearType='operate')
                        records = [dict(zip(result.fields, row)) for row in _query_rows(result)]
                        connection.execute('INSERT INTO queries VALUES (?, ?, ?)', (code, year, json.dumps(records, ensure_ascii=False)))
                        connection.commit()
                        break
                    except Exception:
                        if attempt == 2:
                            raise
                        try:
                            bs.logout()
                        except Exception:
                            pass
                        time.sleep(attempt + 1)
                        login = bs.login()
                        if login.error_code != '0':
                            raise RuntimeError(f'BaoStock relogin failed: {login.error_msg}')
                if index % 25 == 0 or index == len(pending):
                    print(f'Completed {total-len(pending)+index}/{total}', flush=True)
        finally:
            bs.logout()
            connection.close()


if __name__ == '__main__':
    main()
