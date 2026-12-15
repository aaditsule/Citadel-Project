"""The bar schema (docs/SDD.md section 5.1).

`normalise_bars` decides only whether a frame *is* a set of bars: columns, types, time
zone, order. Whether the bars are plausible (``high < low``, zero volume, missing
days) is the job of the data checks, which must be able to see such rows.
"""

from __future__ import annotations

import re

import numpy as np
import pandas as pd

IST = "Asia/Kolkata"
PRICE_COLUMNS = ("open", "high", "low", "close")
BAR_COLUMNS = ("ts", *PRICE_COLUMNS, "volume", "oi")

# Symbols become file names, so nothing that could name another directory is allowed.
_SYMBOL_RE = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9 &_.-]*[A-Za-z0-9])?")


class BarSchemaError(ValueError):
    """A frame does not have the columns, types or ordering of SDD 5.1."""


def check_symbol(symbol: str) -> str:
    if not _SYMBOL_RE.fullmatch(symbol):
        raise ValueError(
            f"invalid symbol {symbol!r}: use letters, digits, spaces and & _ . - only, "
            "starting and ending with a letter or digit"
        )
    return symbol


def _whole_numbers(values: pd.Series, name: str, *, nullable: bool) -> pd.Series:
    try:
        numbers = pd.to_numeric(values).astype("Float64")
        whole = pd.to_numeric(values).astype("Int64")
    except (TypeError, ValueError) as exc:
        raise BarSchemaError(f"column {name!r} must hold whole numbers: {exc}") from exc
    if not nullable and bool(whole.isna().any()):
        raise BarSchemaError(f"column {name!r} has a missing value")
    if bool((numbers.dropna() < 0).any()):
        raise BarSchemaError(f"column {name!r} has a negative value")
    return whole if nullable else whole.astype("int64")


def normalise_bars(bars: pd.DataFrame) -> pd.DataFrame:
    """Return ``bars`` in the canonical form of SDD 5.1, or raise `BarSchemaError`.

    ``ts`` must carry a time zone and is converted to IST; timestamps must be strictly
    increasing, so duplicates and disorder are errors here. ``oi`` is optional and is
    filled with missing values. The input is not modified and its index is ignored.
    """
    required = [c for c in BAR_COLUMNS if c != "oi"]
    missing = [c for c in required if c not in bars.columns]
    extra = [str(c) for c in bars.columns if c not in BAR_COLUMNS]
    if missing or extra:
        raise BarSchemaError(f"wrong columns: missing {missing}, unexpected {extra}")

    ts = bars["ts"]
    if not isinstance(ts.dtype, pd.DatetimeTZDtype):
        raise BarSchemaError(f"column 'ts' must be a timestamp with a time zone, got {ts.dtype}")
    if bool(ts.isna().any()):
        raise BarSchemaError("column 'ts' has a missing value")
    ts = ts.dt.tz_convert(IST).astype(pd.DatetimeTZDtype("us", IST)).reset_index(drop=True)
    if not (ts.is_monotonic_increasing and ts.is_unique):
        raise BarSchemaError("column 'ts' must be strictly increasing")

    columns: dict[str, pd.Series] = {"ts": ts}
    for name in PRICE_COLUMNS:
        try:
            price = bars[name].astype("float64").reset_index(drop=True)
        except (TypeError, ValueError) as exc:
            raise BarSchemaError(f"column {name!r} must be numeric: {exc}") from exc
        if not np.isfinite(price.to_numpy()).all():
            raise BarSchemaError(f"column {name!r} has a missing or infinite value")
        columns[name] = price
    volume = bars["volume"].reset_index(drop=True)
    columns["volume"] = _whole_numbers(volume, "volume", nullable=False)
    if "oi" in bars.columns:
        oi = bars["oi"].reset_index(drop=True)
        columns["oi"] = _whole_numbers(oi, "oi", nullable=True)
    else:
        columns["oi"] = pd.Series(pd.NA, index=ts.index, dtype="Int64")
    return pd.DataFrame(columns, columns=list(BAR_COLUMNS))


def require_daily(bars: pd.DataFrame) -> None:
    """Daily bars carry the session date at 00:00 IST (SDD 5.1)."""
    if bool((bars["ts"] != bars["ts"].dt.normalize()).any()):
        raise BarSchemaError("daily bars must be stamped 00:00 IST")
