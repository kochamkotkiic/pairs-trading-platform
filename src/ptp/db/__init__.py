"""Storage of simulation results (runs, trades, equity, metrics) and its repository. Owner: O3.

Technology: SQLite (WAL mode) via SQLAlchemy, one file per person, by default
``results/ptp.sqlite`` (decision OQ-1, see docs/ARCHITECTURE.md). Use only
``Repository``; nothing else should open the database.
"""

from ptp.db.engine import db_path, make_engine
from ptp.db.repository import Repository, RunNotFoundError
from ptp.db.tables import RUN_STATUSES

__all__ = ["RUN_STATUSES", "Repository", "RunNotFoundError", "db_path", "make_engine"]
