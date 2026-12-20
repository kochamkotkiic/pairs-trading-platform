"""Unit tests for compute_metrics."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from ptp.core.schemas import EQUITY_COLUMNS, METRIC_KEYS, TRADE_COLUMNS
from ptp.metrics.core import compute_metrics


def _equity(values: list[float], initial: float) -> pd.DataFrame:
    prev = np.r_[initial, values[:-1]]
    daily_ret = np.array(values) / prev - 1
    idx = pd.bdate_range("2016-01-04", periods=len(values))
    df = pd.DataFrame(
        {
            "date": idx,
            "equity": values,
            "cash": values,
            "gross_exposure": 0.0,
            "n_open_pairs": 0,
            "daily_ret": daily_ret,
        }
    )
    return df.loc[:, list(EQUITY_COLUMNS)]


def _empty_trades() -> pd.DataFrame:
    return pd.DataFrame(columns=list(TRADE_COLUMNS))


def test_all_keys_present():
    m = compute_metrics(_equity([1_010_000, 1_020_100], 1_000_000), _empty_trades())
    assert set(m) == set(METRIC_KEYS)


def test_total_return_uses_recovered_initial_capital():
    m = compute_metrics(_equity([1_010_000, 1_020_100], 1_000_000), _empty_trades())
    assert m["total_return"] == pytest.approx(0.0201, abs=1e-6)  # 1_020_100 / 1_000_000 - 1


def test_no_trades_gives_zero_counts():
    m = compute_metrics(_equity([1_000_000, 1_000_000], 1_000_000), _empty_trades())
    assert m["n_trades"] == 0.0
    assert m["total_costs"] == 0.0
    assert np.isnan(m["win_rate"])


def test_trade_stats():
    equity = _equity([1_000_100, 1_000_050], 1_000_000)
    trades = pd.DataFrame(
        [
            {
                "pnl": 100.0,
                "costs": 1.0,
                "ret": 0.01,
                "holding_days": 5,
                "qty_a": 10,
                "qty_b": -5,
                "entry_price_a": 50,
                "exit_price_a": 51,
                "entry_price_b": 100,
                "exit_price_b": 99,
            },
            {
                "pnl": -50.0,
                "costs": 1.0,
                "ret": -0.005,
                "holding_days": 3,
                "qty_a": 10,
                "qty_b": -5,
                "entry_price_a": 50,
                "exit_price_a": 49,
                "entry_price_b": 100,
                "exit_price_b": 101,
            },
        ]
    )
    m = compute_metrics(equity, trades)
    assert m["n_trades"] == 2.0
    assert m["win_rate"] == 0.5
    assert m["total_costs"] == 2.0
    assert m["avg_trade_ret"] == pytest.approx(0.0025)
    assert m["avg_holding_days"] == pytest.approx(4.0)


def test_max_drawdown_positive_fraction():
    # equity drops from 1_000_000 to 900_000 -> 10% drawdown.
    m = compute_metrics(_equity([1_000_000, 900_000, 950_000], 1_000_000), _empty_trades())
    assert m["max_drawdown"] == pytest.approx(0.10, abs=1e-6)
