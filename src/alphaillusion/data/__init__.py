"""Data sources, Parquet store, checks, manifest and holdout guard (docs/SDD.md section 5)."""

from alphaillusion.data.bars import BAR_COLUMNS, BarSchemaError, normalise_bars
from alphaillusion.data.source import DataSource, Instrument
from alphaillusion.data.store import BarStore, HoldoutBoundaryError, default_store, load_bars

__all__ = [
    "BAR_COLUMNS",
    "BarSchemaError",
    "BarStore",
    "DataSource",
    "HoldoutBoundaryError",
    "Instrument",
    "default_store",
    "load_bars",
    "normalise_bars",
]
