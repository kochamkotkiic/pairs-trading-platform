"""Shared formatting and widgets for the dashboard pages."""

from __future__ import annotations

import math
from typing import Any

import pandas as pd
import streamlit as st

import client

EXIT_REASONS = {
    "mean_revert": "Mean reversion",
    "stop_loss": "Stop-loss",
    "time_limit": "Time limit",
    "end_of_window": "End of window",
    "reversal": "Reversal",
}
DIRECTION = {1: "Long spread", -1: "Short spread"}
STATUS = {"pending": "Queued", "running": "Running", "done": "Done", "failed": "Failed"}

# Metric key, label, format. Keys follow METRIC_KEYS (contract section 10.2).
KPI = [
    ("total_return", "Total return", "pct"),
    ("cagr", "CAGR", "pct"),
    ("sharpe", "Sharpe", "num"),
    ("sortino", "Sortino", "num"),
    ("max_drawdown", "Max drawdown", "dd"),
    ("win_rate", "Win rate", "pct0"),
    ("n_trades", "Trades", "int"),
    ("total_costs", "Total costs", "usd_k"),
]

PAGES: dict[str, Any] = {}  # filled by app.py: page key -> st.Page, for switch_page


def fmt(value: Any, kind: str) -> str:
    if value is None or (isinstance(value, float) and math.isnan(value)):
        return "—"
    if kind == "pct":
        return f"{value * 100:+.1f}%".replace("-", "−")
    if kind == "pct0":
        return f"{value * 100:.0f}%"
    if kind == "dd":
        return f"−{abs(value) * 100:.1f}%"
    if kind == "int":
        return f"{int(value):,}"
    if kind == "usd_k":
        return f"${value / 1000:,.1f}k"
    if kind == "usd":
        return f"{value:+,.0f}".replace("-", "−")
    return f"{value:.2f}".replace("-", "−")


def sector_label(universe: str) -> str:
    return "All S&P 500" if universe == "sp500" else universe.removeprefix("sector:")


def run_label(run: dict[str, Any]) -> str:
    return f"#{run['run_id']} · {run['name']}"


def status_text(run: dict[str, Any]) -> str:
    text = STATUS.get(run["status"], run["status"])
    if run["status"] == "running" and run.get("progress") is not None:
        text += f" · {run['progress'] * 100:.0f}%"
    return text


def config_summary(config: dict[str, Any]) -> list[str]:
    """Short human-readable facts about a run's configuration."""
    wf = config.get("walk_forward", {})
    sp = config.get("strategy_params") or {}
    defaults = client.plugin_defaults("strategy", config.get("strategy", "zscore"))
    get = lambda k: sp.get(k, defaults.get(k))  # noqa: E731
    ml = (config.get("ml") or {}).get("filter")
    costs = config.get("costs") or {}
    out = [
        sector_label(config.get("universe", "")),
        f"{wf.get('start', '?')[:4]}–{wf.get('end', '?')[:4]}",
        f"Z-score · lookback {get('lookback')} · "
        f"{get('z_entry')} / {get('z_exit')} / {get('z_stop')}",
        f"ML: {ml}" if ml else "No ML filter",
    ]
    if costs:
        out.append(
            f"Costs {costs.get('commission', 0.0005) * 100:.2f}% + "
            f"{costs.get('slippage', 0.0005) * 100:.2f}%"
        )
    return out


def chips(items: list[str]) -> None:
    st.markdown(" ".join(f":gray-badge[{item}]" for item in items))


def metric_cards(metrics: dict[str, Any]) -> None:
    for row in (KPI[:4], KPI[4:]):
        for col, (key, label, kind) in zip(st.columns(4), row, strict=True):
            col.metric(label, fmt(metrics.get(key), kind), border=True)


def finished_runs() -> list[dict[str, Any]]:
    return [r for r in client.list_runs() if r["status"] == "done"]


def run_picker(runs: list[dict[str, Any]], key: str) -> dict[str, Any] | None:
    """Selectbox of finished runs; remembers the choice across pages."""
    if not runs:
        st.info("No finished runs yet. Start one on **New backtest**.")
        return None
    ids = [r["run_id"] for r in runs]
    wanted = st.session_state.get("selected_run")
    index = ids.index(wanted) if wanted in ids else 0
    chosen = st.selectbox(
        "Run", runs, index=index, format_func=run_label, key=key, label_visibility="collapsed"
    )
    st.session_state["selected_run"] = chosen["run_id"]
    return chosen


def go(page_key: str) -> None:
    """Switch to another page; a no-op when a page runs on its own (tests)."""
    if page_key in PAGES:
        st.switch_page(PAGES[page_key])


def windows_with_results(config: dict[str, Any], trades: pd.DataFrame, pairs: pd.DataFrame):
    """Window calendar of a run with pairs found, trades and PnL per window."""
    import research

    win = research.windows(config["walk_forward"])
    n_pairs = pairs.groupby("window_id").size() if not pairs.empty else pd.Series(dtype=int)
    if trades.empty:
        n_trades, pnl = pd.Series(dtype=int), pd.Series(dtype=float)
    else:
        n_trades, pnl = trades.groupby("window_id").size(), trades.groupby("window_id")["pnl"].sum()
    win["pairs"] = win["window_id"].map(n_pairs).fillna(0).astype(int)
    win["trades"] = win["window_id"].map(n_trades).fillna(0).astype(int)
    win["pnl"] = win["window_id"].map(pnl).fillna(0.0)
    return win
