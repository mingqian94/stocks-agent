"""Identify reference-price discontinuities crossed by historical positions.

Candidates are not assumed to be dividends: actual corporate-action records
are required to calculate cash and stock entitlements.
"""
from __future__ import annotations

import argparse
from pathlib import Path

import pandas as pd

from .data import load_public_bundle, _baostock_network_guard, _baostock_socket_timeout, _query_rows
from .engine import BacktestConfig, prepare_features, run_backtest
from .experiments import strategy_presets


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--output-dir', type=Path, required=True)
    args = parser.parse_args()
    bundle = load_public_bundle()
    raw = bundle.prices.sort_values(['code', 'date']).copy()
    raw['prior_close'] = raw.groupby('code')['close'].shift()
    raw['reference_gap'] = raw['preclose'] / raw['prior_close'] - 1
    candidates = raw[(raw['reference_gap'].abs() > 0.005) & (raw['tradestatus'] == 1)][
        ['code', 'date', 'prior_close', 'preclose', 'reference_gap']
    ]
    prices = prepare_features(bundle.prices)
    output = []
    for spec in strategy_presets():
        for start, end, split in [('2021-01-01', '2024-12-31', 'train'),
                                  ('2025-01-01', '2026-10-31', 'test')]:
            result = run_backtest(prices, bundle.memberships, bundle.benchmark, spec, start, end, BacktestConfig())
            trades = result['trades'].copy()
            opens = result['open_positions'].copy()
            if not opens.empty:
                opens['exit_date'] = pd.Timestamp(end) + pd.Timedelta(days=1)
                trades = pd.concat([trades, opens], ignore_index=True)
            if trades.empty:
                continue
            joined = trades.merge(candidates, on='code', how='inner')
            joined = joined[(joined['date'] > joined['entry_date']) & (joined['date'] <= joined['exit_date'])].copy()
            joined.insert(0, 'strategy', spec.name)
            joined.insert(1, 'split', split)
            output.append(joined)
            print(f'{spec.name} {split}: {len(joined)} candidate held-position events', flush=True)
    args.output_dir.mkdir(parents=True, exist_ok=True)
    pd.concat(output, ignore_index=True).to_csv(args.output_dir / 'held_reference_gap_candidates.csv', index=False, encoding='utf-8-sig')


def fetch_action_records(path: Path, output: Path):
    import baostock as bs
    candidates = pd.read_csv(path, parse_dates=['date'])
    pairs = candidates.assign(year=candidates['date'].dt.year)[['code', 'year']].drop_duplicates()
    rows = []
    failures = []
    with _baostock_socket_timeout(15), _baostock_network_guard(15):
        login = bs.login()
        if login.error_code != '0':
            raise RuntimeError(f'BaoStock login failed: {login.error_msg}')
        try:
            for number, pair in enumerate(pairs.itertuples(index=False), 1):
                try:
                    result = bs.query_dividend_data(code=pair.code, year=str(pair.year), yearType='operate')
                    for values in _query_rows(result):
                        rows.append(dict(zip(result.fields, values)))
                except Exception as error:
                    failures.append({'code': pair.code, 'year': pair.year, 'error': str(error)})
                if number % 25 == 0 or number == len(pairs):
                    print(f'Actions {number}/{len(pairs)} failures={len(failures)}', flush=True)
        finally:
            bs.logout()
    pd.DataFrame(rows).drop_duplicates().to_csv(output / 'dividend_records.csv', index=False, encoding='utf-8-sig')
    pd.DataFrame(failures, columns=['code', 'year', 'error']).to_csv(output / 'dividend_failures.csv', index=False, encoding='utf-8-sig')
    if failures:
        raise RuntimeError(f'{len(failures)} dividend queries failed; audit is incomplete')


if __name__ == '__main__':
    main()
