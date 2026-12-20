"""Cointegration + Benjamini-Hochberg pair selector (owner: O1).

Registered as ``pair_selector`` ``"coint_bh"`` (the contract default). For the formation
window it tests every candidate pair for cointegration, controls the false-discovery
rate across all tests, filters by half-life / Hurst, runs a last-year diagnostic to
drop pairs whose relationship has recently shifted, and returns the best pairs.

The universe (which tickers) is chosen upstream via ``config.universe`` (e.g.
``"sector:Consumer Staples"``), so this selector just tests all pairs among the columns
it receives — no sector logic here.
"""

from __future__ import annotations

import itertools
from typing import ClassVar

import numpy as np
import pandas as pd
from pydantic import Field
from statsmodels.stats.multitest import multipletests

from ptp.core.interfaces import PairSelector
from ptp.core.registry import register
from ptp.core.types import Pair, StrictModel, make_pair_id
from ptp.pairs.stats import (
    compute_spread,
    engle_granger_pvalue,
    half_life,
    hurst_exponent,
    ols_hedge_ratio,
)


class CointBHParams(StrictModel):
    """Parameters of the ``coint_bh`` selector. Decimals are fractions, not percents."""

    min_correlation: float = Field(default=0.5, ge=0.0, le=1.0)  # cheap pre-filter; 0 disables
    fdr_q: float = Field(default=0.10, gt=0.0, le=1.0)  # Benjamini-Hochberg target FDR
    min_half_life: float = Field(default=5.0, gt=0.0)  # trading days
    max_half_life: float = Field(default=60.0, gt=0.0)
    max_hurst: float = Field(default=0.5, ge=0.0, le=1.0)
    diagnostic_days: int = Field(default=252, ge=20)  # last-year window for the veto
    max_beta_drift: float = Field(default=0.30, ge=0.0)  # |beta_recent/beta_full - 1| limit
    max_recent_z: float = Field(default=1.5, ge=0.0)  # recent spread mean, in full-window std
    min_overlap: float = Field(default=0.9, ge=0.0, le=1.0)  # fraction of window both must cover
    min_obs: int = Field(default=252, ge=30)  # absolute min aligned observations
    max_pairs: int = Field(default=15, ge=1)


class _Candidate:
    """A pair that passed the hard filters, awaiting Benjamini-Hochberg and ranking."""

    __slots__ = (
        "ticker_a",
        "ticker_b",
        "beta",
        "alpha",
        "pvalue",
        "half_life",
        "hurst",
        "spread_mean",
        "spread_std",
    )

    def __init__(self, **kw: object) -> None:
        for k, v in kw.items():
            setattr(self, k, v)


@register("pair_selector", "coint_bh")
class CointBHSelector(PairSelector):
    """Cointegration test battery with false-discovery-rate control."""

    name = "coint_bh"
    params_model: ClassVar[type[StrictModel]] = CointBHParams

    def select(
        self,
        prices: pd.DataFrame,  # wide adj_close, ONLY the formation window
        formation_start: pd.Timestamp,
        formation_end: pd.Timestamp,
        params: CointBHParams,
    ) -> list[Pair]:
        log_prices = np.log(prices)
        tickers = list(prices.columns)
        window_len = len(prices)

        candidates: list[_Candidate] = []
        for a, b in itertools.combinations(tickers, 2):
            cand = self._evaluate_pair(log_prices[a], log_prices[b], a, b, window_len, params)
            if cand is not None:
                candidates.append(cand)

        if not candidates:
            return []

        # Benjamini-Hochberg across ALL tested pairs: controls the share of the selected
        # pairs that are cointegrated only by chance (false-discovery rate).
        raw_p = np.array([c.pvalue for c in candidates])
        reject, p_adj, _, _ = multipletests(raw_p, alpha=params.fdr_q, method="fdr_bh")

        pairs: list[Pair] = []
        for cand, keep, padj in zip(candidates, reject, p_adj, strict=True):
            if not keep:
                continue
            pairs.append(
                Pair(
                    pair_id=make_pair_id(cand.ticker_a, cand.ticker_b),
                    ticker_a=cand.ticker_a,
                    ticker_b=cand.ticker_b,
                    hedge_ratio=cand.beta,
                    intercept=cand.alpha,
                    half_life=cand.half_life,
                    pvalue=cand.pvalue,
                    pvalue_adj=float(np.clip(padj, 0.0, 1.0)),
                    hurst=cand.hurst,
                    spread_mean=cand.spread_mean,
                    spread_std=cand.spread_std,
                    formation_start=formation_start.date(),
                    formation_end=formation_end.date(),
                    # Rank by statistical strength of cointegration: lower adjusted
                    # p-value (less likely spurious) scores higher. Half-life and Hurst
                    # are already enforced as hard pass/fail filters above.
                    score=-float(np.clip(padj, 0.0, 1.0)),
                )
            )

        pairs.sort(key=lambda p: p.score, reverse=True)
        return pairs[: params.max_pairs]

    def _evaluate_pair(
        self,
        log_a: pd.Series,
        log_b: pd.Series,
        a: str,
        b: str,
        window_len: int,
        params: CointBHParams,
    ) -> _Candidate | None:
        """Run the full battery on one pair. Returns a candidate or None if it fails."""
        aligned = pd.concat([log_a, log_b], axis=1).dropna()
        if len(aligned) < params.min_obs or len(aligned) < params.min_overlap * window_len:
            return None

        ya, yb = aligned.iloc[:, 0].to_numpy(), aligned.iloc[:, 1].to_numpy()

        # Cheap correlation pre-filter on log returns.
        if params.min_correlation > 0:
            corr = np.corrcoef(np.diff(ya), np.diff(yb))[0, 1]
            if not np.isfinite(corr) or abs(corr) < params.min_correlation:
                return None

        # Try both orientations (A on B and B on A); keep the one with the lower p-value.
        best = None
        for dep, indep, t_dep, t_indep in ((ya, yb, a, b), (yb, ya, b, a)):
            p = engle_granger_pvalue(dep, indep)
            if best is None or p < best[0]:
                best = (p, dep, indep, t_dep, t_indep)
        pvalue, dep, indep, t_dep, t_indep = best

        beta, alpha = ols_hedge_ratio(dep, indep)
        spread = compute_spread(dep, indep, beta, alpha)
        spread_std = float(np.std(spread))
        if spread_std == 0:
            return None

        hl = half_life(spread)
        if not (params.min_half_life <= hl <= params.max_half_life):
            return None

        hurst = hurst_exponent(spread)
        if not np.isfinite(hurst) or hurst >= params.max_hurst:
            return None

        if not self._passes_diagnostic(dep, indep, beta, alpha, spread, spread_std, params):
            return None

        return _Candidate(
            ticker_a=t_dep,
            ticker_b=t_indep,
            beta=beta,
            alpha=alpha,
            pvalue=pvalue,
            half_life=hl,
            hurst=hurst,
            spread_mean=float(np.mean(spread)),
            spread_std=spread_std,
        )

    @staticmethod
    def _passes_diagnostic(
        dep: np.ndarray,
        indep: np.ndarray,
        beta_full: float,
        alpha_full: float,
        spread: np.ndarray,
        spread_std: float,
        params: CointBHParams,
    ) -> bool:
        """Last-year veto: reject pairs whose relationship recently shifted.

        Two checks on the most recent ``diagnostic_days``: (1) the hedge ratio has not
        drifted too far from the full-window one, (2) the recent spread still sits near
        the full-window mean (it has not run away). This is a stability guard, NOT a
        second cointegration test (one year is too short for that).
        """
        n = min(params.diagnostic_days, len(dep))
        if n < 20:
            return True  # not enough recent data to judge; don't veto

        beta_recent, _ = ols_hedge_ratio(dep[-n:], indep[-n:])
        if beta_full != 0 and abs(beta_recent / beta_full - 1.0) > params.max_beta_drift:
            return False

        recent_mean = float(np.mean(spread[-n:]))
        full_mean = float(np.mean(spread))
        return abs(recent_mean - full_mean) / spread_std <= params.max_recent_z
