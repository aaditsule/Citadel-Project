"""One instrument's bars as arrays, with what many strategies share computed once
(docs/SDD.md section 14).

The results never depend on what is already cached: every value is a function of the
bars and of its key alone, and the arrays are read-only.
"""

from __future__ import annotations

from datetime import date

import numpy as np
import pandas as pd
from numpy.typing import NDArray

from alphaillusion.backtest.indicators import compute_indicator
from alphaillusion.data.bars import IST
from alphaillusion.spec.canonical import indicator_key
from alphaillusion.spec.schema import IndicatorSpec

Floats = NDArray[np.float64]


def _frozen(values: Floats) -> Floats:
    view = values.view()
    view.flags.writeable = False
    return view


class Market:
    """Prices, indicators, windows and benchmark returns of one instrument.

    ``bars`` must not be changed while the object is in use. The cache has no limit; it
    is meant to live as long as one batch of strategies. An indicator takes 8 bytes per
    bar, about 30 kB for fifteen years of days.
    """

    def __init__(self, bars: pd.DataFrame) -> None:
        self.bars = bars
        self.prices = {
            name: _frozen(bars[name].to_numpy(dtype=np.float64))
            for name in ("open", "high", "low", "close")
        }
        self._indicators: dict[str, Floats] = {}
        self._windows: dict[tuple[date, date], slice] = {}
        self._benchmarks: dict[tuple[int, int], Floats] = {}

    @classmethod
    def of(cls, bars: pd.DataFrame | Market) -> Market:
        return bars if isinstance(bars, Market) else cls(bars)

    def __len__(self) -> int:
        return len(self.bars)

    def indicator(self, ind: IndicatorSpec) -> Floats:
        """`compute_indicator`, once per definition whatever the indicator is called."""
        key = indicator_key(ind)
        if key not in self._indicators:
            self._indicators[key] = _frozen(compute_indicator(self.bars, ind))
        return self._indicators[key]

    def window(self, days: tuple[date, date]) -> slice:
        """Rows from the first to the last of ``days``, both included."""
        if days not in self._windows:
            ts = self.bars["ts"]
            first = pd.Timestamp(days[0], tz=IST)
            after = pd.Timestamp(days[1], tz=IST) + pd.Timedelta(days=1)
            self._windows[days] = slice(int(ts.searchsorted(first)), int(ts.searchsorted(after)))
        return self._windows[days]

    def benchmark(self, window: slice) -> Floats:
        """Close-to-close simple returns without costs; 0 on the first bar of all, which
        has no previous close."""
        key = (window.start, window.stop)
        if key not in self._benchmarks:
            close = self.prices["close"]
            returns = close[window] / previous(close, window) - 1.0
            if window.start == 0:
                returns[0] = 0.0
            self._benchmarks[key] = _frozen(returns)
        return self._benchmarks[key]


def previous(values: Floats, window: slice) -> Floats:
    """The value of the day before, for each day of ``window``; NaN before the first bar."""
    return np.concatenate([[np.nan], values])[window]
