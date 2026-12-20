"""Streamlit dashboard. Owner: O3 (charts with O1, O2).

The dashboard talks ONLY to the API (``PTP_API_URL``), never to the database or to
``ptp`` modules. Pages live in ``frontend/views/``; the layout follows the dashboard
prototype (docs/open-questions.md, OQ-2).

Run locally (API running on :8000):   streamlit run frontend/app.py
In Docker:                            docker compose up   (service ``frontend``)
"""

from __future__ import annotations

import streamlit as st

import client
import ui

st.set_page_config(
    page_title="Pairs Trading Platform", page_icon=":material/insights:", layout="wide"
)

ui.PAGES.update(
    new=st.Page(
        "views/new_backtest.py", title="New backtest", icon=":material/add_circle:", default=True
    ),
    runs=st.Page("views/runs.py", title="Runs", icon=":material/list:"),
    results=st.Page("views/results.py", title="Run results", icon=":material/monitoring:"),
    pairs=st.Page(
        "views/pair_explorer.py", title="Pair explorer", icon=":material/compare_arrows:"
    ),
    compare=st.Page("views/compare.py", title="Compare runs", icon=":material/stacked_line_chart:"),
)
page = st.navigation(list(ui.PAGES.values()))

with st.sidebar:
    st.markdown("**Pairs Trading Platform**")
    if client.is_healthy():
        st.caption(f"API connected · {client.API_URL}")
    else:
        st.error(f"API is not reachable at {client.API_URL}. Start it with `docker compose up`.")
        st.stop()

page.run()
