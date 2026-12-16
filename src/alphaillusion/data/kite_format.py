"""Kite's CSV and JSON turned into the project's types (docs/BROKER_Zerodha.md
sections 4 and 7). Pure functions: no network, no files."""

from __future__ import annotations

import csv
import io
import json
from collections.abc import Sequence
from datetime import date, datetime
from typing import Any, Literal

import pandas as pd

from alphaillusion.config.models import UniverseConfig
from alphaillusion.data.bars import IST, PRICE_COLUMNS
from alphaillusion.data.kite import KiteError, KiteResponseError
from alphaillusion.data.source import Instrument

FUTURE_SUFFIX = "-FUT"
_MASTER_COLUMNS = frozenset(
    {
        "instrument_token",
        "tradingsymbol",
        "name",
        "expiry",
        "instrument_type",
        "segment",
        "exchange",
    }
)
Row = dict[str, str]


class InstrumentResolutionError(KiteError):
    """Part of the universe has no unique match in the instrument master."""


# ------------------------------------------------------------------------ candles


def _number(value: Any, kind: type | tuple[type, ...]) -> Any:
    if isinstance(value, bool) or not isinstance(value, kind):
        raise ValueError(f"unexpected value {value!r}")
    return value


def _timestamp(value: Any) -> datetime:
    stamp = datetime.fromisoformat(_number(value, str))
    if stamp.tzinfo is None:
        raise ValueError(f"timestamp {value!r} has no offset")
    return stamp


def parse_candles(body: bytes) -> pd.DataFrame:
    """One candle response as a frame with the columns of SDD 5.1, ``ts`` in IST.

    Rows keep their order and duplicates stay: the caller decides about them. ``oi`` is
    missing unless the response has a seventh value. A row of any other shape raises
    `KiteResponseError`.
    """
    try:
        rows = json.loads(body)["data"]["candles"]
        widths = {len(row) for row in rows}
        if not widths <= {6} and widths != {7}:
            raise ValueError(f"rows of {sorted(widths)} values")
        stamps = [_timestamp(row[0]) for row in rows]
        prices = {
            name: [float(_number(row[k], (int, float))) for row in rows]
            for k, name in enumerate(PRICE_COLUMNS, start=1)
        }
        volume = [_number(row[5], int) for row in rows]
        oi = [_number(row[6], int) if len(row) == 7 else None for row in rows]
    except (ValueError, KeyError, TypeError) as exc:
        raise KiteResponseError(f"unexpected candle format: {exc}") from exc
    ts = pd.Series(pd.to_datetime(stamps, utc=True)).dt.tz_convert(IST)
    return pd.DataFrame(
        {
            "ts": ts.astype(pd.DatetimeTZDtype("us", IST)),
            **{name: pd.Series(values, dtype="float64") for name, values in prices.items()},
            "volume": pd.Series(volume, dtype="int64"),
            "oi": pd.Series(oi, dtype="Int64"),
        }
    )


# -------------------------------------------------------------------- instruments


def _read_master(master: bytes) -> list[Row]:
    try:
        rows = list(csv.DictReader(io.StringIO(master.decode("utf-8"))))
    except (UnicodeDecodeError, csv.Error) as exc:
        raise KiteResponseError(f"unreadable instrument master: {exc}") from exc
    if not rows or not set(rows[0]) >= _MASTER_COLUMNS:
        raise KiteResponseError("the instrument master lacks the documented columns")
    return rows


def resolve_instruments(
    master: bytes, universe: UniverseConfig, stocks: Sequence[str], today: date
) -> list[Instrument]:
    """Find every instrument of the universe in Kite's instrument master.

    Order: indices, stocks, futures, each as listed. Index futures are named
    ``<name>-FUT`` and refer to the live contract that expires first, to be requested
    with ``continuous=1``; a contract is live through its expiry day. Raises
    `InstrumentResolutionError` naming everything without exactly one match, so that
    no instrument drops out of the study unnoticed.
    """
    rows = _read_master(master)
    nse = [r for r in rows if r["exchange"] == "NSE"]
    indices = [r for r in nse if r["segment"] == "INDICES"]
    # Kite gives indices the type EQ too, so the segment is what tells them apart.
    equities = [r for r in nse if r["segment"] == "NSE" and r["instrument_type"] == "EQ"]
    contracts = [r for r in rows if r["exchange"] == "NFO" and r["instrument_type"] == "FUT"]
    out: list[Instrument] = []
    problems: list[str] = []

    def add(
        symbol: str, kind: Literal["index", "stock", "future"], found: list[Row], **extra: Any
    ) -> None:
        if len(found) != 1:
            problems.append(f"{kind} {symbol} ({len(found)} matches)")
            return
        reference = {
            "instrument_token": int(found[0]["instrument_token"]),
            "tradingsymbol": found[0]["tradingsymbol"],
        }
        out.append(
            Instrument(
                symbol=symbol,
                kind=kind,
                exchange=found[0]["exchange"],
                source_ref=reference | extra,
            )
        )

    for symbol in universe.indices:
        add(symbol, "index", [r for r in indices if r["tradingsymbol"] == symbol])
    for symbol in stocks:
        add(symbol, "stock", [r for r in equities if r["tradingsymbol"] == symbol])
    for name in universe.futures:
        expiries = [(date.fromisoformat(r["expiry"]), r) for r in contracts if r["name"] == name]
        nearest = min((day for day, _ in expiries if day >= today), default=None)
        found = [r for day, r in expiries if day == nearest]
        add(name + FUTURE_SUFFIX, "future", found, continuous=True, expiry=str(nearest))
    if problems:
        raise InstrumentResolutionError(
            f"not found, or not unique, in Kite's instrument list: {', '.join(problems)}"
        )
    return out
