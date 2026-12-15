"""Unit tests for the data-correction step (``ptp.data.clean``)."""

from __future__ import annotations

import pandas as pd
import pytest

from ptp.data.clean import Correction, apply_corrections


def _prices() -> pd.DataFrame:
    dates = pd.to_datetime(["2016-07-01", "2016-07-05", "2016-07-06"])
    rows = []
    for t in ("DHR", "KO"):
        for d in dates:
            rows.append(
                {
                    "date": d,
                    "ticker": t,
                    "open": 10.0,
                    "high": 11.0,
                    "low": 9.0,
                    "close": 10.0,
                    "adj_open": 10.0,
                    "adj_close": 10.0,
                    "volume": 100,
                }
            )
    return pd.DataFrame(rows)


DHR_FIX = (
    Correction(
        ticker="DHR",
        start=None,
        end="2016-07-05",
        fields=("adj_close", "adj_open"),
        factor=2.0,
        reason="test",
        source="test",
    ),
)


def test_scales_only_target_ticker_fields_and_dates():
    out, applied = apply_corrections(_prices(), DHR_FIX)

    before = out[(out.ticker == "DHR") & (out.date < pd.Timestamp("2016-07-05"))]
    on_after = out[(out.ticker == "DHR") & (out.date >= pd.Timestamp("2016-07-05"))]
    ko = out[out.ticker == "KO"]

    # Only pre-event DHR adjusted fields are doubled.
    assert (before["adj_close"] == 20.0).all()
    assert (before["adj_open"] == 20.0).all()
    # Raw fields and the event day / other tickers are untouched.
    assert (before["close"] == 10.0).all()
    assert (on_after["adj_close"] == 10.0).all()
    assert (ko["adj_close"] == 10.0).all()

    assert applied[0]["rows_affected"] == 1
    assert applied[0]["fields"] == ["adj_close", "adj_open"]


def test_does_not_mutate_input():
    df = _prices()
    apply_corrections(df, DHR_FIX)
    assert (df["adj_close"] == 10.0).all()


def test_raises_when_no_rows_match():
    fix = (
        Correction(
            ticker="NOPE",
            start=None,
            end="2016-07-05",
            fields=("adj_close",),
            factor=2.0,
            reason="t",
            source="t",
        ),
    )
    with pytest.raises(ValueError, match="matched no rows"):
        apply_corrections(_prices(), fix)
