"""Compare runs: equity curves and metrics side by side."""

from __future__ import annotations

import pandas as pd
import streamlit as st

import charts
import client
import ui

st.title("Compare runs")

runs = ui.finished_runs()
if len(runs) < 2:
    st.info("Compare needs at least two finished runs.")
    st.stop()

by_id = {r["run_id"]: r for r in runs}
wanted = [i for i in st.session_state.get("compare_runs", []) if i in by_id] or list(by_id)[:3]
chosen = st.multiselect(
    "Runs", list(by_id), default=wanted, format_func=lambda i: ui.run_label(by_id[i])
)
st.session_state["compare_runs"] = chosen
if len(chosen) < 2:
    st.info("Pick at least two runs.")
    st.stop()

details = {i: client.get_run(i, "done") for i in chosen}
names = {i: ui.run_label(details[i]) for i in chosen}
curves = {names[i]: client.run_frame(i, "equity") for i in chosen}
initial = {names[i]: details[i]["config"].get("initial_capital", 1_000_000) for i in chosen}

with st.container(border=True):
    st.subheader("Equity curves")
    st.plotly_chart(charts.equity_overlay(curves, initial), width="stretch")

with st.container(border=True):
    st.subheader("Metrics")
    rows, raw = {}, {}
    for key, label, kind in ui.KPI + [("avg_holding_days", "Avg. holding (days)", "num")]:
        values = {names[i]: (details[i].get("metrics") or {}).get(key) for i in chosen}
        rows[label] = {n: ui.fmt(v, kind) for n, v in values.items()}
        raw[label] = values
    table = pd.DataFrame(rows).T
    higher_better = {"Total return", "CAGR", "Sharpe", "Sortino", "Win rate"}
    lower_better = {"Max drawdown", "Total costs"}

    def bold_best(row: pd.Series) -> list[str]:
        values = pd.Series(raw[row.name], dtype="float64").dropna()
        if values.empty:
            return [""] * len(row)
        if row.name in higher_better:
            best = values.idxmax()
        elif row.name in lower_better:
            best = values.idxmin()
        else:
            return [""] * len(row)
        return ["font-weight: 700" if col == best else "" for col in row.index]

    st.dataframe(table.style.apply(bold_best, axis=1), width="stretch")
    st.caption("Bold = best value in the row.")
    for i in chosen:
        st.caption(f"**{names[i]}**: " + " · ".join(ui.config_summary(details[i]["config"])))

with st.container(border=True):
    st.subheader("Baseline vs ML filter")
    a, b, c = st.columns(3)
    a.info("**ML vs baseline vs random filter**  \nAppears when ML runs exist (phase F2).")
    b.info(
        "**Is the difference real?**  \nBootstrap confidence interval for the Sharpe "
        "difference. Needs a function agreed in the contract first."
    )
    c.info(
        "**What drives the model**  \nFeature importance (SHAP). Needs a method on the "
        "ML filter interface first."
    )
