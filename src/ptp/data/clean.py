"""Apply known data corrections to a raw price version and write a cleaned version.

Raw downloaded data is the source of truth and is never modified. This step reads a
raw version, applies the documented corrections below, and writes a new *derived*
version (same date with a ``c<N>`` suffix, e.g. ``v20261112`` -> ``v20261112c1``). The
context data (VIX, S&P 500) is copied unchanged so the cleaned version resolves on its
own. The cleaned version's ``manifest.json`` records exactly what was changed and why.

Each correction is one row in ``CORRECTIONS`` below: self-documenting, reviewed in a PR.
Add a row when a new data-quality issue is confirmed; keep raw OHLC untouched unless the
raw print itself is wrong.

Usage (from the repo root, virtual environment active):

    python -m ptp.data.clean                                  # newest raw -> <raw>c1
    python -m ptp.data.clean --source v20261112 --version v20261112c1
"""

from __future__ import annotations

import argparse
import logging
from dataclasses import asdict, dataclass
from typing import Any

import pandas as pd

from ptp.data.storage import (
    BASE_VERSION_RE,
    dataset_path,
    list_versions,
    resolve_version,
    write_context,
    write_manifest,
    write_prices,
)

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class Correction:
    """One documented data-quality fix: multiply ``fields`` by ``factor`` for ``ticker``
    on rows with ``start <= date < end`` (``start=None`` means from the beginning)."""

    ticker: str
    start: str | None  # inclusive lower bound, None = open
    end: str  # EXCLUSIVE upper bound (fix rows strictly before this date)
    fields: tuple[str, ...]
    factor: float
    reason: str
    source: str


# ---------------------------------------------------------------------------
# The corrections we apply. One row per confirmed issue. Keep it short and readable.
# ---------------------------------------------------------------------------
CORRECTIONS: tuple[Correction, ...] = (
    Correction(
        ticker="DHR",
        start=None,
        end="2016-07-05",  # Fortive (FTV) spin-off ex-date; fix rows strictly before it
        fields=("adj_close", "adj_open"),
        factor=1.5633,  # 1 / 0.6397 = pre-event Yahoo/Tiingo adjusted-price ratio
        reason=(
            "Yahoo mis-scaled the entire pre-spin-off ADJUSTED series by a constant "
            "factor, so adj_close shows a false +61% jump on 2016-07-05. Raw OHLC is "
            "correct (real traded prices), so only the adjusted fields are rescaled."
        ),
        source="notebooks/01_data_exploration.ipynb (DHR case study, cross-checked vs Tiingo)",
    ),
)


def apply_corrections(
    prices: pd.DataFrame, corrections: tuple[Correction, ...] = CORRECTIONS
) -> tuple[pd.DataFrame, list[dict[str, Any]]]:
    """Return ``(corrected_prices, applied_log)``. Pure: no I/O, input not mutated.

    ``applied_log`` has one dict per correction, including how many rows it touched,
    for the manifest. Raises if a correction touched zero rows (likely a typo).
    """
    out = prices.copy()
    dates = pd.to_datetime(out["date"])
    applied: list[dict[str, Any]] = []
    for c in corrections:
        mask = (out["ticker"] == c.ticker) & (dates < pd.Timestamp(c.end))
        if c.start is not None:
            mask &= dates >= pd.Timestamp(c.start)
        n = int(mask.sum())
        if n == 0:
            raise ValueError(f"Correction for {c.ticker!r} ({c.start}..{c.end}) matched no rows")
        missing = [f for f in c.fields if f not in out.columns]
        if missing:
            raise ValueError(f"Correction for {c.ticker!r} references unknown fields: {missing}")
        for field in c.fields:
            out.loc[mask, field] = out.loc[mask, field] * c.factor
        applied.append({**asdict(c), "fields": list(c.fields), "rows_affected": n})
        logger.info(
            "Corrected %s: x%.4f on %s, %d rows (date < %s)", c.ticker, c.factor, c.fields, n, c.end
        )
    return out, applied


def _latest_base_version() -> str:
    """Newest raw (un-suffixed) price version, e.g. ``v20261112``."""
    bases = [v for v in list_versions("prices") if BASE_VERSION_RE.match(v)]
    if not bases:
        raise ValueError("No raw (un-suffixed) price version found to clean")
    return bases[-1]


def run(source: str | None = None, version: str | None = None) -> str:
    """Read raw ``source``, apply corrections, write cleaned ``version``. Returns it."""
    src = resolve_version("prices", source) if source else _latest_base_version()
    if not BASE_VERSION_RE.match(src):
        raise ValueError(
            f"Source {src!r} looks already-derived; clean a raw version to avoid stacking fixes"
        )
    out_version = version or f"{src}c1"
    logger.info("Cleaning prices %s -> %s", src, out_version)

    prices = pd.read_parquet(dataset_path("prices", src))
    corrected, applied = apply_corrections(prices)
    write_prices(corrected, out_version)

    # Context (VIX, S&P 500) is unchanged; copy it so the cleaned version resolves alone.
    context = pd.read_parquet(dataset_path("context", src))
    write_context(context, out_version)

    info: dict[str, Any] = {
        "version": out_version,
        "derived_from": src,
        "created_at": pd.Timestamp.now().isoformat(timespec="seconds"),
        "corrections": applied,
        "note": "Cleaned version: raw data with documented corrections (ptp.data.clean).",
    }
    write_manifest("prices", out_version, info)
    logger.info("Saved cleaned version %s (%d correction(s))", out_version, len(applied))
    return out_version


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--source", help="raw version to clean (default: newest raw)")
    parser.add_argument("--version", help="output version name (default: <source>c1)")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    run(args.source, args.version)


if __name__ == "__main__":
    main()
