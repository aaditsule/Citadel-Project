"""Parquet store for development bars (docs/SDD.md sections 4, 5.1 and 11).

The holdout boundary is enforced twice: the writer refuses a row on or after
``holdout_start``, and the reader filters on it whatever the file holds. This module
has no path to the holdout directory.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import get_args

import pandas as pd
import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq

from alphaillusion.config import load_config, load_env
from alphaillusion.config.models import Interval
from alphaillusion.data.bars import (
    IST,
    BarSchemaError,
    check_symbol,
    normalise_bars,
    require_daily,
)

BASE_CONFIG = Path("configs/base.yaml")
REAL = "real"
_SYNTH_RE = re.compile(r"synth:([a-z0-9][a-z0-9_-]*)")

_ARROW_SCHEMA = pa.schema(
    [
        pa.field("ts", pa.timestamp("us", tz=IST), nullable=False),
        pa.field("open", pa.float64(), nullable=False),
        pa.field("high", pa.float64(), nullable=False),
        pa.field("low", pa.float64(), nullable=False),
        pa.field("close", pa.float64(), nullable=False),
        pa.field("volume", pa.int64(), nullable=False),
        pa.field("oi", pa.int64(), nullable=True),
    ]
)


class HoldoutBoundaryError(ValueError):
    """Bars on or after ``splits.holdout_start`` were offered as development data."""


def midnight(day: date) -> pd.Timestamp:
    return pd.Timestamp(day.year, day.month, day.day, tz=IST)


def _check_day(value: date | None, name: str) -> None:
    # A datetime is a date to Python, but its time and zone would be silently dropped.
    if value is not None and (isinstance(value, datetime) or not isinstance(value, date)):
        raise TypeError(f"{name} must be a plain date, got {type(value).__name__}")


def write_parquet(bars: pd.DataFrame, path: Path) -> None:
    """Write to a temporary file and rename, so a crash leaves no partial file. The
    schema and compression are fixed and no pandas metadata is stored, so equal bars
    give equal bytes."""
    table = pa.Table.from_pandas(bars, schema=_ARROW_SCHEMA, preserve_index=False)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    try:
        pq.write_table(table.replace_schema_metadata(None), temporary, compression="zstd")
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def read_parquet(path: Path, keep: pc.Expression | None = None) -> pd.DataFrame:
    """Bars of one file, only the rows matching ``keep``."""
    with path.open("rb") as handle:
        stored = pq.read_schema(handle)
    if not stored.equals(_ARROW_SCHEMA):
        raise BarSchemaError(f"{path} does not have the bar schema of SDD 5.1")
    table = pq.read_table(path, filters=keep, partitioning=None)
    return normalise_bars(table.to_pandas(types_mapper={pa.int64(): pd.Int64Dtype()}.get))


@dataclass(frozen=True)
class BarStore:
    artifacts_dir: Path
    holdout_start: date

    def dev_path(self, symbol: str, interval: Interval) -> Path:
        if interval not in get_args(Interval):
            raise ValueError(f"unknown interval {interval!r}")
        return self.artifacts_dir / "data" / "dev" / interval / f"{check_symbol(symbol)}.parquet"

    def synth_path(self, synth_id: str, symbol: str) -> Path:
        if not _SYNTH_RE.fullmatch(f"synth:{synth_id}"):
            raise ValueError(f"invalid synthetic dataset id {synth_id!r}")
        return self.artifacts_dir / "synth" / synth_id / f"{check_symbol(symbol)}.parquet"

    def write_dev_bars(self, symbol: str, interval: Interval, bars: pd.DataFrame) -> Path:
        """Store development bars, replacing any earlier file. Nothing is written if a
        bar is malformed or falls on or after ``holdout_start``."""
        path = self.dev_path(symbol, interval)
        clean = normalise_bars(bars)
        if interval == "day":
            require_daily(clean)
        late = int((clean["ts"] >= midnight(self.holdout_start)).sum())
        if late:
            raise HoldoutBoundaryError(
                f"{symbol}: {late} bar(s) on or after holdout_start ({self.holdout_start}) "
                "offered as development data"
            )
        write_parquet(clean, path)
        return path

    def load_bars(
        self,
        symbol: str,
        interval: Interval = "day",
        start: date | None = None,
        end: date | None = None,
        dataset: str = REAL,
    ) -> pd.DataFrame:
        """See `load_bars`."""
        _check_day(start, "start")
        _check_day(end, "end")
        if start is not None and end is not None and start > end:
            raise ValueError(f"start ({start}) is after end ({end})")
        path = self.dev_path(symbol, interval)
        if dataset != REAL:
            match = _SYNTH_RE.fullmatch(dataset)
            if match is None:
                raise ValueError(f"unknown dataset {dataset!r}: use 'real' or 'synth:<synth_id>'")
            if interval != "day":
                raise ValueError("synthetic datasets hold daily bars only")
            path = self.synth_path(match[1], symbol)
        if not path.is_file():
            raise FileNotFoundError(f"no bars for {symbol!r} ({interval}, {dataset}) at {path}")

        # Applied inside the read: later rows never reach a frame.
        stop = self.holdout_start
        if end is not None:
            stop = min(stop, end + timedelta(days=1))
        keep = pc.field("ts") < pa.scalar(midnight(stop), pa.timestamp("us", tz=IST))
        if start is not None:
            keep &= pc.field("ts") >= pa.scalar(midnight(start), pa.timestamp("us", tz=IST))
        return read_parquet(path, keep)


def default_store() -> BarStore:
    """The project's store: ``ALPHA_ARTIFACTS_DIR`` and the ``holdout_start`` of
    ``configs/base.yaml``, both relative to the working directory.

    The date always comes from the base file, never from an experiment's config, so no
    experiment can move the boundary. Without the file this fails; no date is assumed.
    """
    return BarStore(load_env().artifacts_dir, load_config(BASE_CONFIG).splits.holdout_start)


def load_bars(
    symbol: str,
    interval: Interval = "day",
    start: date | None = None,
    end: date | None = None,
    dataset: str = REAL,
) -> pd.DataFrame:
    """Development bars from ``start`` to ``end``, both inclusive, in SDD 5.1 form.

    Never returns a row on or after ``splits.holdout_start``, whatever is asked for and
    whatever the file holds; a range wholly inside the holdout gives an empty frame.
    ``dataset`` is ``real`` or ``synth:<synth_id>`` (daily only). Raises
    ``FileNotFoundError`` when the bars have not been stored.
    """
    return default_store().load_bars(symbol, interval, start, end, dataset)
