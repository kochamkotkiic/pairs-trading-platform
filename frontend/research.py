"""The team's fixed research setup and the walk-forward window calendar.

The method (periods, window lengths, pair selection settings) is fixed by the team, so
the dashboard does not let users change it. ``windows`` mirrors
``ptp.backtest.windows.make_windows``; a test checks that both give the same calendar.
"""

from __future__ import annotations

from typing import Any

import pandas as pd

# Development period. 2023-2026 is the hold-out, used once for the final test.
DEVELOPMENT: dict[str, Any] = {
    "start": "2010-01-01",
    "end": "2022-12-31",
    "formation_months": 60,
    "trading_months": 6,
    "step_months": 6,
}
HOLDOUT_LABEL = "Hold-out · 2023–2026 · final test only"

PAIR_SELECTOR = "coint_bh"
STRATEGY = "zscore"
SIZER = "equal_dollar"
DEFAULT_SECTOR = "sector:Consumer Staples"


def windows(walk_forward: dict[str, Any]) -> pd.DataFrame:
    """One row per walk-forward window: ``window_id``, formation and trading dates, label."""
    start, end = pd.Timestamp(walk_forward["start"]), pd.Timestamp(walk_forward["end"])
    formation = int(walk_forward.get("formation_months", 12))
    trading = int(walk_forward.get("trading_months", 6))
    step = int(walk_forward.get("step_months", 6))
    one_day = pd.Timedelta(days=1)
    rows, k = [], 0
    while True:
        formation_start = start + pd.DateOffset(months=k * step)
        trading_start = formation_start + pd.DateOffset(months=formation)
        if trading_start > end:
            break
        trading_end = min(trading_start + pd.DateOffset(months=trading) - one_day, end)
        half = "H1" if trading_start.month <= 6 else "H2"
        rows.append(
            {
                "window_id": k,
                "formation_start": formation_start,
                "formation_end": trading_start - one_day,
                "trading_start": trading_start,
                "trading_end": trading_end,
                "label": f"{trading_start.year}-{half}",
            }
        )
        k += 1
    return pd.DataFrame(rows)
