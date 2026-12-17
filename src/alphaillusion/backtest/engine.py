"""Daily returns and their statistics (docs/SDD.md sections 6.1, 6.6 to 6.8).

A day's return is made of two legs: from the previous close to the open with the
position of the day before, and from the open to the close with the position of the day.
Costs are charged on the day of the trade as a fraction of notional.
"""

from __future__ import annotations

import math
import os
from collections.abc import Sequence
from concurrent.futures import ProcessPoolExecutor
from itertools import pairwise
from multiprocessing import get_context
from typing import Literal

import numpy as np
import pandas as pd
from numpy.typing import NDArray
from pydantic import BaseModel, ConfigDict

from alphaillusion import metrics
from alphaillusion.backtest.costs import CostModel
from alphaillusion.backtest.market import Market, previous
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


def strategy_returns(
    positions: Positions, bars: pd.DataFrame | Market, window: slice, costs: CostModel
) -> Floats:
    """Net daily returns in ``window`` of ``positions``, which start from flat.

    A day held throughout earns the position times the close-to-close return, so a short
    position is kept at full notional from day to day. A day with a change earns the two
    legs, compounded if both are in the market (a flip).
    """
    market = Market.of(bars)
    open_, close = market.prices["open"][window], market.prices["close"]
    held = positions.astype(np.float64)
    before = np.concatenate([[0.0], held[:-1]])
    overnight = open_ / previous(close, window) - 1.0
    intraday = close[window] / open_ - 1.0
    # Multiplying NaN by a zero position would spread it; the first day is always flat before.
    closing_leg = np.where(before == 0, 0.0, before * overnight)
    legs = (1.0 + closing_leg) * (1.0 + held * intraday) - 1.0
    gross = np.where(held == before, held * market.benchmark(window), legs)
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
    spec: StrategySpec,
    bars: pd.DataFrame | Market,
    era: Era,
    costs: CostModel,
    kind: InstrumentKind,
) -> BacktestResult:
    """Backtest ``spec`` over both windows of ``era``.

    ``bars`` should include the history before the era (see `era_positions`). Bars that
    give a return that is not a number make the result an ``error``, never a statistic.
    """
    market = Market.of(bars)
    held = era_positions(spec, market, era, kind)
    if held.in_sample is None:
        return BacktestResult(status=held.status, direction_applied=held.direction_applied)
    all_positions, all_returns, stats = [], [], []
    with np.errstate(divide="ignore", invalid="ignore"):
        for positions, window in zip(
            (held.in_sample, held.oos), era_windows(market, era), strict=True
        ):
            if positions is None:
                continue
            returns = strategy_returns(positions, market, window, costs)
            benchmark = market.benchmark(window)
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


def _split(n: int, parts: int) -> list[slice]:
    """``n`` items in ``parts`` runs of neighbours whose lengths differ by at most one."""
    edges = [n * i // parts for i in range(parts + 1)]
    return [slice(a, b) for a, b in pairwise(edges)]


def run_many(
    specs: Sequence[StrategySpec],
    bars: pd.DataFrame,
    era: Era,
    costs: CostModel,
    kind: InstrumentKind,
    *,
    workers: int = 1,
) -> list[BacktestResult]:
    """`run_backtest` for every spec, in the order of ``specs``, with equal results.

    Indicators are computed once per definition. With ``workers`` above 1 the specs are
    divided over that many new processes (0: one per core), which take a few seconds to
    start; the script that calls it needs the ``if __name__ == "__main__"`` guard of
    `multiprocessing`. The number of workers does not change the results.
    """
    if workers < 0:
        raise ValueError("workers must not be negative")
    parts = min(workers or os.cpu_count() or 1, len(specs))
    if parts <= 1:
        market = Market(bars)
        return [run_backtest(spec, market, era, costs, kind) for spec in specs]
    # "spawn" on every system, so that a run on Linux behaves like one on Windows.
    with ProcessPoolExecutor(parts, mp_context=get_context("spawn")) as pool:
        jobs = [
            pool.submit(run_many, specs[part], bars, era, costs, kind)
            for part in _split(len(specs), parts)
        ]
        return [result for job in jobs for result in job.result()]
