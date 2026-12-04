"""Streamlit dashboard, minimal skeleton. Owner: O3 (charts: O1, O2).

The dashboard talks ONLY to the API (``PTP_API_URL``), never to the database or to
ptp modules. The real pages and charts wait for the dashboard design (OQ-2,
docs/open-questions.md); this page only checks the connection and lists stored runs.

Run locally:  streamlit run frontend/app.py
"""

from __future__ import annotations

import os

import pandas as pd
import requests
import streamlit as st

API_URL = os.environ.get("PTP_API_URL", "http://localhost:8000").rstrip("/")
TIMEOUT_S = 5

st.set_page_config(page_title="Pairs Trading Platform", layout="wide")
st.title("Pairs Trading Platform")


def api_get(path: str, **params):
    response = requests.get(f"{API_URL}{path}", params=params, timeout=TIMEOUT_S)
    response.raise_for_status()
    return response.json()


try:
    api_get("/health")
except requests.RequestException as exc:
    st.error(f"API is not reachable at {API_URL}: {exc}")
    st.stop()

st.success(f"API connected: {API_URL}")

st.subheader("Stored simulation runs")
runs = api_get("/backtests", limit=50)
if runs:
    st.dataframe(pd.DataFrame(runs), hide_index=True, use_container_width=True)
else:
    st.info(
        "No runs yet. Start one via the API (POST /backtests) or "
        "`docker compose run --rm api python -m ptp.run experiments/<config>.yaml`."
    )
