"""Retrospective November replay from the existing 2025 start."""
from dataclasses import replace
import argparse
from pathlib import Path
import json
import pandas as pd
from .data import load_public_bundle, validate_cache_coverage
from .corporate_action_download import load_complete_actions
from .action_reconciliation import reconcile
from .engine import BacktestConfig, run_backtest
from .research_library import library_specs, prepare_library_features
from .library_validation import fingerprints


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--cache-dir', type=Path, default=Path('data/a_share_lab_20261130'))
    parser.add_argument('--output-dir', type=Path, required=True)
    args = parser.parse_args()
    cache = args.cache_dir.resolve()
    out = args.output_dir
    out.mkdir(parents=True, exist_ok=False)
    validate_cache_coverage(cache, '2021-01-01', '2026-11-30')
    actions = load_complete_actions(cache, 2021, 2026)
    bundle = load_public_bundle(cache)
    errors, quality = reconcile(bundle.prices, actions, '2026-11-01', '2026-11-30')
    errors.to_csv(out / 'reference_exceptions.csv', index=False)
    (out / 'reference_quality.json').write_text(json.dumps(quality, indent=2), encoding='utf-8')
    spec = replace(next(s for s in library_specs() if s.name == 'lib_momentum_lowvol'),
                   take_profit=.20)
    print('Preparing features', flush=True)
    prices = prepare_library_features(bundle.prices)
    records = []
    for label, config in [('base', BacktestConfig(personal_dividend_tax=True)),
                          ('high', BacktestConfig(personal_dividend_tax=True, commission_rate=.0005, slippage_bps=10))]:
        print(label, flush=True)
        r = run_backtest(prices, bundle.memberships, bundle.benchmark, spec,
                         '2025-01-01', '2026-11-30', config, corporate_actions=actions)
        curve = r['equity_curve'].set_index('date')
        monthly = curve.loc[pd.Timestamp('2026-11-30'), 'equity'] / curve.loc[pd.Timestamp('2026-10-30'), 'equity'] - 1
        bm = bundle.benchmark.set_index('date')
        benchmark = bm.loc[pd.Timestamp('2026-11-30'), 'close'] / bm.loc[pd.Timestamp('2026-10-30'), 'close'] - 1
        positions = pd.concat([r['trades'][['code','entry_date','exit_date']],
                               r['open_positions'][['code','entry_date']].assign(exit_date=pd.Timestamp('2026-11-30'))])
        held = errors.merge(positions, on='code', how='inner')
        held = held[(held['date'] > held['entry_date']) & (held['date'] <= held['exit_date'])]
        held.to_csv(out / f'{label}_held_reference_exceptions.csv', index=False)
        records.append({'cost_case': label, 'november_return': monthly, 'benchmark_return': benchmark,
                        'total_return_2025_start': r['metrics']['total_return'],
                        'max_drawdown_2025_start': r['metrics']['max_drawdown'],
                        'open_positions': len(r['open_positions']), 'held_reference_exceptions': len(held)})
        r['equity_curve'].to_csv(out / f'{label}_equity.csv', index=False)
        r['trades'].to_csv(out / f'{label}_trades.csv', index=False)
    (out / 'result.json').write_text(json.dumps({'records': records, 'quality': quality,
        'evidence': 'retrospective replay; strategy selected after viewing history, not live trading',
        'fingerprints': fingerprints(cache)}, ensure_ascii=False, indent=2, default=str), encoding='utf-8')
    print(json.dumps(records, ensure_ascii=False, indent=2), flush=True)


if __name__ == '__main__':
    main()
