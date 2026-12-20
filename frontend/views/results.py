"""Run results: everything about one finished simulation."""

from __future__ import annotations

import streamlit as st

import charts
import client
import ui

st.title("Run results")
summary = ui.run_picker(ui.finished_runs(), key="results_run")
if summary is None:
    st.stop()

run = client.get_run(summary["run_id"], summary["status"])
config, metrics = run["config"], run.get("metrics") or {}
trades = client.run_frame(run["run_id"], "trades")
equity = client.run_frame(run["run_id"], "equity")
pairs = client.run_frame(run["run_id"], "pairs")

duration = run.get("duration_s")
ui.chips(ui.config_summary(config) + ([f"Done in {duration:.0f} s"] if duration else []))
ui.metric_cards(metrics)

with st.container(border=True):
    st.subheader("Equity curve")
    st.caption("Portfolio value relative to the start (1.00), drawdown below.")
    st.plotly_chart(
        charts.equity_with_drawdown(equity, config.get("initial_capital", 1_000_000)),
        width="stretch",
    )

windows = ui.windows_with_results(config, trades, pairs)
left, right = st.columns(2, gap="medium")
with left, st.container(border=True):
    st.subheader("Why trades closed")
    if trades.empty:
        st.info("This run made no trades.")
    else:
        st.plotly_chart(charts.exit_reasons(trades), width="stretch")
        share = (trades["exit_reason"] == "mean_revert").mean()
        st.caption(f"{share:.0%} of trades closed because the spread came back.")
with right, st.container(border=True):
    st.subheader("Result per trading window")
    st.plotly_chart(charts.window_results(windows), width="stretch")
    empty = int((windows["pairs"] == 0).sum())
    st.caption(
        f"Blue = profit, orange = loss, grey = no pairs found ({empty} of {len(windows)} windows)."
    )

with st.container(border=True):
    st.subheader("Trade history")
    if trades.empty:
        st.info("No trades.")
    else:
        view = trades.sort_values("entry_date", ascending=False).assign(
            direction=lambda d: d["direction"].map(ui.DIRECTION),
            exit_reason=lambda d: d["exit_reason"].map(lambda r: ui.EXIT_REASONS.get(r, r)),
            ret=lambda d: d["ret"] * 100,
        )
        cols = {
            "pair_id": "Pair",
            "direction": "Direction",
            "signal_date": "Signal",
            "entry_date": "Entry",
            "exit_date": "Exit",
            "holding_days": "Days",
            "entry_z": "Entry z",
            "exit_z": "Exit z",
            "ml_proba": "ML P(success)",
            "pnl": "PnL (USD)",
            "ret": "Return %",
            "exit_reason": "Exit reason",
        }
        st.dataframe(
            view[list(cols)].rename(columns=cols),
            hide_index=True,
            width="stretch",
            height=360,
            column_config={
                "Signal": st.column_config.DateColumn(format="YYYY-MM-DD"),
                "Entry": st.column_config.DateColumn(format="YYYY-MM-DD"),
                "Exit": st.column_config.DateColumn(format="YYYY-MM-DD"),
                "Entry z": st.column_config.NumberColumn(format="%+.2f"),
                "Exit z": st.column_config.NumberColumn(format="%+.2f"),
                "ML P(success)": st.column_config.NumberColumn(format="%.2f"),
                "PnL (USD)": st.column_config.NumberColumn(format="%+,.0f"),
                "Return %": st.column_config.NumberColumn(format="%+.2f%%"),
            },
        )
        a, b, _ = st.columns([1, 1, 3])
        a.download_button(
            "Download CSV",
            trades.to_csv(index=False),
            file_name=f"{run['name']}_trades.csv",
            mime="text/csv",
            width="stretch",
        )
        if b.button("Open in pair explorer", width="stretch"):
            ui.go("pairs")
