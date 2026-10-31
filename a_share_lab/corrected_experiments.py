"""Full stock-universe replay gated on completed corporate-action downloads."""
from pathlib import Path
import argparse
import json
import pandas as pd

from .corporate_action_download import load_complete_actions
from .data import default_cache_dir, load_public_bundle
from .experiments import run_experiments
from .action_reconciliation import reconcile


def write_fractional_audit(out: Path, actions: pd.DataFrame):
    held = pd.read_csv(out / 'corporate_actions_held.csv', parse_dates=['registration_date', 'operate_date'])
    matched = held.merge(actions, left_on=['code', 'registration_date', 'operate_date'],
                         right_on=['code', 'dividRegistDate', 'dividOperateDate'])
    raw = matched.shares_at_registration * (matched.dividStocksPs + matched.dividReserveToStockPs)
    fractional = matched[(raw - raw.round()).abs() > 1e-7].copy()
    fractional['unrounded_bonus_shares'] = raw.loc[fractional.index]
    fractional.to_csv(out / 'held_fractional_stock.csv', index=False, encoding='utf-8-sig')


def write_comparison(out: Path, held: pd.DataFrame):
    latest = pd.read_csv(out / 'a_share_strategy_summary.csv')
    previous = pd.read_csv(out.parent / 'corrected_2026_10_31' / 'a_share_strategy_summary.csv')
    comparison = latest[['strategy', 'split', 'total_return', 'max_drawdown']].merge(
        previous[['strategy', 'split', 'total_return', 'max_drawdown']],
        on=['strategy', 'split'], suffixes=('_tax', '_gross'))
    # The earlier gross run lacks verified manual overrides; this is a combined
    # tax-and-source-corrections comparison, not a pure estimate of tax cost.
    comparison['combined_return_change'] = comparison.total_return_tax - comparison.total_return_gross
    counts = held.groupby(['strategy', 'split']).size().rename('held_reference_exceptions').reset_index()
    comparison = comparison.merge(counts, on=['strategy', 'split'], how='left')
    comparison['held_reference_exceptions'] = comparison.held_reference_exceptions.fillna(0).astype(int)
    comparison.to_csv(out / 'tax_and_exception_comparison.csv', index=False, encoding='utf-8-sig')
    prior_path = out.parent / 'taxed_audited_2026_10_31' / 'a_share_strategy_summary.csv'
    if prior_path.exists():
        prior = pd.read_csv(prior_path)
        delta = latest[['strategy', 'split', 'total_return', 'max_drawdown']].merge(
            prior[['strategy', 'split', 'total_return', 'max_drawdown']],
            on=['strategy', 'split'], suffixes=('_fixed', '_prior'))
        delta['return_change'] = delta.total_return_fixed - delta.total_return_prior
        delta = delta.merge(counts, on=['strategy', 'split'], how='left')
        delta['held_reference_exceptions'] = delta.held_reference_exceptions.fillna(0).astype(int)
        delta.to_csv(out / 'open_fix_vs_previous.csv', index=False, encoding='utf-8-sig')


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--output-dir', type=Path, default=Path(__file__).resolve().parents[1] / 'research' / 'results' / 'open_safe_2026_10_31')
    args = parser.parse_args()
    cache = default_cache_dir()
    actions = load_complete_actions(cache, 2021, 2026)
    out = args.output_dir
    out.mkdir(parents=True, exist_ok=True)
    print('Checking reference-price reconciliation', flush=True)
    prices = load_public_bundle(cache).prices
    exceptions, quality = reconcile(prices, actions)
    exceptions = exceptions[exceptions['date'].isna() | exceptions['date'].between('2021-01-01', '2026-10-31')]
    exceptions.to_csv(out / 'reference_exceptions.csv', index=False, encoding='utf-8-sig')
    (out / 'reference_quality.json').write_text(json.dumps(quality, ensure_ascii=False, indent=2), encoding='utf-8')
    del prices, exceptions
    (out / 'assumptions.json').write_text(json.dumps({
        'corporate_action_source': 'BaoStock query_dividend_data, yearType=operate',
        'coverage': 'all membership symbols, all calendar years 2021-2026',
        'action_records': len(actions),
        'manual_overrides': 'research/corporate_action_overrides.csv, backed by company announcements',
        'cash_dividend_tax': 'individual full-lot holding-period tax deducted on sale; no deferred tax provision for open positions',
        'bonus_stock': 'whole position blocked from sale until bonus shares listed',
        'opening_fills': 'blocked at opening price limit; no intraday unlock assumed at the open',
        'st_limit': 'main board 5%; STAR and ChiNext 20%',
        'benchmark': 'CSI800 price index, no dividend reinvestment',
        'unsupported': ['rights issues', 'fractional shares rounded approximately', 'partial sales / multiple acquisition lots', 'open-position unrealized tax liability'],
        'data_quality': 'successful empty responses are not independently verified',
    }, ensure_ascii=False, indent=2), encoding='utf-8')
    run_experiments('2021-01-01', '2024-12-31', '2025-01-01', '2026-10-31', cache, out, corporate_actions=actions, personal_dividend_tax=True)
    positions = pd.read_csv(out / 'positions.csv', parse_dates=['entry_date', 'exit_date'])
    exceptions = pd.read_csv(out / 'reference_exceptions.csv', parse_dates=['date', 'dividOperateDate'])
    exceptions['event_date'] = exceptions['date'].fillna(exceptions['dividOperateDate'])
    held = positions.merge(exceptions, on='code', how='inner')
    held = held[(held.event_date > held.entry_date) & (held.event_date <= held.exit_date)]
    held.to_csv(out / 'held_reference_exceptions.csv', index=False, encoding='utf-8-sig')
    write_fractional_audit(out, actions)
    write_comparison(out, held)


if __name__ == '__main__':
    main()
