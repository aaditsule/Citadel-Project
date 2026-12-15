"""What a market-data vendor must provide (docs/API.md section 1.1).

Nothing outside an adapter module knows the vendor's formats. Changing vendor means
writing another class with these two methods and changing ``data.source``.
"""

from __future__ import annotations

from datetime import date
from typing import Any, Literal, Protocol, runtime_checkable

import pandas as pd
from pydantic import BaseModel, ConfigDict, Field, field_validator

from alphaillusion.config.models import Interval, UniverseConfig
from alphaillusion.data.bars import check_symbol


class Instrument(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    symbol: str
    """Name used across the project and as a file name, e.g. ``NIFTY 50``, ``NIFTY-FUT``."""
    kind: Literal["index", "stock", "future"]
    exchange: str
    source_ref: dict[str, Any] = Field(default_factory=dict)
    """Adapter-specific reference, e.g. ``{"instrument_token": 256265}``."""

    @field_validator("symbol")
    @classmethod
    def _symbol(cls, value: str) -> str:
        return check_symbol(value)


@runtime_checkable
class DataSource(Protocol):
    name: str

    def list_instruments(self, universe: UniverseConfig) -> list[Instrument]: ...

    def fetch_bars(
        self, instrument: Instrument, interval: Interval, start: date, end: date
    ) -> pd.DataFrame:
        """Bars from ``start`` to ``end``, both inclusive, with the columns of SDD 5.1."""
        ...
