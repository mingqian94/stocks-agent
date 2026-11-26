"""Composable close-of-day research features and external-score baselines.

Independent implementations; no third-party strategy code is vendored.
Ranks are deliberately calculated by the engine after point-in-time membership
selection, never across today's survivors or the entire cached universe.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from .engine import StrategySpec, prepare_features


FEATURES = {
    "momentum20": "20-session continuous-price return",
    "momentum60": "60-session continuous-price return",
    "low_volatility": "Negative 20-session daily-return standard deviation",
    "reversal5": "Negative 5-session return",
    "volume_ratio": "Today's volume / preceding 20-session mean volume",
    "trend_quality25": "25-session log-price regression slope * R squared",
    "liquidity20": "20-session mean daily traded value",
    "market_breadth20": "Fraction above MA20 in the supplied point-in-time universe",
}

RECIPES = {
    "lib_momentum_lowvol": {"momentum20": 0.5, "low_volatility": 0.5},
    "lib_multihorizon": {"momentum20": 0.5, "momentum60": 0.5},
    "lib_reversal_lowvol": {"reversal5": 0.5, "low_volatility": 0.5},
    "lib_trend_quality": {"trend_quality25": 1.0},
}


def _trend(values):
    y = np.log(values)
    if not np.isfinite(y).all():
        return np.nan
    x = np.arange(len(y), dtype=float)
    x -= x.mean()
    centered = y - y.mean()
    slope = np.dot(x, centered) / np.dot(x, x)
    variance = np.dot(centered, centered)
    r2 = np.dot(slope * x, slope * x) / variance if variance > 0 else 0.0
    return slope * min(1.0, r2)


def prepare_library_features(prices: pd.DataFrame) -> pd.DataFrame:
    frame = prepare_features(prices)
    grouped = frame.groupby("code", group_keys=False)
    frame["momentum20"] = frame["return_20d"]
    frame["momentum60"] = frame["return_60d"]
    frame["low_volatility"] = -frame["volatility20"]
    frame["reversal5"] = -frame["return_5d"]
    prior_volume = grouped["volume"].transform(lambda s: s.rolling(20).mean().shift(1))
    frame["volume_ratio"] = frame["volume"] / prior_volume.where(prior_volume > 0)
    frame["trend_quality25"] = grouped["signal_price"].transform(
        lambda s: s.rolling(25).apply(_trend, raw=True)
    )
    frame["liquidity20"] = frame["amount20"]
    return frame.replace([np.inf, -np.inf], np.nan)


def score_members(day: pd.DataFrame, recipe: str) -> pd.Series:
    """Called only on the historical membership subset by select_candidates."""
    weights = RECIPES[recipe]
    valid = day[list(weights)].notna().all(axis=1)
    ranks = day.loc[valid, list(weights)].rank(pct=True)
    scores = ranks.mul(pd.Series(weights)).sum(axis=1)
    # Breadth uses members with sufficient history and an actual trading bar.
    breadth_pool = day[(day["tradestatus"] == 1) & day["ma20"].notna()]
    breadth = (breadth_pool["signal_price"] > breadth_pool["ma20"]).mean()
    if recipe != "lib_reversal_lowvol" and (pd.isna(breadth) or breadth < 0.5):
        return pd.Series(np.nan, index=day.index, dtype=float)
    return scores.reindex(day.index)


def library_specs() -> list[StrategySpec]:
    return [StrategySpec(
        name=name, entry_model="library_score", max_positions=15,
        stop_loss=-0.10, take_profit=None, max_holding_days=20,
        minimum_history=125, exit_model="fixed_only" if name == "lib_reversal_lowvol" else "ma20", minimum_external_score=0.5,
    ) for name in RECIPES]
