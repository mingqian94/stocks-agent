"""Fast, single-strategy replay over the local public-data cache.

Use this for daily research iterations.  It deliberately avoids downloads,
parameter searches, and result-file writes unless ``--output`` is supplied.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import pandas as pd

from .data import default_cache_dir, load_public_bundle, validate_cache_coverage
from .corporate_action_download import load_complete_actions
from .engine import BacktestConfig, prepare_features, run_backtest
from .experiments import _flat_result, strategy_presets
from .research_library import library_specs, prepare_library_features


def available_specs():
    return {spec.name: spec for spec in strategy_presets() + library_specs()}


def run_quick_backtest(
    strategy_name: str,
    start_date: str,
    end_date: str,
    cache_dir: Path | None = None,
) -> dict:
    """Replay one existing preset using only the requested window plus warmup."""
    specs = available_specs()
    if strategy_name not in specs:
        raise ValueError(f"unknown strategy {strategy_name!r}; choose one of: {', '.join(specs)}")

    cache = cache_dir or default_cache_dir()
    start = pd.Timestamp(start_date)
    end = pd.Timestamp(end_date)
    if end < start:
        raise ValueError("end date must not be before start date")
    validate_cache_coverage(cache, start_date, end_date)
    actions = load_complete_actions(cache, start.year, end.year)
    bundle = load_public_bundle(cache)

    # Prepare from the same full history as the official run. A fixed number
    # of calendar days can fail across long holidays and IPO history gaps.
    warmup_start = bundle.prices['date'].min()
    prices = bundle.prices[bundle.prices["date"].between(warmup_start, end)].copy()
    prepare = prepare_library_features if strategy_name.startswith("lib_") else prepare_features
    prepared = prepare(prices)
    result = run_backtest(
        prepared,
        bundle.memberships,
        bundle.benchmark,
        specs[strategy_name],
        start_date,
        end_date,
        BacktestConfig(personal_dividend_tax=True),
        corporate_actions=actions,
    )
    record = _flat_result(result, "quick_replay")
    record.update(
        strategy_origin="exploratory_library" if strategy_name.startswith("lib_") else "existing_frozen_preset",
        prepared_start_date=warmup_start.date().isoformat(),
        evidence_type="daily_public_data_proxy",
    )
    return record


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Fast local replay of one A-share strategy preset")
    parser.add_argument("--strategy", default="risk_adjusted20_4_ma20", choices=sorted(available_specs()))
    parser.add_argument("--start", default="2025-01-01")
    parser.add_argument("--end", default="2026-10-31")
    parser.add_argument("--cache-dir", type=Path, default=default_cache_dir())
    parser.add_argument("--output", type=Path, help="Optional JSON output path; otherwise prints only")
    return parser


def main() -> None:
    args = build_parser().parse_args()
    record = run_quick_backtest(args.strategy, args.start, args.end, args.cache_dir)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
    fields = [
        "strategy", "start_date", "end_date", "total_return", "max_drawdown", "sharpe",
        "benchmark_total_return", "excess_total_return", "trades", "average_exposure",
    ]
    print(pd.Series({field: record.get(field) for field in fields}).to_string())


if __name__ == "__main__":
    main()
