"""Dollar-neutral, equal-capital position sizer (contract section 6). Owner: O1.

Each pair gets ``capital_per_pair`` of current equity on the long leg and the same
dollar amount on the short leg (dollar-neutral: the legs cancel out market moves).
With ``dollar_neutral=False`` the short leg uses the hedge ratio instead (beta shares
of B per share of A). The backtester enforces the leverage and open-pairs limits.
"""

from __future__ import annotations

import math

from ptp.core.interfaces import PositionSizer
from ptp.core.registry import register
from ptp.core.types import Pair, PortfolioState, RiskParams


@register("sizer", "equal_dollar")
class EqualDollarSizer(PositionSizer):
    """Allocate a fixed fraction of equity per pair, dollar-neutral across the legs."""

    name = "equal_dollar"

    def size(
        self,
        pair: Pair,
        direction: int,  # +1 / -1
        price_a: float,  # execution price (open t+1)
        price_b: float,
        portfolio: PortfolioState,
        params: RiskParams,
    ) -> tuple[float, float]:
        if direction not in (1, -1) or price_a <= 0 or price_b <= 0:
            return 0.0, 0.0
        notional = params.capital_per_pair * portfolio.equity
        if notional <= 0:
            return 0.0, 0.0

        qty_a = direction * notional / price_a
        if params.dollar_neutral:
            qty_b = -direction * notional / price_b
        else:
            # Hedge-ratio neutral: beta shares of B per share of A.
            qty_b = -pair.hedge_ratio * qty_a

        if not params.allow_fractional_shares:
            qty_a, qty_b = float(math.trunc(qty_a)), float(math.trunc(qty_b))
            if qty_a == 0 or qty_b == 0:
                return 0.0, 0.0
        return qty_a, qty_b
