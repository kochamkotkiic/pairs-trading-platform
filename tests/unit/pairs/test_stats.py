"""Unit tests for the pure pair-selection statistics (``ptp.pairs.stats``)."""

from __future__ import annotations

import numpy as np
import pytest

from ptp.pairs.stats import (
    compute_spread,
    engle_granger_pvalue,
    half_life,
    hurst_exponent,
    ols_hedge_ratio,
)


def _ar1(n: int, phi: float, seed: int, sigma: float = 0.02) -> np.ndarray:
    rng = np.random.default_rng(seed)
    s = np.zeros(n)
    for i in range(1, n):
        s[i] = phi * s[i - 1] + rng.normal(0, sigma)
    return s


def _random_walk(n: int, seed: int, start: float = 4.0) -> np.ndarray:
    rng = np.random.default_rng(seed)
    return np.cumsum(rng.normal(0, 0.01, n)) + start


def test_ols_recovers_known_coefficients():
    x = np.linspace(0, 10, 200)
    y = 0.5 + 2.0 * x
    beta, alpha = ols_hedge_ratio(y, x)
    assert beta == pytest.approx(2.0, abs=1e-6)
    assert alpha == pytest.approx(0.5, abs=1e-6)


def test_compute_spread_is_residual():
    x = _random_walk(100, seed=1)
    y = 1.3 * x + 0.2
    spread = compute_spread(y, x, beta=1.3, alpha=0.2)
    assert np.allclose(spread, 0.0, atol=1e-9)


def test_half_life_matches_ar1_theory():
    phi = 0.9  # theoretical half-life = -ln2 / ln(phi)
    expected = -np.log(2) / np.log(phi)
    hl = half_life(_ar1(5000, phi=phi, seed=7))
    assert hl == pytest.approx(expected, rel=0.25)


def test_half_life_huge_for_random_walk():
    # A random walk does not revert: half-life is infinite (lam >= 0) or, in a finite
    # sample, far above any tradeable range.
    hl = half_life(_random_walk(2000, seed=3))
    assert hl == float("inf") or hl > 100


def test_hurst_below_half_for_mean_reverting():
    assert hurst_exponent(_ar1(3000, phi=0.9, seed=5)) < 0.5


def test_hurst_near_half_for_random_walk():
    assert hurst_exponent(_random_walk(3000, seed=9)) == pytest.approx(0.5, abs=0.15)


def test_engle_granger_low_p_for_cointegrated():
    x = _random_walk(800, seed=11)
    y = 1.5 * x + 0.3 + _ar1(800, phi=0.95, seed=12)
    assert engle_granger_pvalue(y, x) < 0.05


def test_engle_granger_high_p_for_independent_walks():
    x = _random_walk(800, seed=13)
    y = _random_walk(800, seed=14)
    assert engle_granger_pvalue(y, x) > 0.10
