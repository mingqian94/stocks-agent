import pandas as pd
import pytest
from dataclasses import replace

from a_share_lab.engine import (
    BacktestConfig,
    StrategySpec,
    _stamp_tax,
    _buy_blocked,
    _sell_blocked,
    _metrics,
    _position_scale,
    _lot_size,
    _quantity_step,
    _tick_price,
    _transfer_fee,
    _dividend_tax_rate,
    prepare_features,
    prepare_sequoia_features,
    run_backtest,
    select_candidates,
)
from a_share_lab.horizons import all_frozen_specs, trailing_windows
from a_share_lab.sequoia_x import sequoia_x_specs


def _row(date, code, open_, high, low, close, preclose, amount=500_000_000):
    return {
        "date": pd.Timestamp(date),
        "code": code,
        "open": open_,
        "high": high,
        "low": low,
        "close": close,
        "preclose": preclose,
        "volume": 1_000_000,
        "amount": amount,
        "turn": 3.0,
        "tradestatus": 1,
        "pctChg": (close / preclose - 1) * 100,
        "isST": 0,
    }


def _benchmark(dates):
    return pd.DataFrame(
        {
            "date": pd.to_datetime(dates),
            "close": [100.0 + index for index in range(len(dates))],
        }
    )


def _memberships(codes):
    return pd.DataFrame(
        {
            "snapshot_date": [pd.Timestamp("2023-12-31")] * len(codes),
            "code": codes,
        }
    )


def test_ma20_confirmation_and_buffer_wait_for_next_open():
    dates = pd.bdate_range("2024-01-01", periods=7)
    raw = pd.DataFrame([_row(d, "sh.600000", 10, 10.1, 9.9, 10, 10) for d in dates])
    features = prepare_features(raw)
    features["history_days"] = 100
    features["daily_return"] = .05
    features["previous_day_return"] = .01
    features["ma20"] = 1.0
    features["signal_price"] = [1.1, .99, 1.01, .97, .97, 1.01, 1.01]
    base = StrategySpec(name="test", entry_model="daily_breakout", max_positions=1,
                        stop_loss=-.5, take_profit=None, max_holding_days=None,
                        minimum_history=1, minimum_amount=0, exit_model="ma20")
    exits = []
    for spec in (base, replace(base, ma20_exit_confirm_days=2),
                 replace(base, ma20_exit_buffer=.02)):
        result = run_backtest(features, _memberships(["sh.600000"]), _benchmark(dates),
                              spec, str(dates[0].date()), str(dates[-1].date()))
        exits.append(pd.Timestamp(result["trades"].iloc[0]["exit_date"]))
    assert exits == [dates[2], dates[5], dates[4]]


def test_daily_breakout_uses_previous_day_confirmation():
    prices = pd.DataFrame(
        [
            _row("2024-01-01", "sh.600000", 100, 102, 99, 101, 100),
            _row("2024-01-02", "sh.600000", 101, 107, 101, 106.05, 101),
        ]
    )
    features = prepare_features(prices)
    spec = StrategySpec(
        name="test",
        entry_model="daily_breakout",
        max_positions=2,
        stop_loss=-0.05,
        take_profit=0.08,
        max_holding_days=None,
        minimum_history=1,
    )
    selected = select_candidates(features[features["date"] == pd.Timestamp("2024-01-02")], spec)
    assert selected["code"].tolist() == ["sh.600000"]


def test_high_tight_flag_selects_strong_consolidating_low_volume_stock():
    dates = pd.bdate_range("2024-01-01", periods=40)
    closes = [10.0 + index * 0.25 for index in range(30)] + [17.0] * 10
    rows = []
    for index, (date, close) in enumerate(zip(dates, closes)):
        previous = closes[index - 1] if index else close
        row = _row(date, "sh.600000", close * 0.99, close * 1.01, close * 0.98, close, previous)
        row["volume"] = 30_000 if index == 39 else 100_000
        rows.append(row)

    features = prepare_sequoia_features(pd.DataFrame(rows))
    spec = StrategySpec(
        name="high_tight_flag",
        entry_model="high_tight_flag",
        max_positions=4,
        stop_loss=-0.08,
        take_profit=0.15,
        max_holding_days=20,
        exit_model="ma20",
        minimum_amount=0,
        minimum_history=40,
    )

    selected = select_candidates(features[features["date"] == dates[-1]], spec)

    assert selected["code"].tolist() == ["sh.600000"]


def test_rps120_near_high_keeps_only_top_decile_momentum():
    dates = pd.bdate_range("2023-07-03", periods=121)
    rows = []
    paths = {
        "sh.600000": [10.0 + index / 12 for index in range(121)],
        "sh.600001": [10.0 + index / 120 for index in range(121)],
    }
    for code, closes in paths.items():
        for index, (date, close) in enumerate(zip(dates, closes)):
            previous = closes[index - 1] if index else close
            rows.append(_row(date, code, close, close * 1.01, close * 0.99, close, previous))

    features = prepare_sequoia_features(pd.DataFrame(rows))
    spec = StrategySpec(
        name="rps120_near_high",
        entry_model="rps120_near_high",
        max_positions=4,
        stop_loss=-0.08,
        take_profit=0.15,
        max_holding_days=20,
        exit_model="ma20",
        minimum_amount=0,
        minimum_history=121,
    )

    selected = select_candidates(features[features["date"] == dates[-1]], spec)

    assert selected["code"].tolist() == ["sh.600000"]


def test_rps120_ranks_full_universe_before_liquidity_filter():
    day = pd.DataFrame(
        {
            "code": [f"sh.6000{index:02d}" for index in range(10)],
            "return_120d": list(range(10)),
            "signal_price": [10.0] * 10,
            "high120": [10.0] * 10,
            "tradestatus": [1] * 10,
            "volume": [100_000] * 10,
            "isST": [0] * 10,
            "history_days": [121] * 10,
            "amount": [500_000_000] * 8 + [1_000_000] * 2,
        }
    )
    spec = sequoia_x_specs()[1]

    selected = select_candidates(day, spec)

    assert selected.empty


def test_run_backtest_prepares_sequoia_features_from_raw_prices():
    dates = pd.bdate_range("2024-01-01", periods=42)
    rows = []
    for index, date in enumerate(dates):
        close = 10.0 + min(index, 30) * 0.25
        previous = 10.0 + min(max(index - 1, 0), 30) * 0.25
        row = _row(date, "sh.600000", close, close * 1.01, close * 0.98, close, previous)
        row["volume"] = 30_000 if index == 39 else 100_000
        rows.append(row)
    prices = pd.DataFrame(rows)
    memberships = _memberships(["sh.600000"])
    benchmark = pd.DataFrame({"date": dates, "close": range(100, 100 + len(dates))})
    spec = sequoia_x_specs()[0]

    result = run_backtest(
        prices, memberships, benchmark, spec, str(dates[39].date()), str(dates[-1].date())
    )

    assert not result["equity_curve"].empty


def test_ma5_cross_ma20_volume15_requires_fresh_cross_and_volume_confirmation():
    dates = pd.bdate_range("2024-01-01", periods=21)
    closes = [10.0] * 15 + [9.0] * 5 + [15.0]
    rows = []
    for index, (date, close) in enumerate(zip(dates, closes)):
        previous = closes[index - 1] if index else close
        row = _row(date, "sh.600000", close, close * 1.01, close * 0.99, close, previous)
        row["volume"] = 300_000 if index == 20 else 100_000
        rows.append(row)

    features = prepare_sequoia_features(pd.DataFrame(rows))
    spec = StrategySpec(
        name="ma5_cross_ma20_volume15",
        entry_model="ma5_cross_ma20_volume15",
        max_positions=4,
        stop_loss=-0.08,
        take_profit=0.15,
        max_holding_days=20,
        exit_model="ma20",
        minimum_amount=0,
        minimum_history=21,
    )

    selected = select_candidates(features[features["date"] == dates[-1]], spec)

    assert selected["code"].tolist() == ["sh.600000"]


def test_t_plus_one_prevents_same_day_stop_exit():
    dates = ["2024-01-01", "2024-01-02", "2024-01-03"]
    prices = pd.DataFrame(
        [
            _row(dates[0], "sh.600000", 100, 106, 99, 105, 100),  # signal
            _row(dates[1], "sh.600000", 100, 101, 90, 96, 105),   # buy; same-day stop ignored
            _row(dates[2], "sh.600000", 96, 97, 89, 90, 96),      # T+1 stop can execute
        ]
    )
    spec = StrategySpec(
        name="t1",
        entry_model="daily_breakout",
        max_positions=1,
        stop_loss=-0.05,
        take_profit=None,
        max_holding_days=None,
        minimum_history=1,
        require_previous_day_up=False,
    )
    result = run_backtest(
        prices,
        _memberships(["sh.600000"]),
        _benchmark(dates),
        spec,
        dates[0],
        dates[-1],
    )
    assert len(result["trades"]) == 1
    trade = result["trades"].iloc[0]
    assert trade["entry_date"] == pd.Timestamp("2024-01-02")
    assert trade["exit_date"] == pd.Timestamp("2024-01-03")
    assert trade["reason"] in {"stop", "stop_gap"}


def test_corporate_action_preserves_value_and_waits_for_stock_listing():
    dates = pd.to_datetime(['2024-01-01', '2024-01-02', '2024-01-03', '2024-01-04'])
    prices = pd.DataFrame([
        _row(dates[0], 'sh.600000', 10, 10.6, 9.9, 10.5, 10),
        _row(dates[1], 'sh.600000', 10, 10.1, 9.9, 10, 10.5),
        _row(dates[2], 'sh.600000', 5, 5.1, 4.9, 5, 5),
        _row(dates[3], 'sh.600000', 5, 5.1, 4.9, 5, 5),
    ])
    actions = pd.DataFrame([{'code': 'sh.600000', 'dividRegistDate': dates[1],
        'dividOperateDate': dates[2], 'dividPayDate': dates[2],
        'dividStockMarketDate': dates[3], 'dividStocksPs': 1.0,
        'dividReserveToStockPs': 0, 'dividCashPsBeforeTax': 0}])
    spec = StrategySpec(name='action', entry_model='daily_breakout', max_positions=1,
        stop_loss=-0.05, take_profit=None, max_holding_days=None,
        minimum_history=1, require_previous_day_up=False)
    result = run_backtest(prices, _memberships(['sh.600000']), _benchmark(dates), spec,
        str(dates[0].date()), str(dates[-1].date()), corporate_actions=actions)
    assert result['trades'].empty
    event = result['corporate_action_audit'].iloc[0]
    assert result['open_positions'].iloc[0]['shares'] == 2 * event['shares_at_registration']
    assert event['bonus_shares'] == event['shares_at_registration']
    assert result['equity_curve'].iloc[-1]['equity'] > 990_000


def test_cash_dividend_remains_receivable_after_selling_before_payment():
    dates = pd.to_datetime(['2024-01-01', '2024-01-02', '2024-01-03', '2024-01-04'])
    prices = pd.DataFrame([
        _row(dates[0], 'sh.600000', 10, 10.6, 9.9, 10.5, 10),
        _row(dates[1], 'sh.600000', 10, 10.1, 9.9, 10, 10.5),
        _row(dates[2], 'sh.600000', 9, 9.1, 8.9, 9, 9),
        _row(dates[3], 'sh.600000', 9, 9.1, 8.9, 9, 9),
    ])
    action = pd.DataFrame([{'code': 'sh.600000', 'dividRegistDate': dates[1],
        'dividOperateDate': dates[2], 'dividPayDate': dates[3],
        'dividStockMarketDate': dates[2], 'dividStocksPs': 0,
        'dividReserveToStockPs': 0, 'dividCashPsBeforeTax': 1}])
    spec = StrategySpec(name='dividend', entry_model='daily_breakout', max_positions=1,
        stop_loss=-0.5, take_profit=None, max_holding_days=1,
        minimum_history=1, require_previous_day_up=False)
    result = run_backtest(prices, _memberships(['sh.600000']), _benchmark(dates), spec,
        str(dates[0].date()), str(dates[-1].date()), corporate_actions=action)
    assert result['trades'].iloc[0]['exit_date'] == dates[2]
    assert result['equity_curve'].iloc[2]['equity'] == pytest.approx(result['equity_curve'].iloc[3]['equity'])
    assert result['equity_curve'].iloc[-1]['cash'] > 990_000
    taxed = run_backtest(prices, _memberships(['sh.600000']), _benchmark(dates), spec,
        str(dates[0].date()), str(dates[-1].date()),
        config=BacktestConfig(personal_dividend_tax=True), corporate_actions=action)
    dividend = taxed['corporate_action_audit'].iloc[0]['cash_gross']
    assert taxed['trades'].iloc[0]['dividend_tax'] == pytest.approx(dividend * 0.2)
    assert result['metrics']['final_equity'] - taxed['metrics']['final_equity'] == pytest.approx(dividend * 0.2)


def test_dividend_tax_calendar_thresholds():
    bought = pd.Timestamp('2024-01-31')
    assert _dividend_tax_rate(bought, pd.Timestamp('2024-02-29')) == 0.20
    assert _dividend_tax_rate(bought, pd.Timestamp('2024-03-01')) == 0.10
    assert _dividend_tax_rate(bought, pd.Timestamp('2025-01-31')) == 0.10
    assert _dividend_tax_rate(bought, pd.Timestamp('2025-02-01')) == 0.0


def test_later_slot_targets_total_equity_not_remaining_cash():
    dates = ["2024-01-01", "2024-01-02", "2024-01-03", "2024-01-04"]
    rows = [
        _row(dates[0], "sh.600000", 10, 10.6, 9.9, 10.5, 10),
        _row(dates[0], "sh.600001", 10, 10.1, 9.9, 10.0, 10),
        _row(dates[1], "sh.600000", 10, 10.2, 9.9, 10.1, 10.5),
        _row(dates[1], "sh.600001", 10, 10.6, 9.9, 10.5, 10),
        _row(dates[2], "sh.600000", 10, 10.2, 9.9, 10.1, 10.1),
        _row(dates[2], "sh.600001", 10, 10.2, 9.9, 10.1, 10.5),
        _row(dates[3], "sh.600000", 10, 10.2, 9.9, 10.1, 10.1),
        _row(dates[3], "sh.600001", 10, 10.2, 9.9, 10.1, 10.1),
    ]
    spec = StrategySpec(
        name="sizing",
        entry_model="daily_breakout",
        max_positions=2,
        stop_loss=-0.50,
        take_profit=None,
        max_holding_days=None,
        minimum_history=1,
        require_previous_day_up=False,
    )
    result = run_backtest(
        pd.DataFrame(rows),
        _memberships(["sh.600000", "sh.600001"]),
        _benchmark(dates),
        spec,
        dates[0],
        dates[-1],
    )
    open_positions = result["open_positions"].set_index("code")
    assert (
        open_positions.loc["sh.600001", "shares"]
        * open_positions.loc["sh.600001", "entry_price"]
        > 400_000
    )


def test_stamp_tax_changes_on_2023_reduction_date():
    config = BacktestConfig()
    assert _stamp_tax(pd.Timestamp("2023-08-27"), config) == pytest.approx(0.001)
    assert _stamp_tax(pd.Timestamp("2023-08-28"), config) == pytest.approx(0.0005)
    assert _transfer_fee(pd.Timestamp("2022-04-28"), config) == pytest.approx(0.00002)
    assert _transfer_fee(pd.Timestamp("2022-04-29"), config) == pytest.approx(0.00001)


def test_signal_return_uses_point_in_time_pct_change_not_raw_ex_right_gap():
    row = _row("2024-01-02", "sh.600000", 9, 9.2, 8.9, 9, 10)
    row["pctChg"] = 0.0  # exchange reference was adjusted for a corporate action
    features = prepare_features(pd.DataFrame([row]))
    assert features.iloc[0]["daily_return"] == pytest.approx(0.0)
    assert features.iloc[0]["close"] == pytest.approx(9.0)  # execution price remains raw


def test_star_market_uses_200_share_minimum_lot():
    config = BacktestConfig(lot_size=100)
    assert _lot_size("sh.688001", config) == 200
    assert _lot_size("sh.600000", config) == 100
    assert _quantity_step("sh.688001", config) == 1
    assert _quantity_step("sh.600000", config) == 100


def test_fill_prices_round_adversely_to_one_cent_tick():
    assert _tick_price(10.001, "buy") == pytest.approx(10.01)
    assert _tick_price(10.009, "sell") == pytest.approx(10.00)


def test_one_price_limit_up_is_not_assumed_buyable():
    row = pd.Series(_row("2024-01-02", "sh.600000", 11, 11, 11, 11, 10))
    row["daily_return"] = 0.10
    assert _buy_blocked(row) is True


def test_open_limit_fill_does_not_use_later_high_low_or_volume():
    row = pd.Series(_row('2024-01-02', 'sh.600000', 11, 11, 10.5, 10.8, 10))
    assert _buy_blocked(row)
    row['low'] = 11
    row['close'] = 11
    row['volume'] = 0
    assert _buy_blocked(row)


def test_st_main_board_down_limit_but_growth_board_uses_twenty_percent():
    row = pd.Series(_row('2024-01-02', 'sh.600000', 9.5, 10, 9.5, 9.8, 10))
    row['isST'] = 1
    assert _sell_blocked(row)
    row['code'] = 'sz.300001'
    assert not _sell_blocked(row)


def test_max_drawdown_includes_initial_capital():
    curve = pd.DataFrame({'date': pd.to_datetime(['2024-01-01', '2024-01-02']),
                          'equity': [900_000, 950_000], 'exposure': [0., 0.]})
    assert _metrics(curve, pd.DataFrame(), 1_000_000, 0)['max_drawdown'] == pytest.approx(-0.1)


def test_market_sizing_uses_prior_close_data():
    dates = pd.to_datetime(['2024-01-01', '2024-01-02'])
    market = pd.DataFrame({'close': [110., 80.], 'ma60': [100., 100.]}, index=dates)
    spec = StrategySpec(name='gate', entry_model='daily_breakout', max_positions=1,
                        stop_loss=-0.05, take_profit=None, max_holding_days=None,
                        position_scaling='market_ma60_tiered')
    assert _position_scale(dates[1], market.shift(1), spec) == 1.0


def test_same_bar_stop_and_target_uses_conservative_stop_path():
    dates = ["2024-01-01", "2024-01-02", "2024-01-03"]
    prices = pd.DataFrame(
        [
            _row(dates[0], "sh.600000", 100, 106, 99, 105, 100),
            _row(dates[1], "sh.600000", 100, 102, 98, 100, 105),
            _row(dates[2], "sh.600000", 100, 110, 90, 100, 100),
        ]
    )
    spec = StrategySpec(
        name="path",
        entry_model="daily_breakout",
        max_positions=1,
        stop_loss=-0.05,
        take_profit=0.05,
        max_holding_days=None,
        minimum_history=1,
        require_previous_day_up=False,
    )
    result = run_backtest(
        prices, _memberships(["sh.600000"]), _benchmark(dates), spec, dates[0], dates[-1]
    )
    assert result["trades"].iloc[0]["reason"] == "stop"


def test_final_blocked_position_remains_in_terminal_equity():
    dates = ["2024-01-01", "2024-01-02", "2024-01-03"]
    prices = pd.DataFrame(
        [
            _row(dates[0], "sh.600000", 100, 106, 99, 105, 100),
            _row(dates[1], "sh.600000", 100, 101, 99, 100, 105),
            _row(dates[2], "sh.600000", 90, 90, 90, 90, 100),
        ]
    )
    spec = StrategySpec(
        name="blocked_end",
        entry_model="daily_breakout",
        max_positions=1,
        stop_loss=-0.05,
        take_profit=None,
        max_holding_days=None,
        minimum_history=1,
        require_previous_day_up=False,
    )
    result = run_backtest(
        prices, _memberships(["sh.600000"]), _benchmark(dates), spec, dates[0], dates[-1]
    )
    terminal = result["equity_curve"].iloc[-1]
    assert terminal["positions"] == 1
    assert terminal["equity"] > terminal["cash"]
    assert result["execution_audit"]["open_positions_at_end"] == 1


def test_trailing_windows_are_inclusive_calendar_periods():
    assert trailing_windows("2026-07-31") == {
        "1_month": "2026-07-01",
        "3_months": "2026-05-01",
        "6_months": "2026-02-01",
        "1_year": "2025-08-01",
        "3_years": "2023-08-01",
    }


def test_horizon_runner_keeps_all_frozen_strategy_origins():
    specs = all_frozen_specs()
    assert len(specs) == 21
    assert specs[0][1] == "existing_git"
    assert sum(origin == "first_pass_new" for _, origin in specs) == 16
    assert sum(origin == "posthoc_new" for _, origin in specs) == 4


def test_sequoia_x_specs_freeze_three_hypotheses_under_one_portfolio_shell():
    specs = sequoia_x_specs()

    assert [spec.name for spec in specs] == [
        "high_tight_flag_40_10",
        "rps120_near_high",
        "ma5_cross_ma20_volume15",
    ]
    assert {spec.max_positions for spec in specs} == {4}
    assert {spec.stop_loss for spec in specs} == {-0.08}
    assert {spec.take_profit for spec in specs} == {0.15}
    assert {spec.max_holding_days for spec in specs} == {20}
    assert {spec.exit_model for spec in specs} == {"ma20"}


def test_external_scores_rank_at_close_and_fill_the_winner_next_open():
    dates = ["2024-01-01", "2024-01-02", "2024-01-03"]
    rows = []
    for date in dates:
        rows.extend(
            [
                _row(date, "sh.600000", 10, 10.5, 9.5, 10, 10),
                _row(date, "sh.600001", 20, 21, 19, 20, 20),
            ]
        )
    prices = pd.DataFrame(rows)
    prices["external_score"] = float("nan")
    prices.loc[
        (prices["date"] == pd.Timestamp(dates[0])) & (prices["code"] == "sh.600000"),
        "external_score",
    ] = 0.05
    prices.loc[
        (prices["date"] == pd.Timestamp(dates[0])) & (prices["code"] == "sh.600001"),
        "external_score",
    ] = 0.10
    spec = StrategySpec(
        name="external",
        entry_model="external_score",
        max_positions=1,
        stop_loss=-0.50,
        take_profit=None,
        max_holding_days=None,
        minimum_history=1,
        minimum_external_score=0.0,
    )

    result = run_backtest(
        prices,
        _memberships(["sh.600000", "sh.600001"]),
        _benchmark(dates),
        spec,
        dates[0],
        dates[-1],
    )

    assert list(result["open_positions"]["code"]) == ["sh.600001"]
    assert result["open_positions"].iloc[0]["entry_date"] == pd.Timestamp(dates[1])
