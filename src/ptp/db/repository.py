"""Repository: the only code that reads or writes the result store (contract section 13).

O1/O2 modules never touch the database. They return DataFrames inside a
``BacktestResult``; the API and ``python -m ptp.run`` hand it to ``Repository``.

    repo = Repository()                      # opens results/ptp.sqlite
    run_id = repo.create_run(config)         # status "pending"
    repo.set_status(run_id, "running")
    repo.save_result(run_id, result)         # status "done"
    trades = repo.get_trades(run_id)         # DataFrame, contract section 9
"""

from __future__ import annotations

import datetime as dt
import math
from collections.abc import Iterable
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from sqlalchemy import Engine, Table, delete, func, insert, select, update

from ptp.backtest.windows import make_windows
from ptp.core.config import BacktestConfig
from ptp.core.interfaces import BacktestResult
from ptp.db.engine import make_engine
from ptp.db.tables import (
    RUN_STATUSES,
    backtest_runs,
    data_columns,
    date_columns,
    equity_curve,
    float_columns,
    metrics,
    pairs,
    signals,
    trades,
)

UNFINISHED_STATUSES = ("pending", "running")


class RunNotFoundError(KeyError):
    """No run with this ``run_id``."""


class Repository:
    """Read/write access to stored simulation runs."""

    def __init__(self, engine: Engine | None = None, path: str | Path | None = None) -> None:
        self.engine = engine if engine is not None else make_engine(path)

    # ------------------------------------------------------------------
    # Runs
    # ------------------------------------------------------------------

    def create_run(self, config: BacktestConfig) -> int:
        """Register a new run with status ``pending``. Returns its ``run_id``."""
        with self.engine.begin() as conn:
            result = conn.execute(
                insert(backtest_runs).values(
                    name=config.name,
                    created_at=dt.datetime.now(dt.UTC).replace(tzinfo=None),
                    status="pending",
                    progress=0.0,
                    config=config.model_dump(mode="json"),
                    data_version=config.data_version,
                )
            )
            return int(result.inserted_primary_key[0])

    def set_status(self, run_id: int, status: str, *, error: str | None = None) -> None:
        if status not in RUN_STATUSES:
            raise ValueError(f"Unknown status {status!r}. Valid: {RUN_STATUSES}")
        values: dict[str, Any] = {"status": status}
        if error is not None:
            values["error"] = error
        self._update(run_id, values)

    def set_progress(self, run_id: int, progress: float) -> None:
        self._update(run_id, {"progress": float(min(max(progress, 0.0), 1.0))})

    def get_run(self, run_id: int) -> dict[str, Any]:
        """Run row plus its metrics: ``{run_id, name, status, progress, config, metrics, ...}``."""
        with self.engine.connect() as conn:
            row = (
                conn.execute(select(backtest_runs).where(backtest_runs.c.run_id == run_id))
                .mappings()
                .first()
            )
            if row is None:
                raise RunNotFoundError(run_id)
            metric_rows = conn.execute(
                select(metrics.c.name, metrics.c.value).where(metrics.c.run_id == run_id)
            ).all()
        out = dict(row)
        out["metrics"] = {name: value for name, value in metric_rows}
        return out

    def list_runs(self, limit: int = 50, offset: int = 0) -> list[dict[str, Any]]:
        """Newest first, without config and metrics (``RunSummary`` in contract section 12)."""
        cols = [c for c in backtest_runs.columns if c.name != "config"]
        query = select(*cols).order_by(backtest_runs.c.run_id.desc()).limit(limit).offset(offset)
        with self.engine.connect() as conn:
            return [dict(r) for r in conn.execute(query).mappings()]

    def count_runs(self) -> int:
        with self.engine.connect() as conn:
            return int(conn.execute(select(func.count()).select_from(backtest_runs)).scalar_one())

    def delete_run(self, run_id: int) -> None:
        """Delete a run and everything it produced."""
        with self.engine.begin() as conn:
            result = conn.execute(delete(backtest_runs).where(backtest_runs.c.run_id == run_id))
        if result.rowcount == 0:
            raise RunNotFoundError(run_id)

    def fail_unfinished(self, reason: str = "interrupted: the API was restarted") -> int:
        """Mark ``pending``/``running`` runs as ``failed`` (e.g. after a restart). Returns count."""
        with self.engine.begin() as conn:
            result = conn.execute(
                update(backtest_runs)
                .where(backtest_runs.c.status.in_(UNFINISHED_STATUSES))
                .values(status="failed", error=reason)
            )
        return int(result.rowcount)

    # ------------------------------------------------------------------
    # Results
    # ------------------------------------------------------------------

    def save_result(self, run_id: int, result: BacktestResult, store_signals: bool = True) -> None:
        """Store everything a backtest produced and mark the run ``done`` (one transaction)."""
        with self.engine.begin() as conn:
            exists = conn.execute(
                select(backtest_runs.c.run_id).where(backtest_runs.c.run_id == run_id)
            ).first()
            if exists is None:
                raise RunNotFoundError(run_id)
            for table, df in (
                (trades, result.trades),
                (equity_curve, result.equity),
                (pairs, _pairs_frame(result)),
                (signals, result.signals if store_signals else None),
            ):
                if df is not None and len(df):
                    conn.execute(insert(table), _records(df, table, run_id))
            metric_rows = [
                {"run_id": run_id, "name": name, "value": _clean(value)}
                for name, value in result.metrics.items()
            ]
            if metric_rows:
                conn.execute(insert(metrics), metric_rows)
            conn.execute(
                update(backtest_runs)
                .where(backtest_runs.c.run_id == run_id)
                .values(
                    status="done",
                    progress=1.0,
                    data_version=result.data_version,
                    duration_s=float(result.duration_s),
                    error=None,
                )
            )

    def get_trades(self, run_id: int) -> pd.DataFrame:
        return self._read(trades, run_id, order_by=["trade_id"])

    def get_equity(self, run_id: int) -> pd.DataFrame:
        return self._read(equity_curve, run_id, order_by=["date"])

    def get_pairs(self, run_id: int) -> pd.DataFrame:
        return self._read(pairs, run_id, order_by=["window_id", "pair_id"])

    def get_signals(self, run_id: int, pair_id: str | None = None) -> pd.DataFrame:
        where = {"pair_id": pair_id} if pair_id is not None else None
        return self._read(signals, run_id, order_by=["pair_id", "date"], where=where)

    def get_metrics(self, run_id: int) -> dict[str, float | None]:
        return self.get_run(run_id)["metrics"]

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    def _update(self, run_id: int, values: dict[str, Any]) -> None:
        with self.engine.begin() as conn:
            result = conn.execute(
                update(backtest_runs).where(backtest_runs.c.run_id == run_id).values(**values)
            )
        if result.rowcount == 0:
            raise RunNotFoundError(run_id)

    def _read(
        self,
        table: Table,
        run_id: int,
        order_by: Iterable[str],
        where: dict[str, Any] | None = None,
    ) -> pd.DataFrame:
        cols = data_columns(table)
        query = select(*(table.c[c] for c in cols)).where(table.c.run_id == run_id)
        for name, value in (where or {}).items():
            query = query.where(table.c[name] == value)
        query = query.order_by(*(table.c[c] for c in order_by))
        with self.engine.connect() as conn:
            rows = conn.execute(query).all()
        df = pd.DataFrame(rows, columns=cols)
        for col in date_columns(table):
            df[col] = pd.to_datetime(df[col])
        for col in float_columns(table):
            df[col] = df[col].astype(float)  # NULL -> NaN, as in the contract DataFrames
        return df


def _clean(value: Any) -> Any:
    """Turn numpy/pandas scalars into plain Python values; NaN/inf/NaT become None."""
    if value is None or value is pd.NaT:
        return None
    if isinstance(value, pd.Timestamp):
        return value.date()
    if isinstance(value, np.generic):
        value = value.item()
    if isinstance(value, float) and not math.isfinite(value):
        return None
    return value


def _records(df: pd.DataFrame, table: Table, run_id: int) -> list[dict[str, Any]]:
    cols = data_columns(table)
    missing = [c for c in cols if c not in df.columns]
    if missing:
        raise ValueError(f"{table.name}: DataFrame is missing columns {missing}")
    frame = df.loc[:, cols].astype(object)
    for col in date_columns(table):
        frame[col] = [None if pd.isna(v) else pd.Timestamp(v).date() for v in frame[col]]
    return [
        {"run_id": run_id, **{c: _clean(v) for c, v in zip(cols, row, strict=True)}}
        for row in frame.itertuples(index=False, name=None)
    ]


def _pairs_frame(result: BacktestResult) -> pd.DataFrame:
    """Selected pairs as a table, with the walk-forward window each was selected in."""
    if not result.pairs:
        return pd.DataFrame(columns=data_columns(pairs))
    window_by_start = {
        w.formation_start.date(): w.window_id for w in make_windows(result.config.walk_forward)
    }
    rows = []
    for p in result.pairs:
        row = p.model_dump()
        row["window_id"] = window_by_start.get(p.formation_start, -1)  # -1 = unknown window
        rows.append(row)
    return pd.DataFrame(rows)
