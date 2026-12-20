"""Unit tests for the equal-dollar position sizer."""

from __future__ import annotations

import pandas as pd

from ptp.core.registry import get
from ptp.core.types import Pair, PortfolioState, RiskParams, make_pair_id
from ptp.risk.equal_dollar import EqualDollarSizer


def _pair() -> Pair:
    return Pair(
        pair_id=make_pair_id("AAA", "BBB"),
        ticker_a="AAA",
        ticker_b="BBB",
        hedge_ratio=2.0,
        intercept=0.0,
        half_life=20.0,
        pvalue=0.01,
        spread_mean=0.0,
        spread_std=0.01,
        formation_start=pd.Timestamp("2015-01-01").date(),
        formation_end=pd.Timestamp("2015-12-31").date(),
    )


def _state(equity: float) -> PortfolioState:
    return PortfolioState(date=pd.Timestamp("2016-01-04").date(), cash=equity, equity=equity)


def test_registered_under_equal_dollar():
    assert get("sizer", "equal_dollar") is EqualDollarSizer


def test_dollar_neutral_quantities():
    sizer = EqualDollarSizer()
    params = RiskParams(capital_per_pair=0.1)  # 0.1 * 1_000_000 = 100_000 per leg
    qty_a, qty_b = sizer.size(_pair(), 1, 50.0, 100.0, _state(1_000_000), params)
    assert qty_a == 2000.0  # +100_000 / 50
    assert qty_b == -1000.0  # -100_000 / 100
    assert abs(qty_a * 50.0) == abs(qty_b * 100.0)  # equal dollars, dollar-neutral


def test_direction_minus_one_flips_signs():
    sizer = EqualDollarSizer()
    qty_a, qty_b = sizer.size(_pair(), -1, 50.0, 100.0, _state(1_000_000), RiskParams())
    assert qty_a < 0 and qty_b > 0


def test_rejects_bad_inputs():
    sizer, params, st = EqualDollarSizer(), RiskParams(), _state(1_000_000)
    assert sizer.size(_pair(), 0, 50.0, 100.0, st, params) == (0.0, 0.0)
    assert sizer.size(_pair(), 1, 0.0, 100.0, st, params) == (0.0, 0.0)
    assert sizer.size(_pair(), 1, 50.0, 100.0, _state(0.0), params) == (0.0, 0.0)


def test_hedge_ratio_mode_uses_beta():
    params = RiskParams(dollar_neutral=False, capital_per_pair=0.1)
    qty_a, qty_b = EqualDollarSizer().size(_pair(), 1, 50.0, 100.0, _state(1_000_000), params)
    assert qty_b == -2.0 * qty_a  # beta = 2.0


def test_integer_shares_truncate_and_can_reject():
    params = RiskParams(allow_fractional_shares=False, capital_per_pair=0.1)
    qty_a, qty_b = EqualDollarSizer().size(_pair(), 1, 33.0, 100.0, _state(1_000_000), params)
    assert qty_a == float(int(qty_a)) and qty_b == float(int(qty_b))
    # Tiny equity -> less than one share per leg -> rejected.
    assert EqualDollarSizer().size(_pair(), 1, 50.0, 100.0, _state(100.0), params) == (0.0, 0.0)
