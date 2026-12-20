"""Plotly charts for the dashboard. Colours: blue = main series / profit, orange = loss."""

from __future__ import annotations

import pandas as pd
import plotly.graph_objects as go
from plotly.subplots import make_subplots

BLUE, ORANGE, GREY, LIGHT = "#1D4ED8", "#DC6B2F", "#6B7280", "#B9C0CB"
RUN_COLOURS = [BLUE, ORANGE, GREY, "#0F766E", "#9333EA", "#B45309"]
EXIT_COLOURS = {
    "mean_revert": BLUE,
    "stop_loss": ORANGE,
    "time_limit": GREY,
    "end_of_window": LIGHT,
    "reversal": "#9333EA",
}


def _layout(fig: go.Figure, height: int) -> go.Figure:
    fig.update_layout(
        height=height,
        margin={"l": 10, "r": 10, "t": 10, "b": 10},
        plot_bgcolor="white",
        hovermode="x unified",
        legend={"orientation": "h", "y": 1.08, "x": 0},
    )
    fig.update_xaxes(showgrid=False)
    fig.update_yaxes(gridcolor="#EEF0F3", zeroline=False)
    return fig


def equity_with_drawdown(equity: pd.DataFrame, initial_capital: float) -> go.Figure:
    value = equity["equity"] / initial_capital
    drawdown = value / value.cummax() - 1
    fig = make_subplots(
        rows=2, cols=1, shared_xaxes=True, row_heights=[0.72, 0.28], vertical_spacing=0.04
    )
    fig.add_scatter(
        x=equity["date"],
        y=value,
        name="Equity (start = 1.00)",
        line={"color": BLUE, "width": 2},
        row=1,
        col=1,
    )
    fig.add_hline(y=1.0, line={"color": "#C9CED6", "width": 1}, row=1, col=1)
    fig.add_scatter(
        x=equity["date"],
        y=drawdown,
        name="Drawdown",
        fill="tozeroy",
        line={"color": ORANGE, "width": 1},
        fillcolor="rgba(220,107,47,0.25)",
        row=2,
        col=1,
    )
    fig.update_yaxes(tickformat=".2f", row=1, col=1)
    fig.update_yaxes(tickformat=".0%", row=2, col=1)
    return _layout(fig, 440)


def exit_reasons(trades: pd.DataFrame) -> go.Figure:
    counts = trades["exit_reason"].value_counts()
    labels = {
        "mean_revert": "Mean reversion",
        "stop_loss": "Stop-loss",
        "time_limit": "Time limit",
        "end_of_window": "End of window",
        "reversal": "Reversal",
    }
    fig = go.Figure(
        go.Bar(
            x=counts.values,
            y=[labels.get(k, k) for k in counts.index],
            orientation="h",
            marker_color=[EXIT_COLOURS.get(k, GREY) for k in counts.index],
            text=counts.values,
            textposition="outside",
        )
    )
    fig.update_yaxes(autorange="reversed")
    fig.update_layout(hovermode="closest")
    return _layout(fig, 240)


def window_results(windows: pd.DataFrame) -> go.Figure:
    colours = [
        LIGHT if p == 0 else (BLUE if v >= 0 else ORANGE)
        for p, v in zip(windows["pairs"], windows["pnl"], strict=True)
    ]
    hover = [
        f"{lab}: no pairs found" if p == 0 else f"{lab}: {p} pairs, {t} trades, PnL {v:+,.0f} USD"
        for lab, p, t, v in zip(
            windows["label"], windows["pairs"], windows["trades"], windows["pnl"], strict=True
        )
    ]
    fig = go.Figure(
        go.Bar(
            x=windows["label"],
            y=windows["pnl"],
            marker_color=colours,
            hovertext=hover,
            hoverinfo="text",
        )
    )
    fig.update_yaxes(tickformat=",.0f", title="PnL (USD)")
    fig.update_layout(hovermode="closest")
    return _layout(fig, 260)


def zscore(
    signals: pd.DataFrame, trades: pd.DataFrame, entry: float, exit_: float, stop: float
) -> go.Figure:
    fig = go.Figure()
    for level, colour, dash in (
        (entry, GREY, "dash"),
        (stop, ORANGE, "dash"),
        (exit_, LIGHT, "dot"),
    ):
        for sign in (1, -1):
            fig.add_hline(y=sign * level, line={"color": colour, "width": 1, "dash": dash})
    fig.add_hline(y=0, line={"color": GREY, "width": 1})
    fig.add_scatter(
        x=signals["date"],
        y=signals["zscore"],
        name="Z-score",
        line={"color": "#14171F", "width": 1.6},
    )
    if not trades.empty:
        fig.add_scatter(
            x=trades["signal_date"],
            y=trades["entry_z"],
            mode="markers",
            name="Entry",
            marker={"symbol": "triangle-up", "size": 12, "color": BLUE},
        )
        for reason, group in trades.groupby("exit_reason"):
            fig.add_scatter(
                x=group["exit_signal_date"],
                y=group["exit_z"],
                mode="markers",
                name=f"Exit: {reason.replace('_', ' ')}",
                marker={
                    "symbol": "circle-open" if reason == "mean_revert" else "square",
                    "size": 11,
                    "color": EXIT_COLOURS.get(reason, GREY),
                    "line": {"width": 2.5},
                },
            )
    fig.update_yaxes(range=[-4.2, 4.2], title="Z-score")
    return _layout(fig, 320)


def legs(prices: pd.DataFrame, tickers: tuple[str, str]) -> go.Figure:
    fig = go.Figure()
    for ticker, colour in zip(tickers, (BLUE, ORANGE), strict=True):
        series = prices[ticker] / prices[ticker].dropna().iloc[0]
        fig.add_scatter(
            x=prices["date"], y=series, name=ticker, line={"color": colour, "width": 1.8}
        )
    fig.update_yaxes(tickformat=".2f", title="Price (start = 1.00)")
    return _layout(fig, 240)


def pair_stability(pairs: pd.DataFrame, windows: pd.DataFrame, top: int = 15) -> go.Figure:
    order = pairs["pair_id"].value_counts().head(top).index[::-1]
    grid = (
        pd.crosstab(pairs["pair_id"], pairs["window_id"])
        .reindex(index=order, columns=windows["window_id"], fill_value=0)
        .clip(upper=1)
    )
    fig = go.Figure(
        go.Heatmap(
            z=grid.values,
            x=windows["label"],
            y=list(grid.index),
            colorscale=[[0, "#EEF1F5"], [1, BLUE]],
            showscale=False,
            xgap=3,
            ygap=3,
            hovertemplate="%{y} · %{x}<extra></extra>",
        )
    )
    fig.update_layout(hovermode="closest")
    return _layout(fig, 28 * len(grid) + 60)


def equity_overlay(curves: dict[str, pd.DataFrame], initial: dict[str, float]) -> go.Figure:
    fig = go.Figure()
    for i, (name, equity) in enumerate(curves.items()):
        fig.add_scatter(
            x=equity["date"],
            y=equity["equity"] / initial[name],
            name=name,
            line={"color": RUN_COLOURS[i % len(RUN_COLOURS)], "width": 2},
        )
    fig.add_hline(y=1.0, line={"color": "#C9CED6", "width": 1})
    fig.update_yaxes(tickformat=".2f", title="Equity (start = 1.00)")
    return _layout(fig, 380)
