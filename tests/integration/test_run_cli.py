"""``python -m ptp.run``: experiments from YAML files end up in the result store."""

from __future__ import annotations

from pathlib import Path

import pytest

import tests.helpers.plugins  # noqa: F401  (registers the test plugins)
from ptp.core import BacktestConfig, save_config
from ptp.db import Repository
from ptp.run import main

pytestmark = pytest.mark.integration

BASE = {
    "walk_forward": {"start": "2015-01-01", "end": "2018-12-31"},
    "pair_selector": "test_fixed_pairs",
    "strategy": "test_zscore",
    "sizer": "test_equal_dollar",
}


def test_cli_stores_one_run_per_yaml(synthetic_market: Path, tmp_path: Path) -> None:
    paths = []
    for name in ("e_ok", "e_missing_data"):
        extra = {"data_version": "v19990101"} if name == "e_missing_data" else {}
        path = tmp_path / f"{name}.yaml"
        save_config(BacktestConfig.model_validate({"name": name, **BASE, **extra}), path)
        paths.append(str(path))
    db = tmp_path / "ptp.sqlite"

    assert main([*paths, "--db", str(db)]) == 1  # one run failed

    runs = {r["name"]: r for r in Repository(path=db).list_runs()}
    assert runs["e_ok"]["status"] == "done"
    assert runs["e_missing_data"]["status"] == "failed"
