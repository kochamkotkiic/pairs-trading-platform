"""HTTP client for the API (contract section 12).

The dashboard never imports ``ptp``: everything it shows comes from the API, so the
frontend container stays small and the backend can change without touching the UI.
Results of finished runs never change, so they are cached; run status is not.
"""

from __future__ import annotations

import os
from typing import Any

import pandas as pd
import requests
import streamlit as st

API_URL = os.environ.get("PTP_API_URL", "http://localhost:8000").rstrip("/")
TIMEOUT_S = 15
FINISHED = ("done", "failed")


class ApiError(RuntimeError):
    """The API answered with an error, or could not be reached."""


def _request(method: str, path: str, **kwargs: Any) -> requests.Response:
    try:
        response = requests.request(method, f"{API_URL}{path}", timeout=TIMEOUT_S, **kwargs)
    except requests.RequestException as exc:
        raise ApiError(f"API is not reachable at {API_URL}: {exc}") from None
    if response.status_code >= 400:
        try:
            detail = response.json().get("detail", response.text)
        except ValueError:
            detail = response.text
        raise ApiError(f"{response.status_code}: {detail}")
    return response


def get_json(path: str, **params: Any) -> Any:
    return _request("GET", path, params=params).json()


def is_healthy() -> bool:
    try:
        return get_json("/health").get("status") == "ok"
    except ApiError:
        return False


# --- reference data (changes only when the backend changes) -------------------------


@st.cache_data(ttl=600, show_spinner=False)
def universes() -> list[dict[str, Any]]:
    return get_json("/universes")


@st.cache_data(ttl=600, show_spinner=False)
def plugins(category: str) -> list[dict[str, Any]]:
    return get_json(f"/plugins/{category}")


def plugin_defaults(category: str, name: str) -> dict[str, Any]:
    """Default parameter values of one plugin, read from its JSON Schema."""
    for plugin in plugins(category):
        if plugin["name"] == name:
            props = (plugin.get("params_schema") or {}).get("properties", {})
            return {key: spec.get("default") for key, spec in props.items()}
    return {}


def plugin_schema(category: str, name: str) -> dict[str, Any]:
    for plugin in plugins(category):
        if plugin["name"] == name:
            return (plugin.get("params_schema") or {}).get("properties", {})
    return {}


@st.cache_data(ttl=3600, show_spinner=False)
def prices(tickers: tuple[str, ...], start: str, end: str) -> pd.DataFrame:
    rows = get_json("/prices", tickers=",".join(tickers), start=start, end=end)
    df = pd.DataFrame(rows)
    if not df.empty:
        df["date"] = pd.to_datetime(df["date"])
    return df


# --- runs ------------------------------------------------------------------------------


def list_runs(limit: int = 200) -> list[dict[str, Any]]:
    return get_json("/backtests", limit=limit)


@st.cache_data(show_spinner=False)
def _finished_run(run_id: int) -> dict[str, Any]:
    return get_json(f"/backtests/{run_id}")


def get_run(run_id: int, status: str | None = None) -> dict[str, Any]:
    """Run details with config and metrics. Cached only once the run has finished."""
    if status in FINISHED:
        return _finished_run(run_id)
    run = get_json(f"/backtests/{run_id}")
    return _finished_run(run_id) if run["status"] in FINISHED else run


@st.cache_data(show_spinner=False)
def run_frame(run_id: int, what: str, pair_id: str | None = None) -> pd.DataFrame:
    """One result table of a finished run: ``trades``, ``equity``, ``pairs`` or ``signals``."""
    params = {"pair_id": pair_id} if pair_id else {}
    df = pd.DataFrame(get_json(f"/backtests/{run_id}/{what}", **params))
    for col in ("date", "signal_date", "entry_date", "exit_signal_date", "exit_date"):
        if col in df.columns:
            df[col] = pd.to_datetime(df[col])
    return df


def submit(config: dict[str, Any]) -> int:
    return int(_request("POST", "/backtests", json=config).json()["run_id"])


def delete(run_id: int) -> None:
    _request("DELETE", f"/backtests/{run_id}")
    # A deleted run id is never reused, but drop its cached results anyway.
    _finished_run.clear()
    run_frame.clear()
