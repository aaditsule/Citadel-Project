"""One signal-free price path from a source series (D18, D28, D49). Pure functions.

Every day after the first is taken apart into log moves: the gap from the previous close
to the open, and the high, low and close relative to the open. The mean close-to-close
log return is taken out of the gap, so the shape of a day is untouched. The method then
changes the days, and prices are rebuilt from the source's first bar, which is kept.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import get_args

import numpy as np
import pandas as pd
from numpy.typing import NDArray

from alphaillusion.config.models import SynthMethod
from alphaillusion.data.bars import normalise_bars

Floats = NDArray[np.float64]
METHODS: tuple[SynthMethod, ...] = get_args(SynthMethod)


@dataclass(frozen=True)
class _Days:
    """Log moves per day: ``gap`` from the previous close, the others from the open."""

    gap: Floats
    high: Floats
    low: Floats
    close: Floats


def _take_apart(bars: pd.DataFrame) -> _Days:
    o, h, lo, c = (bars[k].to_numpy(dtype=np.float64) for k in ("open", "high", "low", "close"))
    bad = (lo <= 0) | (h < np.maximum(o, c)) | (lo > np.minimum(o, c))
    if bad.any():
        raise ValueError(f"{int(bad.sum())} bar(s) with inconsistent prices in the source")
    if len(bars) < 3:
        raise ValueError("at least three bars are needed")
    gap = np.log(o[1:] / c[:-1])
    close = np.log(c / o)[1:]
    return _Days(
        gap=gap - (gap + close).mean(),
        high=np.log(h / o)[1:],
        low=np.log(lo / o)[1:],
        close=close,
    )


def _mirror(days: _Days, sign: Floats) -> _Days:
    """Days with ``sign`` -1 are turned upside down: high and low swap roles."""
    up = sign > 0
    return _Days(
        gap=days.gap * sign,
        high=np.where(up, days.high, -days.low),
        low=np.where(up, days.low, -days.high),
        close=days.close * sign,
    )


def _gaussian(days: _Days, rng: np.random.Generator) -> _Days:
    """Days of a random walk with the source's close-to-close volatility.

    Gap and open-to-close are independent normal draws whose variances stand in the
    source's proportion. High and low are drawn from the exact distributions of the
    maximum and minimum of a Brownian path between the day's open and close:
    ``P(max > m) = exp(-2 m (m - close) / variance)``, each on its own.
    """
    n = len(days.gap)
    total = float(np.var(days.gap + days.close, ddof=1))
    share = float(np.var(days.gap)) / float(np.var(days.gap) + np.var(days.close))
    gap = np.sqrt(total * share) * rng.standard_normal(n)
    variance = total * (1 - share)
    close = np.sqrt(variance) * rng.standard_normal(n)

    def extreme(end: Floats) -> Floats:
        u = 1.0 - rng.random(n)  # in (0, 1]
        return np.asarray((end + np.sqrt(end**2 - 2 * variance * np.log(u))) / 2)

    return _Days(gap=gap, high=extreme(close), low=-extreme(-close), close=close)


def make_path(bars: pd.DataFrame, method: SynthMethod, rng: np.random.Generator) -> pd.DataFrame:
    """A synthetic path with the dates, columns and first bar of ``bars``.

    ``shuffle``: the demeaned days drawn at random with replacement, each with its volume
    and open interest, so that no window of a path says anything about another (D49).
    ``sign_flip``: the demeaned days in place, each mirrored with probability one half.
    ``gaussian``: normal returns of the same volatility. The last two keep volume and
    open interest at their dates. The mean *log* return is what is removed, so the mean
    simple return stays at about half the variance.
    """
    days = _take_apart(bars)
    n = len(days.gap)
    order = np.arange(n)
    if method == "shuffle":
        order = rng.integers(0, n, n)
        days = _Days(days.gap[order], days.high[order], days.low[order], days.close[order])
    elif method == "sign_flip":
        days = _mirror(days, np.where(rng.random(n) < 0.5, -1.0, 1.0))
    elif method == "gaussian":
        days = _gaussian(days, rng)
    else:
        raise ValueError(f"unknown method {method!r}")

    # Rounding must not push a high below an open or close it was equal to.
    days = replace(
        days,
        high=np.maximum(days.high, np.maximum(days.close, 0.0)),
        low=np.minimum(days.low, np.minimum(days.close, 0.0)),
    )
    start = float(np.log(bars["close"].iloc[0]))
    closes = start + np.cumsum(days.gap + days.close)
    opens = np.concatenate([[start], closes[:-1]]) + days.gap
    path = bars.copy()
    moves = {"open": opens, "high": opens + days.high, "low": opens + days.low,
             "close": opens + days.close}  # fmt: skip
    for name, logs in moves.items():
        path[name] = np.concatenate([[float(bars[name].iloc[0])], np.exp(logs)])
    for name in ("volume", "oi"):
        path[name] = bars[name].take([0, *(order + 1)]).reset_index(drop=True)
    return normalise_bars(path)
