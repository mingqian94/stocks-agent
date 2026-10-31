import socket

import pytest

from a_share_lab.data import _baostock_socket_timeout
from a_share_lab.forward_audit import FROZEN_STRATEGIES, _decision, frozen_specs
from a_share_lab.quick_backtest import available_specs


def test_forward_audit_keeps_only_predeclared_strategies():
    assert tuple(spec.name for spec in frozen_specs()) == FROZEN_STRATEGIES


def test_forward_audit_gates_are_conservative():
    base = {
        "trading_days": 63,
        "max_drawdown": -0.10,
        "excess_total_return": 0.01,
        "high_cost_total_return": 0.01,
    }
    assert _decision({**base, "trading_days": 62}) == "observation_insufficient"
    assert _decision({**base, "trading_days": 62, "max_drawdown": -0.31}) == "reject_drawdown"
    assert _decision({**base, "max_drawdown": -0.31}) == "reject_drawdown"
    assert _decision({**base, "excess_total_return": 0.0}) == "reject_underperform_benchmark"
    assert _decision({**base, "high_cost_total_return": 0.0}) == "reject_high_cost_negative"
    assert _decision(base) == "continue_observation_not_execution_approval"


def test_baostock_timeout_is_scoped_and_validated():
    previous = socket.getdefaulttimeout()
    with _baostock_socket_timeout(1.5):
        assert socket.getdefaulttimeout() == 1.5
    assert socket.getdefaulttimeout() == previous
    with pytest.raises(ValueError):
        with _baostock_socket_timeout(0):
            pass


def test_quick_backtest_exposes_only_existing_presets():
    specs = available_specs()
    assert "daily_breakout_2_fixed" in specs
    assert "risk_adjusted20_4_ma20" in specs
