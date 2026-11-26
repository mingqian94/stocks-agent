import numpy as np
import pandas as pd
from dataclasses import replace

from a_share_lab.research_library import prepare_library_features, score_members, library_specs
from a_share_lab.engine import select_candidates, run_backtest, prepare_features


def bars():
    rows = []
    for code, rate in [("sh.600000", .002), ("sz.000001", .001)]:
        for i, date in enumerate(pd.bdate_range("2023-01-01", periods=140)):
            close = 10 * (1 + rate) ** i
            rows.append(dict(code=code, date=date, open=close, high=close * 1.01,
                             low=close * .99, close=close, preclose=close / (1 + rate),
                             volume=1e8, amount=1e9, turn=1, tradestatus=1,
                             pctChg=rate * 100, isST=0))
    return pd.DataFrame(rows)


def test_features_do_not_change_when_future_bars_are_appended():
    raw = bars().sample(frac=1, random_state=3)
    cutoff = sorted(raw.date.unique())[100]
    short = prepare_library_features(raw[raw.date <= cutoff]).set_index(["code", "date"])
    full = prepare_library_features(raw).set_index(["code", "date"]).loc[short.index]
    pd.testing.assert_frame_equal(short, full)
    assert short.trend_quality25.dropna().gt(0).all()


def test_every_recipe_runs_through_candidate_selection():
    prepared = prepare_library_features(bars())
    day = prepared[prepared.date == prepared.date.max()]
    for spec in library_specs():
        candidates = select_candidates(day, spec)
        assert not candidates.empty
        assert candidates.score.between(0, 1).all()


def test_breadth_gate_and_missing_features():
    prepared = prepare_library_features(bars())
    day = prepared[prepared.date == prepared.date.max()].copy()
    day["signal_price"] = day.ma20 * .9
    assert score_members(day, "lib_multihorizon").isna().all()
    day["reversal5"] = np.nan
    assert score_members(day, "lib_reversal_lowvol").isna().all()


def test_library_backtest_accepts_raw_and_base_features():
    raw = bars()
    members = pd.DataFrame({"snapshot_date": [pd.Timestamp("2022-01-01")] * 2,
                            "code": raw.code.unique()})
    benchmark = raw[raw.code == "sh.600000"][["date", "close"]]
    spec = library_specs()[0]
    results = [run_backtest(data, members, benchmark, spec, "2023-06-01", "2023-07-14")
               for data in (raw, prepare_features(raw), prepare_library_features(raw))]
    for result in results[1:]:
        pd.testing.assert_frame_equal(results[0]["equity_curve"], result["equity_curve"])


def test_reversal_does_not_inherit_trend_exit():
    spec = next(s for s in library_specs() if s.name == "lib_reversal_lowvol")
    assert spec.exit_model == "fixed_only"


def test_weekly_entries_follow_last_available_session_including_holidays():
    raw = bars()
    holiday = pd.Timestamp("2023-07-07")
    raw = raw[raw.date != holiday]
    members = pd.DataFrame({"snapshot_date": [pd.Timestamp("2022-01-01")] * 2,
                            "code": raw.code.unique()})
    benchmark = raw[raw.code == "sh.600000"][["date", "close"]]
    spec = replace(library_specs()[0], entry_frequency="weekly", max_holding_days=2,
                   max_positions=2)
    result = run_backtest(raw, members, benchmark, spec, "2023-06-01", "2023-07-14")
    entries = pd.to_datetime(result["trades"]["entry_date"])
    assert not entries.empty
    assert (entries.dt.day_of_week == 0).all()
    assert pd.Timestamp("2023-07-10") in set(entries)
