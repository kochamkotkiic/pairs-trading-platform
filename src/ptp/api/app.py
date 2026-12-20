"""FastAPI application (contract section 12). Owner: O3.

Start locally:   uvicorn ptp.api.app:app --port 8000
In Docker:       docker compose up   (service ``api``)
Live docs:       http://localhost:8000/docs

Long simulations run in the background: ``POST /backtests`` stores the run as
``pending`` and returns its ``run_id`` at once (HTTP 202); the dashboard polls
``GET /backtests/{run_id}``. A single worker thread runs one simulation at a time,
the rest wait in a FIFO queue. The queue lives in this process, so the API must run
as ONE process (no ``uvicorn --workers N``).

Not implemented yet: ``/pairs/discover`` and ``/backtests/compare`` (the dashboard
compares runs by reading each run's metrics and equity).
"""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager
from typing import Any

import pandas as pd
from fastapi import FastAPI, HTTPException, Query, Request, Response, status
from pydantic import BaseModel

from ptp.core.config import BacktestConfig
from ptp.core.registry import CATEGORIES, RegistryError, available, get
from ptp.data.loader import get_prices, get_sectors
from ptp.data.storage import DataNotFoundError, resolve_version
from ptp.db.repository import Repository, RunNotFoundError
from ptp.run import check_plugins, execute_run, load_plugins

log = logging.getLogger(__name__)


class RunCreated(BaseModel):
    run_id: int
    status: str


class PluginInfo(BaseModel):
    name: str
    params_schema: dict[str, Any] | None


class UniverseInfo(BaseModel):
    name: str  # value for BacktestConfig.universe, e.g. "sector:Energy"
    n_tickers: int


def create_app(repo: Repository | None = None) -> FastAPI:
    """Build the app. Tests pass their own ``Repository``; production opens the default DB."""

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        app.state.repo = repo if repo is not None else Repository()
        n = app.state.repo.fail_unfinished()
        if n:
            log.warning("marked %d unfinished run(s) from a previous start as failed", n)
        load_plugins()
        app.state.worker = ThreadPoolExecutor(max_workers=1, thread_name_prefix="backtest")
        try:
            yield
        finally:
            # Queued runs are dropped; they are marked failed at the next start.
            app.state.worker.shutdown(wait=False, cancel_futures=True)

    app = FastAPI(
        title="Pairs Trading Platform API",
        version="0.1.0",
        lifespan=lifespan,
    )

    def _repo(request: Request) -> Repository:
        return request.app.state.repo

    def _run_or_404(repo: Repository, run_id: int) -> dict[str, Any]:
        try:
            return repo.get_run(run_id)
        except RunNotFoundError:
            raise HTTPException(status.HTTP_404_NOT_FOUND, f"Run {run_id} not found") from None

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/universes", response_model=list[UniverseInfo])
    def list_universes() -> list[UniverseInfo]:
        """``sp500`` first, then one entry per sector, largest first."""
        try:
            sectors = get_sectors()
        except DataNotFoundError as exc:
            raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, str(exc)) from None
        counts = sectors.value_counts()
        out = [UniverseInfo(name="sp500", n_tickers=len(sectors))]
        out += [UniverseInfo(name=f"sector:{name}", n_tickers=int(n)) for name, n in counts.items()]
        return out

    @app.get("/prices")
    def prices(
        tickers: str = Query(..., description="Comma-separated, e.g. KO,PEP"),
        start: str = Query(..., description="YYYY-MM-DD"),
        end: str = Query(..., description="YYYY-MM-DD"),
        data_version: str | None = None,
    ) -> Response:
        """Adjusted close prices (wide: ``date`` + one column per ticker), e.g. for pair charts."""
        names = [t.strip().upper() for t in tickers.split(",") if t.strip()]
        if not names or len(names) > 20:
            raise HTTPException(422, "Give 1-20 comma-separated tickers")
        try:
            start_ts, end_ts = pd.Timestamp(start), pd.Timestamp(end)
        except ValueError:
            raise HTTPException(422, "start and end must be dates (YYYY-MM-DD)") from None
        try:
            version = resolve_version("prices", data_version)
            df = get_prices(names, start_ts, end_ts, "adj_close", version)
        except (FileNotFoundError, ValueError) as exc:
            raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from None
        return _json_records(df.reset_index())

    @app.get("/plugins/{category}", response_model=list[PluginInfo])
    def list_plugins(category: str) -> list[PluginInfo]:
        if category not in CATEGORIES:
            raise HTTPException(
                status.HTTP_404_NOT_FOUND,
                f"Unknown category {category!r}. Valid: {', '.join(CATEGORIES)}",
            )
        out = []
        for name in available(category):  # type: ignore[arg-type]
            model = getattr(get(category, name), "params_model", None)  # type: ignore[arg-type]
            schema = model.model_json_schema() if model is not None else None
            out.append(PluginInfo(name=name, params_schema=schema))
        return out

    @app.post("/backtests", status_code=status.HTTP_202_ACCEPTED, response_model=RunCreated)
    def submit_backtest(config: BacktestConfig, request: Request) -> RunCreated:
        try:
            check_plugins(config)
        except RegistryError as exc:
            raise HTTPException(422, str(exc)) from None  # same code as a schema error
        repo = _repo(request)
        run_id = repo.create_run(config)
        request.app.state.worker.submit(execute_run, repo, run_id, config)
        return RunCreated(run_id=run_id, status="pending")

    @app.get("/backtests")
    def list_backtests(
        request: Request,
        limit: int = Query(50, ge=1, le=500),
        offset: int = Query(0, ge=0),
    ) -> list[dict[str, Any]]:
        return _repo(request).list_runs(limit=limit, offset=offset)

    @app.get("/backtests/{run_id}")
    def get_backtest(run_id: int, request: Request) -> dict[str, Any]:
        return _run_or_404(_repo(request), run_id)

    @app.get("/backtests/{run_id}/trades")
    def get_trades(run_id: int, request: Request) -> Response:
        repo = _repo(request)
        _run_or_404(repo, run_id)
        return _json_records(repo.get_trades(run_id))

    @app.get("/backtests/{run_id}/equity")
    def get_equity(run_id: int, request: Request) -> Response:
        repo = _repo(request)
        _run_or_404(repo, run_id)
        return _json_records(repo.get_equity(run_id))

    @app.get("/backtests/{run_id}/pairs")
    def get_pairs(run_id: int, request: Request) -> Response:
        repo = _repo(request)
        _run_or_404(repo, run_id)
        return _json_records(repo.get_pairs(run_id))

    @app.get("/backtests/{run_id}/signals")
    def get_signals(run_id: int, request: Request, pair_id: str | None = None) -> Response:
        repo = _repo(request)
        _run_or_404(repo, run_id)
        return _json_records(repo.get_signals(run_id, pair_id=pair_id))

    @app.delete("/backtests/{run_id}", status_code=status.HTTP_204_NO_CONTENT)
    def delete_backtest(run_id: int, request: Request) -> Response:
        repo = _repo(request)
        run = _run_or_404(repo, run_id)
        if run["status"] == "running":
            raise HTTPException(status.HTTP_409_CONFLICT, f"Run {run_id} is running")
        repo.delete_run(run_id)  # a pending run is skipped by the worker
        return Response(status_code=status.HTTP_204_NO_CONTENT)

    return app


def _json_records(df: pd.DataFrame) -> Response:
    """DataFrame -> JSON list of rows; dates as ``YYYY-MM-DD``, NaN as null."""
    df = df.copy()
    for col in df.columns:
        if pd.api.types.is_datetime64_any_dtype(df[col]):
            df[col] = df[col].dt.strftime("%Y-%m-%d")
    return Response(df.to_json(orient="records"), media_type="application/json")


app = create_app()
