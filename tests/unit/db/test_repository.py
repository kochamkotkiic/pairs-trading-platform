"""Tests for the SQLite result store (contract section 13)."""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest
from sqlalchemy import text

import tests.helpers.plugins  # noqa: F401  (registers the test plugins)
from ptp.backtest import VectorizedBacktester
from ptp.core import BacktestConfig, Pair
from ptp.core.schemas import EQUITY_COLUMNS, SIGNAL_COLUMNS, TRADE_COLUMNS
from ptp.db import Repository, RunNotFoundError
from ptp.db.tables import data_columns, equity_curve, pairs, signals, trades


def synthetic_config(**overrides) -> BacktestConfig:
    data = {
        "name": "synthetic",
        "walk_forward": {"start": "2015-01-01", "end": "2018-12-31"},
        "pair_selector": "test_fixed_pairs",
        "pair_selector_params": {"pairs": [["AAA", "BBB"], ["AAA", "CCC"]]},
        "strategy": "test_zscore",
        "sizer": "test_equal_dollar",
    }
    data.update(overrides)
    return BacktestConfig.model_validate(data)


@pytest.fixture
def repo(tmp_path: Path) -> Repository:
    return Repository(path=tmp_path / "results" / "ptp.sqlite")


def test_tables_match_contract_schemas() -> None:
    assert data_columns(trades) == list(TRADE_COLUMNS)
    assert data_columns(equity_curve) == list(EQUITY_COLUMNS)
    assert data_columns(signals) == [*SIGNAL_COLUMNS, "window_id"]
    assert data_columns(pairs) == ["window_id", *Pair.model_fields]


def test_database_uses_wal_and_foreign_keys(repo: Repository) -> None:
    with repo.engine.connect() as conn:
        assert conn.execute(text("PRAGMA journal_mode")).scalar() == "wal"
        assert conn.execute(text("PRAGMA foreign_keys")).scalar() == 1


def test_run_lifecycle(repo: Repository) -> None:
    config = synthetic_config()
    run_id = repo.create_run(config)
    run = repo.get_run(run_id)
    assert run["status"] == "pending"
    assert run["progress"] == 0.0
    assert BacktestConfig.model_validate(run["config"]) == config

    repo.set_status(run_id, "running")
    repo.set_progress(run_id, 0.4)
    assert repo.get_run(run_id)["progress"] == pytest.approx(0.4)
    repo.set_status(run_id, "failed", error="boom")
    run = repo.get_run(run_id)
    assert (run["status"], run["error"]) == ("failed", "boom")

    with pytest.raises(ValueError):
        repo.set_status(run_id, "finished")
    with pytest.raises(RunNotFoundError):
        repo.get_run(999)


def test_save_and_read_back_full_result(synthetic_market: Path, repo: Repository) -> None:
    result = VectorizedBacktester().run(synthetic_config())
    run_id = repo.create_run(result.config)
    repo.save_result(run_id, result)

    run = repo.get_run(run_id)
    assert run["status"] == "done"
    assert run["progress"] == 1.0
    assert run["data_version"] == result.data_version
    assert run["metrics"]["n_trades"] == pytest.approx(result.metrics["n_trades"])

    stored = repo.get_trades(run_id)
    pd.testing.assert_frame_equal(
        stored, result.trades.reset_index(drop=True), check_dtype=False, check_exact=False
    )
    pd.testing.assert_frame_equal(
        repo.get_equity(run_id),
        result.equity.reset_index(drop=True),
        check_dtype=False,
        check_exact=False,
    )
    stored_pairs = repo.get_pairs(run_id)
    assert len(stored_pairs) == len(result.pairs)
    assert (stored_pairs["window_id"] >= 0).all()

    one_pair = repo.get_signals(run_id, pair_id="AAA__BBB")
    assert set(one_pair["pair_id"]) == {"AAA__BBB"}
    assert one_pair["date"].is_monotonic_increasing


def test_delete_cascades_and_list_is_newest_first(synthetic_market: Path, repo: Repository) -> None:
    result = VectorizedBacktester().run(synthetic_config())
    first = repo.create_run(result.config)
    repo.save_result(first, result)
    second = repo.create_run(synthetic_config(name="second"))

    assert [r["run_id"] for r in repo.list_runs()] == [second, first]
    assert "config" not in repo.list_runs()[0]

    repo.delete_run(first)
    assert repo.get_trades(first).empty
    assert repo.get_equity(first).empty
    with pytest.raises(RunNotFoundError):
        repo.delete_run(first)
    assert repo.count_runs() == 1


def test_fail_unfinished_marks_interrupted_runs(repo: Repository) -> None:
    pending = repo.create_run(synthetic_config())
    running = repo.create_run(synthetic_config())
    repo.set_status(running, "running")
    done = repo.create_run(synthetic_config())
    repo.set_status(done, "done")

    assert repo.fail_unfinished() == 2
    assert repo.get_run(pending)["status"] == "failed"
    assert repo.get_run(running)["status"] == "failed"
    assert repo.get_run(done)["status"] == "done"
