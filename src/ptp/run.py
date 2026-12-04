"""Run simulations and store their results. Used by the API worker and by experiments.

Experiments (E1-E7) are run from the command line, inside the API container so the
results land in the same database the dashboard reads:

    docker compose run --rm api python -m ptp.run experiments/e1_baseline.yaml
    docker compose run --rm api python -m ptp.run experiments/e2_*.yaml

Each YAML file is one ``BacktestConfig`` and becomes one stored run.
"""

from __future__ import annotations

import argparse
import contextlib
import logging
import sys
import traceback
from collections.abc import Callable, Sequence
from pathlib import Path

from ptp.core.config import BacktestConfig, load_config
from ptp.core.registry import RegistryError, get
from ptp.db.repository import Repository, RunNotFoundError

log = logging.getLogger(__name__)

# Write progress to the database only when it moved by at least this much.
PROGRESS_STEP = 0.01


def load_plugins() -> None:
    """Import the backtest engines and every plugin package so ``@register`` runs."""
    import ptp.backtest  # noqa: F401  (registers the engines)
    from ptp.backtest.vectorized import load_plugins as load_strategy_plugins

    load_strategy_plugins()


def check_plugins(config: BacktestConfig) -> None:
    """Raise ``RegistryError`` if the config names a plugin that does not exist."""
    load_plugins()
    get("backtester", config.engine)
    get("pair_selector", config.pair_selector)
    get("strategy", config.strategy)
    get("sizer", config.sizer)
    if config.ml.filter is not None:
        get("signal_filter", config.ml.filter)


def execute_run(repo: Repository, run_id: int, config: BacktestConfig) -> bool:
    """Run one stored ``pending`` run to the end. Returns True if it finished ``done``.

    Errors never escape: they are written to the run (``status = "failed"``, ``error``).
    """
    try:
        repo.set_status(run_id, "running")
    except RunNotFoundError:
        log.info("run %s was deleted before it started", run_id)
        return False

    last = [0.0]

    def progress(value: float) -> None:
        if value - last[0] >= PROGRESS_STEP or value >= 1.0:
            last[0] = value
            repo.set_progress(run_id, value)

    try:
        load_plugins()
        backtester = get("backtester", config.engine)()
        result = backtester.run(config, progress=progress)
        repo.save_result(run_id, result)
    except RunNotFoundError:
        log.info("run %s was deleted while running", run_id)
        return False
    except Exception as exc:  # any plugin error must end up in the run, not crash the worker
        log.exception("run %s failed", run_id)
        with contextlib.suppress(RunNotFoundError):
            repo.set_status(run_id, "failed", error=_describe(exc))
        return False
    return True


def run_config(
    repo: Repository, config: BacktestConfig, echo: Callable[[str], None] = print
) -> int:
    """Create a run for ``config``, execute it now and return its ``run_id``."""
    run_id = repo.create_run(config)
    echo(f"[run {run_id}] {config.name}: started")
    ok = execute_run(repo, run_id, config)
    row = repo.get_run(run_id)
    if ok:
        sharpe = row["metrics"].get("sharpe")
        echo(f"[run {run_id}] done in {row['duration_s']:.1f}s, sharpe={sharpe}")
    else:
        echo(f"[run {run_id}] FAILED: {row['error'].splitlines()[0]}")
    return run_id


def _describe(exc: BaseException) -> str:
    """Short message first (shown in the UI), full traceback after it."""
    head = str(exc) if isinstance(exc, RegistryError) else f"{type(exc).__name__}: {exc}"
    return head + "\n\n" + "".join(traceback.format_exception(exc))


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m ptp.run",
        description="Run simulations from YAML configs and store them in the result database.",
    )
    parser.add_argument("configs", nargs="+", type=Path, help="BacktestConfig YAML file(s)")
    parser.add_argument("--db", type=Path, default=None, help="SQLite file (default: env/results)")
    args = parser.parse_args(argv)

    configs = [(path, load_config(path)) for path in args.configs]  # validate all first
    repo = Repository(path=args.db)
    failed = 0
    for _path, config in configs:
        run_id = run_config(repo, config)
        failed += repo.get_run(run_id)["status"] != "done"
    print(f"{len(configs) - failed}/{len(configs)} runs done")
    return 1 if failed else 0


if __name__ == "__main__":
    logging.basicConfig(level=logging.WARNING)
    sys.exit(main())
