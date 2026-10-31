"""Audit the two frozen strategies during a forward observation period.

This produces a daily-public-data proxy audit, not a broker or paper-trading
statement.  It deliberately selects no parameters and cannot submit orders.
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


FROZEN_STRATEGIES = ("daily_breakout_2_fixed", "risk_adjusted20_4_ma20")
MAX_DRAWDOWN_LIMIT = -0.30
MIN_OBSERVATION_DAYS = 63


def frozen_specs():
    """Return only the two strategies selected before the forward period."""
    by_name = {spec.name: spec for spec in strategy_presets()}
    return [by_name[name] for name in FROZEN_STRATEGIES]


def _decision(record: dict) -> str:
    """Apply predeclared gates without using results to select a strategy."""
    if record["max_drawdown"] < MAX_DRAWDOWN_LIMIT:
        return "reject_drawdown"
    if record["trading_days"] < MIN_OBSERVATION_DAYS:
        return "observation_insufficient"
    if record["excess_total_return"] <= 0:
        return "reject_underperform_benchmark"
    if record["high_cost_total_return"] <= 0:
        return "reject_high_cost_negative"
    return "continue_observation_not_execution_approval"


def run_forward_audit(
    start_date: str = "2026-08-01",
    end_date: str = "2026-10-31",
    cache_dir: Path | None = None,
    output_dir: Path | None = None,
) -> pd.DataFrame:
    """Run frozen strategies over a new period and write auditable summaries."""
    cache = cache_dir or default_cache_dir()
    validate_cache_coverage(cache, start_date, end_date)
    actions = load_complete_actions(cache, pd.Timestamp(start_date).year, pd.Timestamp(end_date).year)
    bundle = load_public_bundle(cache)
    prices = prepare_features(bundle.prices)
    output = output_dir or Path(__file__).resolve().parents[1] / "research" / "results" / "forward_current"
    output.mkdir(parents=True, exist_ok=True)
    standard = BacktestConfig(personal_dividend_tax=True)
    high_cost = BacktestConfig(commission_rate=0.0005, slippage_bps=10.0, personal_dividend_tax=True)
    records: list[dict] = []

    for spec in frozen_specs():
        result = run_backtest(
            prices, bundle.memberships, bundle.benchmark, spec, start_date, end_date, standard,
            corporate_actions=actions,
        )
        stressed = run_backtest(
            prices, bundle.memberships, bundle.benchmark, spec, start_date, end_date, high_cost,
            corporate_actions=actions,
        )
        record = _flat_result(result, "forward_observation")
        record.update(
            strategy_origin="previously_defined_preset_no_contemporaneous_run_proof",
            trading_days=int(len(result["equity_curve"])),
            high_cost_total_return=stressed["metrics"]["total_return"],
            high_cost_max_drawdown=stressed["metrics"]["max_drawdown"],
            high_cost_case="commission_5bp_slippage_10bp",
            evidence_type="retrospective_daily_public_data_proxy",
        )
        record["decision"] = _decision(record)
        records.append(record)

    frame = pd.DataFrame(records).sort_values("strategy")
    frame.to_csv(output / "a_share_forward_audit.csv", index=False, encoding="utf-8-sig")
    payload = {
        "period": {"start_date": start_date, "end_date": end_date},
        "evidence_type": "retrospective_daily_public_data_proxy_not_prospective_or_broker_execution",
        "frozen_strategies": list(FROZEN_STRATEGIES),
        "gates": {
            "minimum_observation_days": MIN_OBSERVATION_DAYS,
            "maximum_drawdown": MAX_DRAWDOWN_LIMIT,
            "must_outperform_csi800": True,
            "high_cost_total_return_must_be_positive": True,
        },
        "records": frame.to_dict(orient="records"),
    }
    (output / "a_share_forward_audit.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, default=str), encoding="utf-8"
    )
    return frame


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Audit frozen A-share strategies in a forward period")
    parser.add_argument("--start", default="2026-08-01")
    parser.add_argument("--end", default="2026-10-31")
    parser.add_argument("--cache-dir", type=Path, default=default_cache_dir())
    parser.add_argument(
        "--output-dir", type=Path,
        default=Path(__file__).resolve().parents[1] / "research" / "results" / "forward_current",
    )
    return parser


def main() -> None:
    args = build_parser().parse_args()
    frame = run_forward_audit(args.start, args.end, args.cache_dir, args.output_dir)
    columns = [
        "strategy", "total_return", "benchmark_total_return", "excess_total_return",
        "max_drawdown", "high_cost_total_return", "trading_days", "decision",
    ]
    print(frame[columns].to_string(index=False))


if __name__ == "__main__":
    main()
