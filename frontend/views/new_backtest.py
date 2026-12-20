"""New backtest: pick a sector and the strategy settings; the method itself is fixed."""

from __future__ import annotations

import re

import streamlit as st
import yaml

import client
import research
import ui

st.title("New backtest")
st.caption(
    "Pick a sector and the strategy settings. "
    "Periods and pair selection follow the team’s fixed research setup."
)

STRAT = research.STRATEGY
strat_defaults = client.plugin_defaults("strategy", STRAT)
strat_schema = client.plugin_schema("strategy", STRAT)

# Widget keys and their defaults; a loaded YAML file overwrites them before drawing.
DEFAULTS = {
    "nb_sector": research.DEFAULT_SECTOR,
    "nb_lookback": int(strat_defaults.get("lookback") or 60),
    "nb_z_entry": float(strat_defaults.get("z_entry") or 2.0),
    "nb_z_exit": float(strat_defaults.get("z_exit") or 0.5),
    "nb_z_stop": float(strat_defaults.get("z_stop") or 3.5),
    "nb_ml": None,
    "nb_commission": 0.05,
    "nb_slippage": 0.05,
    "nb_borrow": 1.00,
}
for key, value in DEFAULTS.items():
    st.session_state.setdefault(key, value)


def load_yaml(uploaded) -> None:
    cfg = yaml.safe_load(uploaded.getvalue()) or {}
    sp, costs, ml = cfg.get("strategy_params") or {}, cfg.get("costs") or {}, cfg.get("ml") or {}
    st.session_state.update(
        nb_sector=cfg.get("universe", research.DEFAULT_SECTOR),
        nb_lookback=int(sp.get("lookback", DEFAULTS["nb_lookback"])),
        nb_z_entry=float(sp.get("z_entry", DEFAULTS["nb_z_entry"])),
        nb_z_exit=float(sp.get("z_exit", DEFAULTS["nb_z_exit"])),
        nb_z_stop=float(sp.get("z_stop", DEFAULTS["nb_z_stop"])),
        nb_ml=ml.get("filter"),
        nb_commission=float(costs.get("commission", 0.0005)) * 100,
        nb_slippage=float(costs.get("slippage", 0.0005)) * 100,
        nb_borrow=float(costs.get("borrow_rate_annual", 0.01)) * 100,
        nb_name=cfg.get("name", ""),
    )


with st.expander("Load a saved configuration (YAML)", icon=":material/upload_file:"):
    uploaded = st.file_uploader("YAML file", type=["yaml", "yml"], label_visibility="collapsed")
    if uploaded is not None and st.session_state.get("nb_loaded") != uploaded.file_id:
        try:
            load_yaml(uploaded)
            st.session_state["nb_loaded"] = uploaded.file_id
            st.rerun()
        except (yaml.YAMLError, ValueError, TypeError) as exc:
            st.error(f"Could not read this file: {exc}")

left, right = st.columns(2, gap="large")

with left:
    with st.container(border=True):
        st.subheader("1 · Sector", divider=False)
        sectors = [u for u in client.universes() if u["name"].startswith("sector:")]
        names = [u["name"] for u in sectors]
        counts = {u["name"]: u["n_tickers"] for u in sectors}
        if st.session_state["nb_sector"] not in names and names:
            st.session_state["nb_sector"] = names[0]
        st.selectbox(
            "Search pairs within",
            names,
            key="nb_sector",
            format_func=lambda n: f"{ui.sector_label(n)} ({counts[n]} stocks)",
        )
        st.caption(
            "Pairs are tested inside one sector. All of S&P 500 would mean "
            "126,253 pair tests per window, which is too slow."
        )

    with st.container(border=True):
        st.subheader("2 · Period")
        wf = research.DEVELOPMENT
        windows = research.windows(wf)
        st.radio("Period", ["Development · 2010–2022"], label_visibility="collapsed")
        st.button(research.HOLDOUT_LABEL, icon=":material/lock:", disabled=True, width="stretch")
        st.markdown(
            f"Formation **{wf['formation_months'] // 12} years** · "
            f"trading **{wf['trading_months']} months** · "
            f"step **{wf['step_months']} months** → traded "
            f"**{windows['trading_start'].min():%Y-%m} – {windows['trading_end'].max():%Y-%m}**, "
            f"**{len(windows)} windows**"
        )
        st.caption(
            "The hold-out period stays untouched until the final test at the end of the project."
        )

    with st.container(border=True):
        st.subheader("3 · Pair selection")
        st.markdown("Cointegration + Benjamini–Hochberg · *team defaults*")
        with st.expander("Show settings (read-only)"):
            schema = client.plugin_schema("pair_selector", research.PAIR_SELECTOR)
            st.dataframe(
                [
                    {"Setting": spec.get("title", key), "Value": spec.get("default")}
                    for key, spec in schema.items()
                ],
                hide_index=True,
                width="stretch",
            )
        st.caption("Set by the strategy owner (O1).")

with right:
    with st.container(border=True):
        st.subheader("4 · Strategy · Z-score")
        a, b = st.columns(2)
        a.number_input(
            "Lookback (days) · main lever",
            min_value=int(strat_schema.get("lookback", {}).get("minimum", 2)),
            max_value=500,
            step=10,
            key="nb_lookback",
        )
        b.number_input("Entry |z| ≥", min_value=0.1, max_value=6.0, step=0.1, key="nb_z_entry")
        a.number_input("Exit |z| ≤", min_value=0.0, max_value=6.0, step=0.1, key="nb_z_exit")
        b.number_input("Stop-loss |z| ≥", min_value=0.1, max_value=10.0, step=0.1, key="nb_z_stop")
        st.caption("Max holding: 3 × the pair’s half-life.")

    with st.container(border=True):
        st.subheader("5 · ML signal filter")
        filters = [p["name"] for p in client.plugins("signal_filter")]
        if filters:
            st.selectbox(
                "Filter",
                [None, *filters],
                key="nb_ml",
                format_func=lambda f: "None (baseline)" if f is None else f,
            )
        else:
            st.session_state["nb_ml"] = None
            st.pills(
                "Filter",
                [
                    "None (baseline)",
                    "Logistic regression",
                    "Random forest",
                    "XGBoost",
                    "Random (control)",
                ],
                default="None (baseline)",
                disabled=True,
                label_visibility="collapsed",
            )
            st.caption(
                "Available from phase F2: the model will skip entry signals it rates "
                "as unlikely to succeed. Random (control) skips the same share at random, "
                "to test whether the model really helps."
            )

    with st.container(border=True):
        st.subheader("6 · Trading costs")
        a, b, c = st.columns(3)
        a.number_input(
            "Commission %",
            min_value=0.0,
            max_value=1.0,
            step=0.01,
            format="%.2f",
            key="nb_commission",
        )
        b.number_input(
            "Slippage %", min_value=0.0, max_value=1.0, step=0.01, format="%.2f", key="nb_slippage"
        )
        c.number_input(
            "Borrow % / yr",
            min_value=0.0,
            max_value=20.0,
            step=0.25,
            format="%.2f",
            key="nb_borrow",
        )
        with st.expander("Advanced: capital and risk limits (backend defaults)"):
            st.markdown(
                "Initial capital **$1,000,000** · **10%** of equity per pair (dollar-neutral) · "
                "max **10** open pairs · max gross leverage **2.0** · engine **vectorized**"
            )

sector_slug = re.sub(
    r"[^a-z0-9]+", "_", ui.sector_label(st.session_state["nb_sector"]).lower()
).strip("_")
st.session_state.setdefault("nb_name", "")
suggested = f"{sector_slug}_dev_lb{st.session_state['nb_lookback']}"

config = {
    "name": (st.session_state.get("nb_name") or suggested).strip(),
    "universe": st.session_state["nb_sector"],
    "walk_forward": research.DEVELOPMENT,
    "pair_selector": research.PAIR_SELECTOR,
    "strategy": STRAT,
    "strategy_params": {
        "lookback": int(st.session_state["nb_lookback"]),
        "z_entry": float(st.session_state["nb_z_entry"]),
        "z_exit": float(st.session_state["nb_z_exit"]),
        "z_stop": float(st.session_state["nb_z_stop"]),
    },
    "sizer": research.SIZER,
    "costs": {
        "commission": round(st.session_state["nb_commission"] / 100, 6),
        "slippage": round(st.session_state["nb_slippage"] / 100, 6),
        "borrow_rate_annual": round(st.session_state["nb_borrow"] / 100, 6),
    },
    "ml": {"filter": st.session_state["nb_ml"]},
    "engine": "vectorized",
}

errors = []
sp = config["strategy_params"]
if not sp["z_exit"] < sp["z_entry"] < sp["z_stop"]:
    errors.append("Thresholds must satisfy exit < entry < stop-loss.")

with st.container(border=True):
    a, b, c = st.columns([3, 1, 1], vertical_alignment="bottom")
    a.text_input("Run name", key="nb_name", placeholder=suggested)
    b.download_button(
        "Save as YAML",
        yaml.safe_dump(config, sort_keys=False, allow_unicode=True),
        file_name=f"{config['name']}.yaml",
        mime="text/yaml",
        width="stretch",
    )
    run = c.button("Run backtest", type="primary", disabled=bool(errors), width="stretch")
    for error in errors:
        st.error(error)

if run:
    try:
        run_id = client.submit(config)
    except client.ApiError as exc:
        st.error(f"The API rejected this configuration: {exc}")
    else:
        st.session_state["selected_run"] = run_id
        st.toast(f"Run #{run_id} queued")
        ui.go("runs")
