"""Dashboard tests: every page renders against the real API on the synthetic market.

The frontend talks to the API over HTTP. Here ``client._request`` is routed to a
FastAPI TestClient instead, so the pages run unchanged against a real backend.
"""

from __future__ import annotations

import sys
import time
from collections.abc import Iterator
from pathlib import Path

import pandas as pd
import pytest

pytest.importorskip("streamlit")
pytest.importorskip("plotly")

from fastapi.testclient import TestClient  # noqa: E402
from streamlit.testing.v1 import AppTest  # noqa: E402

import tests.helpers.plugins  # noqa: E402, F401  (registers the test plugins)
from ptp.api.app import create_app  # noqa: E402
from ptp.backtest.windows import make_windows  # noqa: E402
from ptp.core.config import WalkForwardConfig  # noqa: E402
from ptp.db import Repository  # noqa: E402

FRONTEND = Path(__file__).resolve().parents[2] / "frontend"
sys.path.insert(0, str(FRONTEND))

import client  # noqa: E402
import research  # noqa: E402
import ui  # noqa: E402

pytestmark = pytest.mark.integration

CONFIG = {
    "name": "dash_synthetic",
    "walk_forward": {"start": "2015-01-01", "end": "2018-12-31"},
    "pair_selector": "test_fixed_pairs",
    "pair_selector_params": {"pairs": [["AAA", "BBB"], ["AAA", "CCC"]]},
    "strategy": "test_zscore",
    "sizer": "test_equal_dollar",
}


def _wait(tc: TestClient, run_id: int) -> None:
    deadline = time.monotonic() + 60
    while time.monotonic() < deadline:
        if tc.get(f"/backtests/{run_id}").json()["status"] in ("done", "failed"):
            return
        time.sleep(0.05)
    raise AssertionError(f"run {run_id} did not finish")


@pytest.fixture
def api(synthetic_market: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    repo = Repository(path=tmp_path / "ptp.sqlite")
    with TestClient(create_app(repo)) as tc:
        for z in (2.0, 1.5):
            cfg = {**CONFIG, "name": f"dash_z{z}", "strategy_params": {"z_entry": z}}
            _wait(tc, tc.post("/backtests", json=cfg).json()["run_id"])

        def fake_request(method: str, path: str, **kwargs):
            response = tc.request(
                method, path, params=kwargs.get("params"), json=kwargs.get("json")
            )
            if response.status_code >= 400:
                raise client.ApiError(f"{response.status_code}: {response.json().get('detail')}")
            return response

        monkeypatch.setattr(client, "_request", fake_request)
        client.st.cache_data.clear()
        yield
        client.st.cache_data.clear()


@pytest.mark.parametrize(
    "page", ["new_backtest.py", "runs.py", "results.py", "pair_explorer.py", "compare.py"]
)
def test_page_renders_without_errors(api: None, page: str) -> None:
    at = AppTest.from_file(str(FRONTEND / "views" / page), default_timeout=60)
    at.run()
    assert not at.exception, at.exception
    assert at.title, "every page has a title"


def test_new_backtest_builds_a_valid_config(api: None) -> None:
    at = AppTest.from_file(str(FRONTEND / "views" / "new_backtest.py"), default_timeout=60)
    at.run()
    # Thresholds out of order disable the Run button and show an error.
    at.number_input(key="nb_z_exit").set_value(3.0).run()
    assert any("exit < entry < stop-loss" in e.value for e in at.error)


def test_run_backtest_submits_to_the_api(api: None) -> None:
    at = AppTest.from_file(str(FRONTEND / "views" / "new_backtest.py"), default_timeout=60)
    at.run()
    before = len(client.list_runs())
    at.text_input(key="nb_name").set_value("from_dashboard").run()
    next(b for b in at.button if b.label == "Run backtest").click().run()
    assert not at.exception, at.exception
    runs = client.list_runs()
    assert len(runs) == before + 1 and runs[0]["name"] == "from_dashboard"


def test_frontend_window_calendar_matches_backtester() -> None:
    for wf in (
        research.DEVELOPMENT,
        {
            "start": "2012-01-01",
            "end": "2026-02-28",
            "formation_months": 12,
            "trading_months": 6,
            "step_months": 6,
        },
    ):
        ours = research.windows(wf)
        theirs = make_windows(WalkForwardConfig.model_validate(wf))
        assert len(ours) == len(theirs)
        for row, w in zip(ours.itertuples(), theirs, strict=True):
            assert (row.window_id, row.trading_start, row.trading_end) == (
                w.window_id,
                w.trading_start,
                w.trading_end,
            )
            assert (row.formation_start, row.formation_end) == (w.formation_start, w.formation_end)


def test_formatting() -> None:
    assert ui.fmt(-0.1202, "pct") == "−12.0%"
    assert ui.fmt(0.139, "dd") == "−13.9%"
    assert ui.fmt(69098.3, "usd_k") == "$69.1k"
    assert ui.fmt(float("nan"), "num") == "—"
    assert ui.sector_label("sector:Energy") == "Energy"
    assert isinstance(research.windows(research.DEVELOPMENT), pd.DataFrame)
