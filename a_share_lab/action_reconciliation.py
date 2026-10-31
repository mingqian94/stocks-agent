"""Cross-check public action records against observed exchange reference prices."""
from __future__ import annotations

import pandas as pd


def reconcile(prices: pd.DataFrame, actions: pd.DataFrame, start: str = '2021-01-01', end: str = '2026-10-31') -> tuple[pd.DataFrame, dict]:
    bars = prices.sort_values(['code', 'date']).copy()
    bars['prior_close'] = bars.groupby('code')['close'].shift()
    bars = bars[(bars['tradestatus'] == 1) & bars['prior_close'].gt(0) & bars['preclose'].gt(0)]
    bars = bars[bars['date'].between(start, end)]
    fields = ['dividCashPsBeforeTax', 'dividStocksPs', 'dividReserveToStockPs']
    grouped = actions.groupby(['code', 'dividOperateDate'], as_index=False)[fields].sum()
    grouped = grouped[grouped['dividOperateDate'].between(start, end)]
    grouped['has_action'] = True
    check = bars[['code', 'date', 'prior_close', 'preclose']].merge(
        grouped, left_on=['code', 'date'], right_on=['code', 'dividOperateDate'], how='outer')
    has_bar = check['prior_close'].notna()
    has_action = check['has_action'].fillna(False).astype(bool)
    for col in fields:
        check[col] = check[col].fillna(0)
    ratio = check.dividStocksPs + check.dividReserveToStockPs
    check['expected_reference'] = (check.prior_close - check.dividCashPsBeforeTax) / (1 + ratio)
    check['difference'] = check.preclose - check.expected_reference
    # Two cents accommodates quoted price rounding; it is not a proof of
    # correctness for a matched event or a detector for very small dividends.
    changed = (check.preclose - check.prior_close).abs() > 0.02
    mismatch = (check.difference.abs() > 0.02)
    exceptions = check[(has_action & ~has_bar) | (has_bar & (mismatch | (changed & ~has_action)))].copy()
    exceptions['issue'] = 'reference_mismatch'
    exceptions.loc[has_bar & changed & ~has_action, 'issue'] = 'changed_reference_no_dividend_record'
    exceptions.loc[has_action & ~has_bar, 'issue'] = 'action_without_comparable_bar'
    return exceptions, {
        'comparable_bars': int(has_bar.sum()),
        'recorded_action_dates': int(has_action.sum()),
        'exceptions': int(len(exceptions)),
        'changed_reference_no_dividend_record': int((has_bar & changed & ~has_action).sum()),
        'reference_mismatch_with_action': int((has_bar & has_action & mismatch).sum()),
        'action_without_comparable_bar': int((has_action & ~has_bar).sum()),
        'tolerance_yuan': 0.02,
    }
