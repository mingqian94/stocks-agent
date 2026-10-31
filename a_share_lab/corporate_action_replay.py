"""Exploratory replay with action records collected from old held positions.

The source is incomplete and the outcome must not be used for strategy selection.
"""
from pathlib import Path

import pandas as pd

from .data import load_public_bundle
from .engine import prepare_features, run_backtest
from .experiments import _flat_result, strategy_presets


def main():
    directory = Path('research/results/corporate_action_audit')
    actions = pd.read_csv(directory / 'dividend_records.csv')
    bundle = load_public_bundle()
    prices = prepare_features(bundle.prices)
    records = []
    for spec in strategy_presets():
        if spec.name not in ('daily_breakout_2_fixed', 'risk_adjusted20_4_ma20'):
            continue
        for start, end, split in [('2021-01-01', '2024-12-31', 'train'), ('2025-01-01', '2026-10-31', 'test')]:
            print(f'Replay {spec.name} {split}', flush=True)
            result = run_backtest(prices, bundle.memberships, bundle.benchmark, spec, start, end, corporate_actions=actions)
            row = _flat_result(result, split)
            row['applied_actions'] = len(result['corporate_action_audit'])
            row['action_data_status'] = 'incomplete_old_positions_only_exploratory'
            records.append(row)
            result['corporate_action_audit'].to_csv(directory / f'{spec.name}_{split}_applied.csv', index=False, encoding='utf-8-sig')
    pd.DataFrame(records).to_csv(directory / 'exploratory_replay.csv', index=False, encoding='utf-8-sig')


if __name__ == '__main__':
    main()
