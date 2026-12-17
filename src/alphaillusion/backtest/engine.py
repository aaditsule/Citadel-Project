"""Daily returns and their statistics (docs/SDD.md sections 6.1, 6.6 to 6.8).

A day's return is made of two legs: from the previous close to the open with the
position of the day before, and from the open to the close with the position of the day.
Costs are charged on the day of the trade as a fraction of notional.
"""

from __future__ import annotations

import math
from typing import Literal

import numpy as np
import pandas as pd
from numpy.typing import NDArray
from pydantic import BaseModel, ConfigDict

from alphaillusion import metrics
from alphaillusion.backtest.costs import CostModel
from alphaillusion.backtest.positions import (
    InstrumentKind,
    Positions,
    count_trades,
    era_positions,
    era_windows,
)
from alphaillusion.config.models import Era
from alphaillusion.spec.schema import StrategySpec

Floats = NDArray[np.float64]


class SegmentStats(BaseModel):
    """Statistics of one window; None where one is not defined (SDD 6.6 to 6.8).

    Annualised: ``sharpe``, ``excess_sharpe``, ``return_ann``, ``vol_ann``, ``turnover``.
    """

    model_config = ConfigDict(frozen=True)

    sharpe: float | None
    exposure: float | None
    excess_sharpe: float | None
    return_ann: float | None
    vol_ann: float | None
    skew: float | None
    kurt: float | None
    max_dd: float | None
    trades: int
    turnover: float | None
    n_obs: int


class BacktestResult(BaseModel):
    """One strategy on one instrument in one era under one cost profile."""

    model_config = ConfigDict(frozen=True, arbitrary_types_allowed=True)

    status: Literal["ok", "no_trades", "not_applicable", "error"]
    direction_applied: str
    returns: NDArray[np.float32] | None = None
    """Daily net returns, in-sample then out-of-sample days."""
    positions: Positions | None = None
    is_stats: SegmentStats | None = None
    oos_stats: SegmentStats | None = None
    """None if the bars end before the out-of-sample window."""
    error: str | None = None


def _previous(values: Floats, window: slice) -> Floats:
    """The value of the day before, for each day of ``window``; NaN before the first bar."""
    return np.concatenate([[np.nan], values])[window]


def benchmark_returns(bars: pd.DataFrame, window: slice) -> Floats:
    """Close-to-close simple returns without costs; 0 on the first bar of all, which has
    no previous close."""
    close = bars["close"].to_numpy(dtype=np.float64)
    returns = close[window] / _previous(close, window) - 1.0
    if window.start == 0:
        returns[0] = 0.0
    return np.asarray(returns)


def strategy_returns(
    positions: Positions, bars: pd.DataFrame, window: slice, costs: CostModel
) -> Floats:
    """Net daily returns in ``window`` of ``positions``, which start from flat.

    A day held throughout earns the position times the close-to-close return, so a short
    position is kept at full notional from day to day. A day with a change earns the two
    legs, compounded if both are in the market (a flip).
    """
    open_ = bars["open"].to_numpy(dtype=np.float64)[window]
    close = bars["close"].to_numpy(dtype=np.float64)
    held = positions.astype(np.float64)
    before = np.concatenate([[0.0], held[:-1]])
    overnight = open_ / _previous(close, window) - 1.0
    intraday = close[window] / open_ - 1.0
    # Multiplying NaN by a zero position would spread it; the first day is always flat before.
    closing_leg = np.where(before == 0, 0.0, before * overnight)
    legs = (1.0 + closing_leg) * (1.0 + held * intraday) - 1.0
    gross = np.where(held == before, held * benchmark_returns(bars, window), legs)
    return np.asarray(gross - costs.daily(positions))


def segment_stats(returns: Floats, positions: Positions, benchmark: Floats) -> SegmentStats:
    def known(value: float) -> float | None:
        return None if math.isnan(value) else float(value)

    return SegmentStats(
        sharpe=known(metrics.sharpe(returns)),
        exposure=known(metrics.exposure(positions)),
        excess_sharpe=known(metrics.excess_sharpe(returns, positions, benchmark)),
        return_ann=known(metrics.annualised_return(returns)),
        vol_ann=known(metrics.annualised_volatility(returns)),
        skew=known(metrics.skewness(returns)),
        kurt=known(metrics.kurtosis(returns)),
        max_dd=known(metrics.max_drawdown(returns)),
        trades=count_trades(positions),
        turnover=known(metrics.turnover(positions)),
        n_obs=len(returns),
    )


def run_backtest(
    spec: StrategySpec, bars: pd.DataFrame, era: Era, costs: CostModel, kind: InstrumentKind
) -> BacktestResult:
    """Backtest ``spec`` over both windows of ``era``.

    ``bars`` should include the history before the era (see `era_positions`). Bars that
    give a return that is not a number make the result an ``error``, never a statistic.
    """
    held = era_positions(spec, bars, era, kind)
    if held.in_sample is None:
        return BacktestResult(status=held.status, direction_applied=held.direction_applied)
    all_positions, all_returns, stats = [], [], []
    with np.errstate(divide="ignore", invalid="ignore"):
        for positions, window in zip(
            (held.in_sample, held.oos), era_windows(bars, era), strict=True
        ):
            if positions is None:
                continue
            returns = strategy_returns(positions, bars, window, costs)
            benchmark = benchmark_returns(bars, window)
            if not (np.isfinite(returns).all() and np.isfinite(benchmark).all()):
                return BacktestResult(
                    status="error",
                    direction_applied=held.direction_applied,
                    error="a daily return is not finite",
                )
            all_positions.append(positions)
            all_returns.append(returns)
            stats.append(segment_stats(returns, positions, benchmark))
    return BacktestResult(
        status=held.status,
        direction_applied=held.direction_applied,
        returns=np.concatenate(all_returns).astype(np.float32),
        positions=np.concatenate(all_positions),
        is_stats=stats[0],
        oos_stats=stats[1] if len(stats) > 1 else None,
    )
