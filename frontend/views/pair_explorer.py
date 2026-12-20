"""Pair explorer: which pairs were chosen per window and how their spread traded."""

from __future__ import annotations

import streamlit as st

import charts
import client
import ui

st.title("Pair explorer")
st.caption(
    "Which pairs the method chose in each window, "
    "and how their spread traded in the next six months."
)

summary = ui.run_picker(ui.finished_runs(), key="pairs_run")
if summary is None:
    st.stop()

run = client.get_run(summary["run_id"], summary["status"])
config = run["config"]
trades = client.run_frame(run["run_id"], "trades")
pairs = client.run_frame(run["run_id"], "pairs")
if pairs.empty:
    st.info("This run found no pairs in any window.")
    st.stop()

windows = ui.windows_with_results(config, trades, pairs)
with_pairs = windows[windows["pairs"] > 0]
best = int(with_pairs.sort_values("trades", ascending=False)["window_id"].iloc[0])
window_id = st.selectbox(
    "Window",
    with_pairs["window_id"].tolist(),
    index=with_pairs["window_id"].tolist().index(best),
    format_func=lambda w: (
        lambda r: f"#{w} · trading {r.label} · {r.pairs} pairs · {r.trades} trades"
    )(windows.set_index("window_id").loc[w]),
)
win = windows.set_index("window_id").loc[window_id]

in_window = pairs[pairs["window_id"] == window_id].copy()
win_trades = trades[trades["window_id"] == window_id] if not trades.empty else trades
in_window["trades"] = (
    in_window["pair_id"].map(win_trades.groupby("pair_id").size()).fillna(0).astype(int)
)
in_window["pnl"] = in_window["pair_id"].map(win_trades.groupby("pair_id")["pnl"].sum()).fillna(0.0)
in_window = in_window.sort_values("pvalue_adj").reset_index(drop=True)

left, right = st.columns([5, 6], gap="medium")
with left, st.container(border=True):
    st.subheader(f"Pairs in this window ({len(in_window)})")
    event = st.dataframe(
        in_window[
            ["pair_id", "pvalue_adj", "hedge_ratio", "half_life", "hurst", "trades", "pnl"]
        ].rename(
            columns={
                "pair_id": "Pair",
                "pvalue_adj": "p adj.",
                "hedge_ratio": "β",
                "half_life": "Half-life (d)",
                "hurst": "Hurst",
                "trades": "Trades",
                "pnl": "PnL (USD)",
            }
        ),
        hide_index=True,
        width="stretch",
        on_select="rerun",
        selection_mode="single-row",
        key=f"pairs_table_{run['run_id']}_{window_id}",
        column_config={
            "p adj.": st.column_config.NumberColumn(format="%.3f"),
            "β": st.column_config.NumberColumn(format="%.2f"),
            "Half-life (d)": st.column_config.NumberColumn(format="%.0f"),
            "Hurst": st.column_config.NumberColumn(format="%.2f"),
            "PnL (USD)": st.column_config.NumberColumn(format="%+,.0f"),
        },
    )
    st.caption(
        "Sorted by adjusted p-value (Benjamini–Hochberg): "
        "lower = stronger evidence the pair moves together. "
        "Click a row to show it on the right."
    )

rows = event.selection.rows
pick = in_window.iloc[rows[0]] if rows else in_window.sort_values("trades", ascending=False).iloc[0]
pair_id = pick["pair_id"]

with right:
    with st.container(border=True):
        st.subheader(f"{pair_id} · spread Z-score")
        st.caption(
            f"Trading {win['trading_start']:%Y-%m-%d} – {win['trading_end']:%Y-%m-%d} · "
            f"β {pick['hedge_ratio']:.2f} · half-life {pick['half_life']:.0f} days · "
            f"{int(pick['trades'])} trades, {ui.fmt(pick['pnl'], 'usd')} USD"
        )
        signals = client.run_frame(run["run_id"], "signals", pair_id=pair_id)
        signals = signals[signals["window_id"] == window_id] if not signals.empty else signals
        if signals.empty:
            st.info("No signals stored for this pair.")
        else:
            sp = config.get("strategy_params") or {}
            d = client.plugin_defaults("strategy", config.get("strategy", "zscore"))
            pair_trades = (
                win_trades[win_trades["pair_id"] == pair_id] if not win_trades.empty else win_trades
            )
            st.plotly_chart(
                charts.zscore(
                    signals,
                    pair_trades,
                    sp.get("z_entry", d.get("z_entry", 2.0)),
                    sp.get("z_exit", d.get("z_exit", 0.5)),
                    sp.get("z_stop", d.get("z_stop", 3.5)),
                ),
                width="stretch",
            )
            st.caption("Dashed grey: entry · dashed orange: stop-loss · dotted: exit band.")
    with st.container(border=True):
        st.subheader("Leg prices")
        tickers = (pick["ticker_a"], pick["ticker_b"])
        try:
            prices = client.prices(
                tickers, f"{win['trading_start']:%Y-%m-%d}", f"{win['trading_end']:%Y-%m-%d}"
            )
            st.plotly_chart(charts.legs(prices, tickers), width="stretch")
        except client.ApiError as exc:
            st.warning(f"Prices are not available: {exc}")

with st.container(border=True):
    st.subheader("Pair stability across windows")
    st.caption(
        f"{pairs['pair_id'].nunique()} different pairs over {len(windows)} windows; "
        "showing the most frequent. "
        "Pairs that come back again and again are the most reliable relationships."
    )
    st.plotly_chart(charts.pair_stability(pairs, windows), width="stretch")
