"""Performance metrics (contract section 10.2). Owner: O1.

``compute_metrics`` turns an equity curve and a trade log into the fixed metric keys
(``ptp.core.schemas.METRIC_KEYS``). The starting capital is recovered from the equity
curve itself (first equity and first daily return), so no extra argument is needed.
"""

from __future__ import annotations

import math

import numpy as np
import pandas as pd

from ptp.core.schemas import METRIC_KEYS


def _initial_capital(values: np.ndarray, rets: np.ndarray) -> float:
    """Recover starting capital: ``equity[0] = initial * (1 + daily_ret[0])``."""
    if len(values) == 0:
        return math.nan
    r0 = rets[0]
    if np.isfinite(r0) and (1.0 + r0) != 0.0:
        return float(values[0] / (1.0 + r0))
    return float(values[0])


def compute_metrics(
    equity: pd.DataFrame,
    trades: pd.DataFrame,
    periods_per_year: int = 252,
) -> dict[str, float]:
    """Portfolio metrics from the equity curve and trade log (contract 10.2)."""
    nan = float("nan")
    values = equity["equity"].to_numpy(dtype=float)
    rets = equity["daily_ret"].to_numpy(dtype=float)
    n = len(values)
    years = n / periods_per_year if n else 0.0
    initial = _initial_capital(values, rets)

    total_return = values[-1] / initial - 1 if n and initial else 0.0
    cagr = (1 + total_return) ** (1 / years) - 1 if years > 0 and total_return > -1 else nan
    std = float(np.std(rets, ddof=1)) if n > 1 else 0.0
    mean = float(np.mean(rets)) if n else 0.0
    volatility = std * math.sqrt(periods_per_year)
    sharpe = mean / std * math.sqrt(periods_per_year) if std > 0 else nan
    downside = math.sqrt(float(np.mean(np.minimum(rets, 0.0) ** 2))) if n else 0.0
    sortino = mean / downside * math.sqrt(periods_per_year) if downside > 0 else nan
    if n:
        peak = np.maximum.accumulate(np.r_[initial, values])[1:]
        max_drawdown = float(np.max(1 - values / peak))
    else:
        max_drawdown = 0.0
    calmar = cagr / max_drawdown if max_drawdown > 0 and not math.isnan(cagr) else nan

    n_trades = len(trades)
    if n_trades:
        traded = (
            trades["qty_a"].abs() * (trades["entry_price_a"] + trades["exit_price_a"])
            + trades["qty_b"].abs() * (trades["entry_price_b"] + trades["exit_price_b"])
        ).sum()
        avg_equity = float(np.mean(values)) if n else initial
        turnover = traded / avg_equity / years if years > 0 and avg_equity else nan
    else:
        turnover = 0.0

    metrics = {
        "total_return": float(total_return),
        "cagr": float(cagr),
        "volatility": float(volatility),
        "sharpe": float(sharpe),
        "sortino": float(sortino),
        "max_drawdown": float(max_drawdown),
        "calmar": float(calmar),
        "n_trades": float(n_trades),
        "win_rate": float((trades["pnl"] > 0).mean()) if n_trades else nan,
        "avg_trade_ret": float(trades["ret"].mean()) if n_trades else nan,
        "avg_holding_days": float(trades["holding_days"].mean()) if n_trades else nan,
        "turnover": float(turnover),
        "total_costs": float(trades["costs"].sum()) if n_trades else 0.0,
    }
    assert set(metrics) == set(METRIC_KEYS)  # noqa: S101 - contract guard
    return metrics
