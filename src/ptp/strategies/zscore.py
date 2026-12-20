"""Z-score mean-reversion strategy (contract section 4). Owner: O1.

For each selected pair we form the spread with the pair's formation-window hedge ratio,
turn it into a rolling z-score, and emit a target position per trading day:

- flat and ``z <= -z_entry``  -> target +1 (long spread: long A, short B), event ``entry``
- flat and ``z >= +z_entry``  -> target -1 (short spread),                 event ``entry``
- in a position and ``|z| <= z_exit``  -> target 0, event ``exit_mean_revert``
- in a position and ``|z| >= z_stop``  -> target 0, event ``exit_stop_loss``
- held longer than the time limit        -> target 0, event ``exit_time_limit``
- otherwise keep the position (``hold``) or stay flat (``flat``)

Rule L2: the row for day ``t`` uses only data up to ``t`` (the rolling z-score is causal).
The backtester turns target changes into orders executed at the next open.
"""

from __future__ import annotations

from typing import ClassVar

import numpy as np
import pandas as pd
from pydantic import Field

from ptp.core.interfaces import Strategy
from ptp.core.registry import register
from ptp.core.schemas import SIGNAL_COLUMNS
from ptp.core.types import Pair, StrictModel


class ZScoreParams(StrictModel):
    """Baseline z-score rules (contract section 4.4). Thresholds are in z units."""

    lookback: int = Field(default=60, ge=2)  # rolling window for mean/std
    z_entry: float = Field(default=2.0, gt=0.0)
    z_exit: float = Field(default=0.5, ge=0.0)
    z_stop: float = Field(default=3.5, gt=0.0)
    max_holding_days: int | None = Field(default=None, ge=1)  # None -> 3 * half_life


@register("strategy", "zscore")
class ZScoreStrategy(Strategy):
    """Classic mean-reversion z-score strategy on the pair spread."""

    name = "zscore"
    params_model: ClassVar[type[StrictModel]] = ZScoreParams

    def generate_signals(
        self,
        prices: pd.DataFrame,  # wide adj_close, from formation_start to trading_end
        pairs: list[Pair],
        trading_start: pd.Timestamp,
        trading_end: pd.Timestamp,
        params: ZScoreParams,
    ) -> pd.DataFrame:
        frames = [
            self._signals_for_pair(prices, pair, trading_start, trading_end, params)
            for pair in pairs
        ]
        if not frames:
            return pd.DataFrame(columns=list(SIGNAL_COLUMNS))
        return pd.concat(frames, ignore_index=True)

    @staticmethod
    def _signals_for_pair(
        prices: pd.DataFrame,
        pair: Pair,
        trading_start: pd.Timestamp,
        trading_end: pd.Timestamp,
        params: ZScoreParams,
    ) -> pd.DataFrame:
        log_a = np.log(prices[pair.ticker_a])
        log_b = np.log(prices[pair.ticker_b])
        spread = log_a - pair.hedge_ratio * log_b - pair.intercept
        mean = spread.rolling(params.lookback).mean()
        std = spread.rolling(params.lookback).std()
        z = (spread - mean) / std

        in_window = (prices.index >= trading_start) & (prices.index <= trading_end)
        dates = prices.index[in_window]
        zv = z.reindex(dates).to_numpy()
        sv = spread.reindex(dates).to_numpy()
        max_hold = params.max_holding_days or max(1, round(3 * pair.half_life))

        rows = []
        pos, entry_i = 0, None
        for i, day in enumerate(dates):
            zi = zv[i]
            if not np.isfinite(zi):
                # Cannot act without a z-score: keep the current position.
                target, event = pos, ("hold" if pos != 0 else "flat")
            elif pos == 0:
                if zi <= -params.z_entry:
                    pos, entry_i, target, event = 1, i, 1, "entry"
                elif zi >= params.z_entry:
                    pos, entry_i, target, event = -1, i, -1, "entry"
                else:
                    target, event = 0, "flat"
            elif abs(zi) <= params.z_exit:
                pos, entry_i, target, event = 0, None, 0, "exit_mean_revert"
            elif abs(zi) >= params.z_stop:
                pos, entry_i, target, event = 0, None, 0, "exit_stop_loss"
            elif i - entry_i >= max_hold:
                pos, entry_i, target, event = 0, None, 0, "exit_time_limit"
            else:
                target, event = pos, "hold"
            rows.append((day, pair.pair_id, target, zi, sv[i], pair.hedge_ratio, event))

        return pd.DataFrame(rows, columns=list(SIGNAL_COLUMNS))
