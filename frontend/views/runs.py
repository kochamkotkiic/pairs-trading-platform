"""Runs: every stored simulation, its status and headline metrics."""

from __future__ import annotations

import pandas as pd
import streamlit as st

import client
import ui

st.title("Runs")
st.caption(
    "Every simulation saved in your local results database. "
    "Select runs to open, compare or delete them."
)


@st.dialog("Delete runs?")
def confirm_delete(ids: list[int]) -> None:
    st.write(f"This permanently deletes {len(ids)} run(s) and their results.")
    if st.button("Delete", type="primary"):
        for run_id in ids:
            try:
                client.delete(run_id)
            except client.ApiError as exc:
                st.error(str(exc))
                return
        st.rerun()


def table(runs: list[dict]) -> pd.DataFrame:
    rows = []
    for summary in runs:
        run = client.get_run(summary["run_id"], summary["status"])
        cfg, m = run.get("config") or {}, run.get("metrics") or {}
        sp = cfg.get("strategy_params") or {}
        done = run["status"] == "done"
        rows.append(
            {
                "ID": run["run_id"],
                "Run": run["name"],
                "Status": ui.status_text(run),
                "Sector": ui.sector_label(cfg.get("universe", "")),
                "Lookback": sp.get(
                    "lookback",
                    client.plugin_defaults("strategy", cfg.get("strategy", "zscore")).get(
                        "lookback"
                    ),
                ),
                "ML filter": (cfg.get("ml") or {}).get("filter") or "None",
                "Trades": int(m["n_trades"]) if done and m.get("n_trades") is not None else None,
                "Total return %": m.get("total_return", 0) * 100 if done else None,
                "Sharpe": m.get("sharpe") if done else None,
                "Max DD %": -m.get("max_drawdown", 0) * 100 if done else None,
                "Created": pd.to_datetime(run.get("created_at")),
            }
        )
    return pd.DataFrame(rows)


def runs_view() -> None:
    runs = client.list_runs()
    if not runs:
        st.info("No runs yet. Start one on **New backtest**.")
        return
    df = table(runs)
    event = st.dataframe(
        df,
        hide_index=True,
        width="stretch",
        key="runs_table",
        on_select="rerun",
        selection_mode="multi-row",
        column_config={
            "Total return %": st.column_config.NumberColumn(format="%+.1f%%"),
            "Sharpe": st.column_config.NumberColumn(format="%.2f"),
            "Max DD %": st.column_config.NumberColumn(format="%.1f%%"),
            "Created": st.column_config.DatetimeColumn(format="DD.MM.YYYY HH:mm"),
        },
    )
    picked = df.iloc[event.selection.rows] if event.selection.rows else df.iloc[0:0]
    done_ids = [int(i) for i, s in zip(picked["ID"], picked["Status"], strict=True) if s == "Done"]

    a, b, c, _ = st.columns([1, 1, 1, 3])
    if a.button("Open results", disabled=len(done_ids) != 1, width="stretch"):
        st.session_state["selected_run"] = done_ids[0]
        ui.go("results")
    if b.button("Compare selected", disabled=len(done_ids) < 2, width="stretch"):
        st.session_state["compare_runs"] = done_ids
        ui.go("compare")
    deletable = [
        int(i)
        for i, s in zip(picked["ID"], picked["Status"], strict=True)
        if not s.startswith("Running")
    ]
    if c.button("Delete", disabled=not deletable, width="stretch"):
        confirm_delete(deletable)

    failed = [r for r in runs if r["status"] == "failed"]
    for run in failed[:5]:
        with st.expander(f"#{run['run_id']} {run['name']} failed: show error"):
            st.code(client.get_run(run["run_id"], "failed").get("error") or "No error message")

    active = any(r["status"] in ("pending", "running") for r in runs)
    st.caption(
        "Queued runs wait until the current one finishes; one simulation runs at a time."
        + (" Refreshing every 3 s while a run is active." if active else "")
    )
    if not active and st.session_state.get("runs_polling"):
        st.session_state["runs_polling"] = False
        st.rerun()  # stop polling now that everything has finished


active_now = any(r["status"] in ("pending", "running") for r in client.list_runs())
st.session_state["runs_polling"] = active_now
st.fragment(runs_view, run_every=3 if active_now else None)()
