"""Tables of the result store (contract section 13).

Column names follow the DataFrame schemas in ``ptp.core.schemas`` (trade log section 9,
equity section 10.1, signals section 4.3) and ``ptp.core.types.Pair`` (section 3.1),
so a DataFrame can be written and read back without renaming. A test checks that the
two stay in sync.

Every result table references ``backtest_runs.run_id`` with ``ON DELETE CASCADE``:
deleting a run deletes everything it produced.
"""

from __future__ import annotations

from sqlalchemy import (
    JSON,
    Column,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    MetaData,
    String,
    Table,
    Text,
)

metadata = MetaData()

RUN_STATUSES: tuple[str, ...] = ("pending", "running", "done", "failed")


def _run_fk() -> Column:
    return Column(
        "run_id",
        Integer,
        ForeignKey("backtest_runs.run_id", ondelete="CASCADE"),
        nullable=False,
    )


backtest_runs = Table(
    "backtest_runs",
    metadata,
    Column("run_id", Integer, primary_key=True, autoincrement=True),
    Column("name", String, nullable=False),
    Column("created_at", DateTime, nullable=False),
    Column("status", String, nullable=False),  # RUN_STATUSES
    Column("progress", Float, nullable=False, default=0.0),  # 0..1
    Column("config", JSON, nullable=False),  # BacktestConfig.model_dump(mode="json")
    Column("data_version", String),  # known once the run has resolved it
    Column("duration_s", Float),
    Column("error", Text),
)

trades = Table(
    "trades",
    metadata,
    _run_fk(),
    Column("trade_id", Integer, nullable=False),
    Column("event_id", String, nullable=False),
    Column("pair_id", String, nullable=False),
    Column("ticker_a", String, nullable=False),
    Column("ticker_b", String, nullable=False),
    Column("direction", Integer, nullable=False),
    Column("signal_date", Date, nullable=False),
    Column("entry_date", Date, nullable=False),
    Column("exit_signal_date", Date),
    Column("exit_date", Date),
    Column("holding_days", Integer),
    Column("hedge_ratio", Float),
    Column("qty_a", Float),
    Column("qty_b", Float),
    Column("entry_price_a", Float),
    Column("entry_price_b", Float),
    Column("exit_price_a", Float),
    Column("exit_price_b", Float),
    Column("entry_z", Float),
    Column("exit_z", Float),
    Column("gross_pnl", Float),
    Column("costs", Float),
    Column("pnl", Float),
    Column("ret", Float),
    Column("exit_reason", String),
    Column("window_id", Integer),
    Column("ml_proba", Float),
    Index("ix_trades_run", "run_id", "trade_id", unique=True),
)

equity_curve = Table(
    "equity_curve",
    metadata,
    _run_fk(),
    Column("date", Date, nullable=False),
    Column("equity", Float, nullable=False),
    Column("cash", Float),
    Column("gross_exposure", Float),
    Column("n_open_pairs", Integer),
    Column("daily_ret", Float),
    Index("ix_equity_run_date", "run_id", "date", unique=True),
)

metrics = Table(
    "metrics",
    metadata,
    _run_fk(),
    Column("name", String, nullable=False),
    Column("value", Float),  # NULL when the metric is undefined (NaN/inf)
    Index("ix_metrics_run_name", "run_id", "name", unique=True),
)

pairs = Table(
    "pairs",
    metadata,
    _run_fk(),
    Column("window_id", Integer, nullable=False),
    Column("pair_id", String, nullable=False),
    Column("ticker_a", String, nullable=False),
    Column("ticker_b", String, nullable=False),
    Column("hedge_ratio", Float),
    Column("intercept", Float),
    Column("half_life", Float),
    Column("pvalue", Float),
    Column("pvalue_adj", Float),
    Column("hurst", Float),
    Column("spread_mean", Float),
    Column("spread_std", Float),
    Column("formation_start", Date),
    Column("formation_end", Date),
    Column("score", Float),
    Index("ix_pairs_run", "run_id", "window_id"),
)

signals = Table(
    "signals",
    metadata,
    _run_fk(),
    Column("date", Date, nullable=False),
    Column("pair_id", String, nullable=False),
    Column("target", Integer, nullable=False),
    Column("zscore", Float),
    Column("spread", Float),
    Column("hedge_ratio", Float),
    Column("event", String),
    Column("window_id", Integer),
    Index("ix_signals_run_pair", "run_id", "pair_id", "date"),
)

# Result tables that hold one DataFrame each, keyed by run_id.
RESULT_TABLES: dict[str, Table] = {
    "trades": trades,
    "equity_curve": equity_curve,
    "pairs": pairs,
    "signals": signals,
}


def data_columns(table: Table) -> list[str]:
    """Columns of a result table without ``run_id``, in table order."""
    return [c.name for c in table.columns if c.name != "run_id"]


def date_columns(table: Table) -> list[str]:
    return [c.name for c in table.columns if isinstance(c.type, Date)]


def float_columns(table: Table) -> list[str]:
    return [c.name for c in table.columns if isinstance(c.type, Float)]
