"""Pure statistics for pair selection (owner: O1).

No I/O, no plugin machinery — just functions on numpy arrays / pandas Series, so
they are easy to unit-test. The pairs selector (``coint_bh.py``) composes them.

Conventions (contract section 1 and the project glossary):
- We work on LOG prices. The spread of a pair is ``s = log(A) - beta*log(B) - alpha``.
- A pair is tradeable when its spread is *stationary* (mean-reverting), which we test
  with Engle-Granger cointegration and describe with half-life and the Hurst exponent.
"""

from __future__ import annotations

import numpy as np
from statsmodels.tsa.stattools import coint


def ols_hedge_ratio(y: np.ndarray, x: np.ndarray) -> tuple[float, float]:
    """Fit ``y = alpha + beta*x`` by ordinary least squares. Returns ``(beta, alpha)``.

    ``beta`` is the hedge ratio (how many units of B per unit of A), ``alpha`` the
    intercept. ``y`` and ``x`` are log prices of the two legs.
    """
    design = np.column_stack([np.ones_like(x), x])
    coef, *_ = np.linalg.lstsq(design, y, rcond=None)
    alpha, beta = float(coef[0]), float(coef[1])
    return beta, alpha


def compute_spread(y: np.ndarray, x: np.ndarray, beta: float, alpha: float) -> np.ndarray:
    """The spread ``s = y - beta*x - alpha`` (y, x are log prices)."""
    return y - beta * x - alpha


def engle_granger_pvalue(y: np.ndarray, x: np.ndarray) -> float:
    """Engle-Granger cointegration p-value for ``y`` on ``x`` (log prices).

    Small p = strong evidence the spread is stationary, i.e. the pair is cointegrated.
    The test is not symmetric, so the caller tries both orientations and keeps the
    better one. Returns a value in ``[0, 1]``.
    """
    _, pvalue, _ = coint(y, x, trend="c")
    return float(np.clip(pvalue, 0.0, 1.0))


def half_life(spread: np.ndarray) -> float:
    """Mean-reversion half-life of a spread, in trading days.

    Fits the Ornstein-Uhlenbeck discrete form ``ds_t = lam * s_{t-1} + eps`` and returns
    ``-ln(2)/lam``: the expected number of days to close half the distance to the mean.
    Returns ``inf`` when the spread does not revert (``lam >= 0``).
    """
    s = np.asarray(spread, dtype=float)
    s_lag = s[:-1]
    delta = np.diff(s)
    beta, _ = ols_hedge_ratio(delta, s_lag)  # beta here plays the role of lam
    if beta >= 0:
        return float("inf")
    return float(-np.log(2) / beta)


def hurst_exponent(series: np.ndarray, max_lag: int = 20) -> float:
    """Hurst exponent via the variance of lagged differences.

    Interpretation: ``< 0.5`` mean-reverting (what we want), ``0.5`` random walk,
    ``> 0.5`` trending. Estimated as the slope of ``log(std of lag-differences)`` vs
    ``log(lag)``.
    """
    s = np.asarray(series, dtype=float)
    lags = range(2, min(max_lag, len(s) // 2))
    tau = [np.std(s[lag:] - s[:-lag]) for lag in lags]
    tau = np.asarray(tau)
    lags_arr = np.asarray(list(lags), dtype=float)
    # Guard against zero / degenerate differences before taking logs.
    ok = tau > 0
    if ok.sum() < 2:
        return float("nan")
    slope = np.polyfit(np.log(lags_arr[ok]), np.log(tau[ok]), 1)[0]
    return float(slope)
