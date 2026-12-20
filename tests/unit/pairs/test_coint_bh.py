"""Unit tests for the ``coint_bh`` pair selector."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from ptp.core.registry import get
from ptp.core.types import Pair
from ptp.pairs.coint_bh import CointBHParams, CointBHSelector


def _ar1(n: int, phi: float, seed: int, sigma: float = 0.02) -> np.ndarray:
    rng = np.random.default_rng(seed)
    s = np.zeros(n)
    for i in range(1, n):
        s[i] = phi * s[i - 1] + rng.normal(0, sigma)
    return s


def _walk(n: int, seed: int) -> np.ndarray:
    rng = np.random.default_rng(seed)
    return np.cumsum(rng.normal(0, 0.01, n)) + 4.0


@pytest.fixture
def prices() -> pd.DataFrame:
    """AAA/BBB are cointegrated (beta 1.5); CCC/DDD are independent random walks."""
    n = 800
    b = _walk(n, seed=1)
    a = 0.3 + 1.5 * b + _ar1(n, phi=0.95, seed=2)  # slow reversion -> half-life in range
    c, d = _walk(n, seed=3), _walk(n, seed=4)
    idx = pd.bdate_range("2010-01-01", periods=n)
    return pd.DataFrame(
        {"AAA": np.exp(a), "BBB": np.exp(b), "CCC": np.exp(c), "DDD": np.exp(d)}, index=idx
    )


def _select(prices: pd.DataFrame, **overrides) -> list[Pair]:
    sel = CointBHSelector()
    params = CointBHParams(**overrides)
    return sel.select(prices, prices.index[0], prices.index[-1], params)


def test_registered_under_coint_bh():
    assert get("pair_selector", "coint_bh") is CointBHSelector


def test_picks_cointegrated_pair(prices):
    pairs = _select(prices)
    ids = {p.pair_id for p in pairs}
    assert "AAA__BBB" in ids
    best = pairs[0]
    assert best.pvalue < 0.05
    assert best.hedge_ratio == pytest.approx(1.5, abs=0.3)
    assert 5.0 <= best.half_life <= 60.0


def test_rejects_independent_random_walks(prices):
    pairs = _select(prices)
    assert "CCC__DDD" not in {p.pair_id for p in pairs}
    assert "DDD__CCC" not in {p.pair_id for p in pairs}


def test_returns_sorted_by_score_desc(prices):
    pairs = _select(prices)
    scores = [p.score for p in pairs]
    assert scores == sorted(scores, reverse=True)


def test_respects_max_pairs(prices):
    pairs = _select(prices, max_pairs=1)
    assert len(pairs) <= 1


def test_half_life_filter_can_exclude_everything(prices):
    # Impossible half-life band -> nothing passes.
    assert _select(prices, min_half_life=1000.0, max_half_life=2000.0) == []
