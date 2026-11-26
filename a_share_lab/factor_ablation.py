"""Exploratory factor ablation with identical execution and portfolio rules."""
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
from .research_library import RECIPES, library_specs, prepare_library_features


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--output-dir', type=Path, required=True)
    args = parser.parse_args()
    out = args.output_dir
    out.mkdir(parents=True, exist_ok=False)
    cache = default_cache_dir()
    validate_cache_coverage(cache, '2021-01-01', '2026-10-31')
    actions = load_complete_actions(cache, 2021, 2026)
    bundle = load_public_bundle(cache)
    RECIPES.update({'ablation_momentum20': {'momentum20': 1.0},
                    'ablation_lowvol': {'low_volatility': 1.0}})
    base_spec = next(s for s in library_specs() if s.name == 'lib_momentum_lowvol')
    configs = {'base': BacktestConfig(personal_dividend_tax=True),
               'high_cost': BacktestConfig(personal_dividend_tax=True, commission_rate=.0005, slippage_bps=10)}
    (out / 'protocol.json').write_text(json.dumps({
        'evidence': 'exploratory; historical periods already inspected',
        'recipes': {k: RECIPES[k] for k in ('ablation_momentum20', 'ablation_lowvol', 'lib_momentum_lowvol')},
        'spec_template': asdict(base_spec), 'costs': {k: asdict(v) for k, v in configs.items()},
        'sha256': fingerprints(cache),
        'limits': ['daily-bar execution proxy', 'semiannual membership approximation',
                   'price-index benchmark', 'no causal inference or independent out-of-sample evidence'],
    }, ensure_ascii=False, indent=2), encoding='utf-8')
    print('Preparing features', flush=True)
    features = prepare_library_features(bundle.prices)
    records, years = [], []
    for name in ('ablation_momentum20', 'ablation_lowvol', 'lib_momentum_lowvol'):
        for split, start, end in [('2021_2024', '2021-01-01', '2024-12-31'),
                                  ('2025_2026', '2025-01-01', '2026-10-31')]:
            for label, config in configs.items():
                print(name, split, label, flush=True)
                result = run_backtest(features, bundle.memberships, bundle.benchmark,
                                      replace(base_spec, name=name), start, end, config,
                                      corporate_actions=actions)
                records.append(dict(_flat_result(result, split), cost_case=label))
                years.extend(dict(r, cost_case=label) for r in _annual_rows(result, split))
                result['trades'].to_csv(out / f'{name}_{split}_{label}_trades.csv', index=False)
                result['equity_curve'].to_csv(out / f'{name}_{split}_{label}_equity.csv', index=False)
                pd.DataFrame(records).to_csv(out / 'summary.csv', index=False)
                pd.DataFrame(years).to_csv(out / 'annual.csv', index=False)
    print('Complete', flush=True)


if __name__ == '__main__':
    main()
