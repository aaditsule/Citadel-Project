"""Summary statistics of a daily return series: Sharpe, moments, drawdown, turnover.

Pure functions on one-dimensional NumPy arrays. Every docstring states its source and
whether the result is annualised. A statistic that is undefined for its input (too few
observations, no variation) is returned as ``nan``; the caller stores it as null.
Inputs that are not one-dimensional or contain a non-finite value raise ``ValueError``.

The risk-free rate is zero throughout (D22): a caller that wants another rate
subtracts it from the returns first.
"""

from __future__ import annotations

import math

import numpy as np
from numpy.typing import ArrayLike, NDArray

TRADING_DAYS = 252

FloatArray = NDArray[np.float64]


def _series(values: ArrayLike, name: str) -> FloatArray:
    array = np.asarray(values, dtype=np.float64)
    if array.ndim != 1:
        raise ValueError(f"{name} must be one-dimensional, got shape {array.shape}")
    if not np.isfinite(array).all():
        raise ValueError(f"{name} contains a non-finite value")
    return array


def _is_constant(array: FloatArray) -> bool:
    # Exact test on the data. A computed standard deviation of a constant series can
    # come out as a tiny non-zero number, which would turn into an enormous Sharpe.
    return bool(array.size == 0 or np.ptp(array) == 0.0)


def annualised_return(returns: ArrayLike, periods: int = TRADING_DAYS) -> float:
    """Arithmetic mean return per period times ``periods`` (D37). **Annualised.**

    This is the numerator of the annualised Sharpe ratio, so
    ``sharpe == annualised_return / annualised_volatility``. It is not a compound
    growth rate. ``nan`` for an empty series.
    """
    r = _series(returns, "returns")
    if r.size == 0:
        return math.nan
    return float(r.mean()) * periods


def annualised_volatility(returns: ArrayLike, periods: int = TRADING_DAYS) -> float:
    """Sample standard deviation (``ddof=1``) times ``sqrt(periods)``. **Annualised.**

    ``nan`` for fewer than two observations.
    """
    r = _series(returns, "returns")
    if r.size < 2:
        return math.nan
    return float(r.std(ddof=1)) * math.sqrt(periods)


def sharpe(returns: ArrayLike, periods: int = TRADING_DAYS) -> float:
    """Sharpe ratio: ``mean(r) / std(r, ddof=1) * sqrt(periods)``. **Annualised.**

    Source: docs/SDD.md section 6.6; risk-free rate zero (D22). ``returns`` are
    per-period simple returns and include flat days. Pass ``periods=1`` for the
    non-annualised ratio that ``psr`` and ``dsr`` take.

    ``nan`` for fewer than two observations or a series with no variation.
    """
    r = _series(returns, "returns")
    if r.size < 2 or _is_constant(r):
        return math.nan
    std = float(r.std(ddof=1))
    if std == 0.0:  # values so small that their variance underflows
        return math.nan
    return float(r.mean()) / std * math.sqrt(periods)


def _standardised_moment(r: FloatArray, order: int) -> float:
    """``m_order / m2**(order / 2)`` with population moments; ``nan`` if undefined.

    The deviations are divided by the largest of them before being raised to a power.
    The ratio does not depend on scale, and this keeps it exact for very small values,
    whose powers would otherwise underflow.
    """
    if _is_constant(r):
        return math.nan
    deviations = r - r.mean()
    largest = float(np.abs(deviations).max())
    if largest == 0.0:
        return math.nan
    scaled = deviations / largest
    m2 = float(np.mean(scaled**2))
    return (
        float(np.mean(scaled**order)) / m2 ** (order // 2) / (math.sqrt(m2) if order % 2 else 1.0)
    )


def skewness(returns: ArrayLike) -> float:
    """Skewness from population moments: ``m3 / m2**1.5``, moments divided by n (D37).

    **Not annualised** (dimensionless, per period). Zero for a symmetric series.
    ``nan`` for an empty series or one with no variation.
    """
    return _standardised_moment(_series(returns, "returns"), 3)


def kurtosis(returns: ArrayLike) -> float:
    """Raw kurtosis from population moments: ``m4 / m2**2`` (D37). Normal = 3, not 0.

    **Not annualised** (dimensionless, per period). This is the ``kurt`` that ``psr``
    and ``dsr`` take. ``nan`` for an empty series or one with no variation.
    """
    return _standardised_moment(_series(returns, "returns"), 4)


def max_drawdown(returns: ArrayLike) -> float:
    """Largest peak-to-trough fall of the compounded equity curve, as a positive
    fraction (D37): 0.25 means a 25% fall. **Not annualised.**

    The curve starts at 1 before the first return and compounds ``1 + r``; that
    starting value counts as a peak, so a loss on the first day is a drawdown. Zero if
    the curve never falls. ``nan`` for an empty series.
    """
    r = _series(returns, "returns")
    if r.size == 0:
        return math.nan
    equity = np.concatenate(([1.0], np.cumprod(1.0 + r)))
    peaks = np.maximum.accumulate(equity)
    return float(np.max(1.0 - equity / peaks))


def turnover(positions: ArrayLike, periods: int = TRADING_DAYS) -> float:
    """One-way turnover: mean absolute daily change in position times ``periods``
    (D37). **Annualised.**

    ``positions`` are the daily positions (-1, 0, +1) over the window. The window
    starts flat, so holding a position on the first day counts as an entry. Each entry
    or exit counts 1 and a long-to-short flip counts 2: ten round trips a year give 20.
    A position still open on the last day is not counted as closed. ``nan`` for an
    empty series.
    """
    p = _series(positions, "positions")
    if p.size == 0:
        return math.nan
    changes = np.abs(np.diff(p, prepend=0.0))
    return float(changes.mean()) * periods


def exposure(positions: ArrayLike) -> float:
    """Mean of the daily position (-1, 0, +1) over the window. **Not annualised.**

    Source: docs/SDD.md section 6.7 (D24). ``nan`` for an empty series.
    """
    p = _series(positions, "positions")
    if p.size == 0:
        return math.nan
    return float(p.mean())


def excess_sharpe(
    returns: ArrayLike,
    positions: ArrayLike,
    benchmark_returns: ArrayLike,
    periods: int = TRADING_DAYS,
) -> float:
    """Sharpe ratio of the return in excess of an exposure-matched buy-and-hold.
    **Annualised.**

    Source: docs/SDD.md section 6.7 (D24). With ``exposure`` the mean position over
    the window, ``b`` the instrument's close-to-close simple return without costs and
    ``r`` the strategy's net return, the excess return is ``e = r - exposure * b`` and
    the result is ``mean(e) / std(e, ddof=1) * sqrt(periods)``.

    It asks whether the strategy's timing added anything over holding its own average
    position. ``nan`` wherever ``sharpe(returns)`` is ``nan``, and when ``e`` has no
    variation.
    """
    r = _series(returns, "returns")
    p = _series(positions, "positions")
    b = _series(benchmark_returns, "benchmark_returns")
    if not r.size == p.size == b.size:
        raise ValueError(
            f"returns, positions and benchmark_returns differ in length: "
            f"{r.size}, {p.size}, {b.size}"
        )
    if math.isnan(sharpe(r, periods)):
        return math.nan
    return sharpe(r - exposure(p) * b, periods)
