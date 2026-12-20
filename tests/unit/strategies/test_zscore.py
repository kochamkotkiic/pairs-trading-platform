"""Unit tests for the z-score strategy."""

from __future__ import annotations

import numpy as np
import pandas as pd

from ptp.core.registry import get
from ptp.core.schemas import SIGNAL_EVENTS, check_signals
from ptp.core.types import Pair, make_pair_id
from ptp.strategies.zscore import ZScoreParams, ZScoreStrategy


def _pair(half_life: float = 100.0) -> Pair:
    return Pair(
        pair_id=make_pair_id("AAA", "BBB"),
        ticker_a="AAA",
        ticker_b="BBB",
        hedge_ratio=1.0,
        intercept=0.0,
        half_life=half_life,
        pvalue=0.01,
        spread_mean=0.0,
        spread_std=0.01,
        formation_start=pd.Timestamp("2015-01-01").date(),
        formation_end=pd.Timestamp("2015-12-31").date(),
    )


def _prices_from_spread(spread: np.ndarray) -> pd.DataFrame:
    # ticker_b held at 1.0 (log 0) so spread = log(price_a); hedge_ratio=1, intercept=0.
    idx = pd.bdate_range("2016-01-01", periods=len(spread))
    return pd.DataFrame({"AAA": np.exp(spread), "BBB": np.ones(len(spread))}, index=idx)


def test_registered_under_zscore():
    assert get("strategy", "zscore") is ZScoreStrategy


def test_output_is_valid_and_events_paired():
    rng = np.random.default_rng(0)
    s = np.zeros(400)
    for i in range(1, 400):
        s[i] = 0.9 * s[i - 1] + rng.normal(0, 0.01)  # mean-reverting, crosses +/-2 sigma
    prices = _prices_from_spread(s)
    strat = ZScoreStrategy()
    start, end = prices.index[80], prices.index[-1]
    sig = strat.generate_signals(prices, [_pair()], start, end, ZScoreParams())

    check_signals(sig)  # schema + valid targets/events + no duplicate (date, pair)
    assert set(sig["event"]) <= SIGNAL_EVENTS
    assert (sig["date"] >= start).all() and (sig["date"] <= end).all()

    # Every move to target 0 right after a non-zero position must carry an exit_* event.
    prev = 0
    for row in sig.itertuples(index=False):
        if prev != 0 and row.target == 0:
            assert row.event.startswith("exit_")
        prev = row.target
    assert (sig["event"] == "entry").any()


def test_long_entry_on_deep_negative_z():
    s = np.concatenate([np.full(40, 0.0) + np.linspace(0, 0.001, 40), np.full(20, -0.03)])
    rng = np.random.default_rng(1)
    s[:40] += rng.normal(0, 0.005, 40)  # give the baseline some variance for a finite std
    prices = _prices_from_spread(s)
    sig = ZScoreStrategy().generate_signals(
        prices, [_pair()], prices.index[20], prices.index[-1], ZScoreParams(lookback=10)
    )
    entries = sig[(sig["event"] == "entry")]
    assert (entries["target"] == 1).any()  # deep negative spread -> long-spread entry
