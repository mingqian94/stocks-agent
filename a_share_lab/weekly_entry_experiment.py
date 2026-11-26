"""Compare daily and weekly entries; all exits remain daily."""
from dataclasses import asdict, replace
from pathlib import Path
import argparse
import json
import pandas as pd
from .data import default_cache_dir, load_public_bundle, validate_cache_coverage
from .corporate_action_download import load_complete_actions
from .engine import BacktestConfig, run_backtest
from .experiments import _flat_result, _annual_rows
from .library_validation import fingerprints
from .research_library import library_specs, prepare_library_features


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--output-dir', required=True, type=Path)
    out = parser.parse_args().output_dir
    out.mkdir(parents=True, exist_ok=False)
    cache = default_cache_dir()
    validate_cache_coverage(cache, '2021-01-01', '2026-10-31')
    actions = load_complete_actions(cache, 2021, 2026)
    bundle = load_public_bundle(cache)
    spec = next(s for s in library_specs() if s.name == 'lib_momentum_lowvol')
    costs = {'base': BacktestConfig(personal_dividend_tax=True),
             'high': BacktestConfig(personal_dividend_tax=True, commission_rate=.0005, slippage_bps=10)}
    (out / 'protocol.json').write_text(json.dumps({
        'status': 'exploratory historical; not an unseen test',
        'weekly_rule': 'entry signal on last trading session of week, execution next session; exits and stops remain daily',
        'specs': {frequency: asdict(replace(spec, entry_frequency=frequency)) for frequency in ('daily', 'weekly')},
        'configs': {k: asdict(v) for k, v in costs.items()},
        'sha256': fingerprints(cache)}, ensure_ascii=False, indent=2), encoding='utf-8')
    print('Preparing features', flush=True)
    prices = prepare_library_features(bundle.prices)
    rows, years = [], []
    for frequency in ('daily', 'weekly'):
        for split, start, end in [('2021_2024', '2021-01-01', '2024-12-31'),
                                  ('2025_2026', '2025-01-01', '2026-10-31')]:
            for cost, config in costs.items():
                print(frequency, split, cost, flush=True)
                result = run_backtest(prices, bundle.memberships, bundle.benchmark,
                                      replace(spec, entry_frequency=frequency), start, end,
                                      config, corporate_actions=actions)
                rows.append(dict(_flat_result(result, split), frequency=frequency, cost_case=cost))
                years.extend(dict(row, frequency=frequency, cost_case=cost) for row in _annual_rows(result, split))
                prefix = f'{frequency}_{split}_{cost}'
                result['trades'].to_csv(out / f'{prefix}_trades.csv', index=False)
                result['equity_curve'].to_csv(out / f'{prefix}_equity.csv', index=False)
                pd.DataFrame(rows).to_csv(out / 'summary.csv', index=False)
                pd.DataFrame(years).to_csv(out / 'annual.csv', index=False)
    print('Complete', flush=True)


if __name__ == '__main__':
    main()
