"""API tests: a full background run on the synthetic market, errors and the queue."""

from __future__ import annotations

import threading
import time
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import tests.helpers.plugins  # noqa: F401  (registers the test plugins)
from ptp.api.app import create_app
from ptp.core.schemas import EQUITY_COLUMNS, TRADE_COLUMNS
from ptp.db import Repository

pytestmark = pytest.mark.integration

CONFIG = {
    "name": "api_synthetic",
    "walk_forward": {"start": "2015-01-01", "end": "2018-12-31"},
    "pair_selector": "test_fixed_pairs",
    "pair_selector_params": {"pairs": [["AAA", "BBB"], ["AAA", "CCC"]]},
    "strategy": "test_zscore",
    "sizer": "test_equal_dollar",
}


@pytest.fixture
def repo(tmp_path: Path) -> Repository:
    return Repository(path=tmp_path / "ptp.sqlite")


@pytest.fixture
def client(synthetic_market: Path, repo: Repository) -> Iterator[TestClient]:
    with TestClient(create_app(repo)) as c:
        yield c


def wait_until_finished(client: TestClient, run_id: int, timeout: float = 60.0) -> dict:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        run = client.get(f"/backtests/{run_id}").json()
        if run["status"] in ("done", "failed"):
            return run
        time.sleep(0.05)
    raise AssertionError(f"run {run_id} did not finish in {timeout}s")


def test_health(client: TestClient) -> None:
    assert client.get("/health").json() == {"status": "ok"}


def test_plugins_expose_params_schema(client: TestClient) -> None:
    strategies = {p["name"]: p for p in client.get("/plugins/strategy").json()}
    assert "z_entry" in strategies["test_zscore"]["params_schema"]["properties"]
    assert client.get("/plugins/nonsense").status_code == 404


def test_backtest_runs_in_background_and_results_are_served(client: TestClient) -> None:
    response = client.post("/backtests", json=CONFIG)
    assert response.status_code == 202
    run_id = response.json()["run_id"]

    run = wait_until_finished(client, run_id)
    assert run["status"] == "done", run["error"]
    assert run["progress"] == 1.0
    assert run["config"]["name"] == "api_synthetic"
    assert run["metrics"]["n_trades"] > 0

    trades = client.get(f"/backtests/{run_id}/trades").json()
    assert len(trades) == run["metrics"]["n_trades"]
    assert list(trades[0]) == list(TRADE_COLUMNS)
    assert len(trades[0]["entry_date"]) == 10  # "YYYY-MM-DD"

    equity = client.get(f"/backtests/{run_id}/equity").json()
    assert list(equity[0]) == list(EQUITY_COLUMNS)

    signals = client.get(f"/backtests/{run_id}/signals", params={"pair_id": "AAA__BBB"}).json()
    assert {s["pair_id"] for s in signals} == {"AAA__BBB"}

    assert [r["run_id"] for r in client.get("/backtests").json()] == [run_id]

    assert client.delete(f"/backtests/{run_id}").status_code == 204
    assert client.get(f"/backtests/{run_id}").status_code == 404


def test_failed_run_keeps_error_message(client: TestClient) -> None:
    config = {**CONFIG, "data_version": "v19990101"}  # does not exist
    run_id = client.post("/backtests", json=config).json()["run_id"]
    run = wait_until_finished(client, run_id)
    assert run["status"] == "failed"
    assert "v19990101" in run["error"]


def test_bad_config_is_422(client: TestClient) -> None:
    assert client.post("/backtests", json={"name": "x"}).status_code == 422  # no walk_forward
    response = client.post("/backtests", json={**CONFIG, "strategy": "no_such_strategy"})
    assert response.status_code == 422
    assert "no_such_strategy" in response.json()["detail"]


def test_unknown_run_is_404(client: TestClient) -> None:
    for path in ("/backtests/999", "/backtests/999/trades", "/backtests/999/equity"):
        response = client.get(path)
        assert response.status_code == 404
        assert "detail" in response.json()
    assert client.delete("/backtests/999").status_code == 404


def test_only_one_simulation_runs_at_a_time(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    import ptp.api.app as api_module

    active, peak, lock = [0], [0], threading.Lock()
    real_execute = api_module.execute_run

    def counting_execute(repo, run_id, config):
        with lock:
            active[0] += 1
            peak[0] = max(peak[0], active[0])
        try:
            time.sleep(0.1)
            return real_execute(repo, run_id, config)
        finally:
            with lock:
                active[0] -= 1

    monkeypatch.setattr(api_module, "execute_run", counting_execute)
    ids = [client.post("/backtests", json=CONFIG).json()["run_id"] for _ in range(3)]
    runs = [wait_until_finished(client, i) for i in ids]

    assert [r["status"] for r in runs] == ["done"] * 3
    assert peak[0] == 1


def test_universes_lists_sp500_and_sectors(client: TestClient) -> None:
    universes = {u["name"]: u["n_tickers"] for u in client.get("/universes").json()}
    assert universes["sp500"] == 3
    assert universes["sector:Test"] == 2
    assert universes["sector:Other"] == 1


def test_prices_returns_wide_adjusted_close(client: TestClient) -> None:
    rows = client.get(
        "/prices", params={"tickers": "AAA,BBB", "start": "2016-01-01", "end": "2016-01-31"}
    ).json()
    assert rows and set(rows[0]) == {"date", "AAA", "BBB"}
    assert rows[0]["date"] >= "2016-01-01" and rows[-1]["date"] <= "2016-01-31"
    assert (
        client.get("/prices", params={"tickers": "", "start": "x", "end": "y"}).status_code == 422
    )
