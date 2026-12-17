"""Indicator values, one per bar (docs/STRATEGY_SPEC.md section 3, definitions D50).

The value at bar *t* uses bars up to and including *t* only. It is NaN while there are
too few bars, and where the definition divides by zero. Pure functions.

Smoothing follows Wilder (1978) for ``rsi`` and ``atr``; bands follow Bollinger in using
the population standard deviation. Every recursive average starts at the plain mean of
its first ``period`` values.
"""

from __future__ import annotations

from typing import Literal

import numpy as np
import pandas as pd
from numpy.lib.stride_tricks import sliding_window_view
from numpy.typing import NDArray
from scipy.signal import lfilter

from alphaillusion.spec.schema import (
    AtrIndicator,
    BBandsIndicator,
    IndicatorSpec,
    MacdIndicator,
    RocIndicator,
    RsiIndicator,
    ZscoreIndicator,
)

Floats = NDArray[np.float64]


def warmup_bars(ind: IndicatorSpec) -> int:
    """Number of bars at the start of a series for which ``ind`` has no value."""
    if isinstance(ind, MacdIndicator):
        return ind.params.slow - 1 + (0 if ind.output == "line" else ind.params.signal - 1)
    if ind.type in ("sma", "ema", "zscore", "bbands"):
        return ind.params.period - 1
    return ind.params.period


def _pad(values: Floats, n: int) -> Floats:
    """``values`` moved to the end of a series of ``n`` bars, NaN before."""
    out = np.full(n, np.nan)
    if len(values):
        out[n - len(values) :] = values
    return out


def _windows(x: Floats, period: int) -> Floats:
    """One row per complete window of ``period`` values; no rows if there is none."""
    if len(x) < period:
        return np.empty((0, period))
    return sliding_window_view(x, period)


def _mean(x: Floats, period: int) -> Floats:
    """The mean of `_mean_std` alone, which takes most of its time for the deviation."""
    w = _windows(x, period)
    return np.where(w.max(axis=1) == w.min(axis=1), w[:, 0], w.mean(axis=1))


def _mean_std(x: Floats, period: int, ddof: int) -> tuple[Floats, Floats]:
    """Per complete window. A window of equal values has exactly that mean and zero
    deviation, which rounding would otherwise spoil."""
    w = _windows(x, period)
    flat = w.max(axis=1) == w.min(axis=1)
    mean = np.where(flat, w[:, 0], w.mean(axis=1))
    std = np.where(flat, 0.0, w.std(axis=1, ddof=ddof))
    return mean, std


def _smooth(x: Floats, period: int, weight: float) -> Floats:
    """``y = y_prev + weight * (x - y_prev)`` from the mean of the first ``period``
    values on; the result starts at that mean."""
    if len(x) < period:
        return np.empty(0)
    start = x[:period].mean()
    rest, _ = lfilter([weight], [1.0, weight - 1.0], x[period:], zi=[(1.0 - weight) * start])
    return np.concatenate([[start], rest])


def _ema(x: Floats, period: int) -> Floats:
    return _smooth(x, period, 2.0 / (period + 1))


def _change(x: Floats, period: int) -> Floats:
    """Percent change over ``period`` bars; NaN where the earlier value is zero."""
    then = x[:-period]
    return 100.0 * (x[period:] / np.where(then == 0, np.nan, then) - 1.0)


def _rsi(x: Floats, period: int) -> Floats:
    change = np.diff(x)
    up = _smooth(np.maximum(change, 0.0), period, 1.0 / period)
    down = _smooth(np.maximum(-change, 0.0), period, 1.0 / period)
    total = up + down
    still = total == 0  # no movement at all: neither strong nor weak
    return np.where(still, 50.0, 100.0 * up / np.where(still, 1.0, total))


def _atr(high: Floats, low: Floats, close: Floats, period: int) -> Floats:
    before = close[:-1]
    true_range = np.maximum(high[1:], before) - np.minimum(low[1:], before)
    return _smooth(true_range, period, 1.0 / period)


def _macd(
    x: Floats, fast: int, slow: int, signal: int, output: Literal["line", "signal", "hist"]
) -> Floats:
    slow_ema = _ema(x, slow)
    fast_ema = _ema(x, fast)
    line = fast_ema[len(fast_ema) - len(slow_ema) :] - slow_ema
    if output == "line":
        return line
    signal_line = _ema(line, signal)
    if output == "signal":
        return signal_line
    return line[len(line) - len(signal_line) :] - signal_line


def _zscore(x: Floats, period: int) -> Floats:
    mean, std = _mean_std(x, period, ddof=0)
    return (x[len(x) - len(mean) :] - mean) / np.where(std == 0, np.nan, std)


def compute_indicator(bars: pd.DataFrame, ind: IndicatorSpec) -> Floats:
    """Values of ``ind`` on ``bars``, as long as ``bars``; the first `warmup_bars` are NaN.

    ``roc`` and ``stddev`` are in percent; ``stddev`` is not annualised.
    """
    n = len(bars)

    def column(name: str) -> Floats:
        return bars[name].to_numpy(dtype=np.float64)

    if isinstance(ind, AtrIndicator):
        return _pad(_atr(column("high"), column("low"), column("close"), ind.params.period), n)
    x = column(ind.input)
    if isinstance(ind, MacdIndicator):
        p = ind.params
        return _pad(_macd(x, p.fast, p.slow, p.signal, ind.output), n)
    period = ind.params.period
    if isinstance(ind, BBandsIndicator):
        mean, std = _mean_std(x, period, ddof=0)
        side = {"upper": 1.0, "middle": 0.0, "lower": -1.0}[ind.output]
        return _pad(mean + side * ind.params.k * std, n)
    if isinstance(ind, RsiIndicator):
        return _pad(_rsi(x, period), n)
    if isinstance(ind, RocIndicator):
        return _pad(_change(x, period), n)
    if isinstance(ind, ZscoreIndicator):
        return _pad(_zscore(x, period), n)
    match ind.type:
        case "sma":
            return _pad(_mean(x, period), n)
        case "ema":
            return _pad(_ema(x, period), n)
        case "stddev":
            return _pad(_mean_std(_change(x, 1), period, ddof=1)[1], n)
        case "highest":
            return _pad(_windows(x[:-1], period).max(axis=1), n)
        case "lowest":
            return _pad(_windows(x[:-1], period).min(axis=1), n)
