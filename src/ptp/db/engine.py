"""Connection to the SQLite result store.

The database is one file, by default ``results/ptp.sqlite`` (override with
``PTP_RESULTS_DB``). It runs in WAL mode, so the API can read while the background
worker writes.

WAL is only safe when every program using the file runs on the same machine (it
relies on shared memory). On Windows, Docker containers run in a separate VM, so do
not open the same file from Windows (e.g. a notebook) and from a container at the
same time. See docs/ARCHITECTURE.md.
"""

from __future__ import annotations

import os
from pathlib import Path

from sqlalchemy import Engine, create_engine, event

from ptp.db.tables import metadata

DEFAULT_DB_PATH = Path("results") / "ptp.sqlite"


def db_path() -> Path:
    """Path of the SQLite file: ``$PTP_RESULTS_DB`` if set, else ``results/ptp.sqlite``."""
    return Path(os.environ.get("PTP_RESULTS_DB", str(DEFAULT_DB_PATH)))


def _on_connect(dbapi_connection, _record) -> None:
    cursor = dbapi_connection.cursor()
    cursor.execute("PRAGMA journal_mode=WAL")
    cursor.execute("PRAGMA synchronous=NORMAL")  # safe with WAL, much faster than FULL
    cursor.execute("PRAGMA foreign_keys=ON")  # needed for ON DELETE CASCADE
    cursor.close()


def make_engine(path: str | Path | None = None) -> Engine:
    """Open (and create if needed) the result store, with all tables."""
    path = Path(path) if path is not None else db_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    engine = create_engine(
        f"sqlite:///{path.as_posix()}",
        # Wait up to 30 s for a lock instead of failing at once; the worker thread
        # and API requests share the file.
        connect_args={"timeout": 30, "check_same_thread": False},
    )
    event.listen(engine, "connect", _on_connect)
    metadata.create_all(engine)
    return engine
