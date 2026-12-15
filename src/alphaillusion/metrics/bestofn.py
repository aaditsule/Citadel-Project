"""Best-of-N selection curve and cluster bootstrap.

Sources: `docs/SDD.md` section 7 for both procedures; decisions D21 (eligibility),
D29 (N cap, whole-cluster resampling) and D42 (details). The percentile interval is
the standard one of Efron and Tibshirani (1993), "An Introduction to the Bootstrap",
chapter 13; resampling whole clusters with replacement is the pairs cluster bootstrap
described by Cameron, Gelbach and Miller (2008), "Bootstrap-Based Improvements for
Inference with Clustered Errors", Review of Economics and Statistics 90(3).

Units: the curve reports Sharpe ratios in whatever units the trial log holds
(annualised there); nothing is rescaled. The bootstrap is unit-free.
"""

from __future__ import annotations

import itertools
import math
from collections.abc import Callable, Sequence
from dataclasses import dataclass

import numpy as np
import pandas as pd
from numpy.typing import NDArray

SELECTION_COLUMN = "is_sharpe"
ELIGIBLE_COLUMN = "eligible"
REPORTED_COLUMNS = ("is_sharpe", "oos_sharpe", "is_excess_sharpe", "oos_excess_sharpe")
_FLAT_AS_ZERO = ("oos_sharpe", "is_excess_sharpe", "oos_excess_sharpe")
_STATISTICS = (("median", 0.5), ("p05", 0.05), ("p95", 0.95))
NO_WINNER = -1

# Seed-sequence tags, so that the two procedures never share a random stream even
# when handed the same seed.
_STREAM_BEST_OF_N = 1
_STREAM_CLUSTER = 2


# ------------------------------------------------------------------- best-of-N


def _kept_grid(n_grid: Sequence[int], pool_size: int, max_n_fraction: float) -> list[int]:
    grid = [int(n) for n in n_grid]
    if any(n < 1 for n in grid) or any(b <= a for a, b in itertools.pairwise(grid)):
        raise ValueError(f"n_grid must hold positive, strictly increasing values, got {grid}")
    if not 0 < max_n_fraction <= 1:  # also false for nan
        raise ValueError(f"max_n_fraction must lie in (0, 1], got {max_n_fraction}")
    # The small allowance keeps N = 7 for a pool of 70 whatever the rounding of
    # 0.1 * 70; it is far below the spacing of any real cap.
    cap = max_n_fraction * pool_size + 1e-9
    return [n for n in grid if n <= cap]


def _checked_trials(trials: pd.DataFrame) -> tuple[NDArray[np.float64], NDArray[np.bool_]]:
    missing = [c for c in (*REPORTED_COLUMNS, ELIGIBLE_COLUMN) if c not in trials.columns]
    if missing:
        raise ValueError(f"trials is missing column(s): {', '.join(missing)}")
    if trials[ELIGIBLE_COLUMN].dtype != np.bool_:
        raise ValueError(
            f"column 'eligible' must be boolean, got dtype {trials[ELIGIBLE_COLUMN].dtype}"
        )
    eligible = trials[ELIGIBLE_COLUMN].to_numpy(dtype=np.bool_)
    is_sharpe = trials[SELECTION_COLUMN].to_numpy(dtype=np.float64)
    if not np.isfinite(is_sharpe[eligible]).all():
        raise ValueError("an eligible trial has no finite is_sharpe; it cannot be ranked")
    return is_sharpe, eligible


def _ranks(is_sharpe: NDArray[np.float64], eligible: NDArray[np.bool_]) -> NDArray[np.intp]:
    """Rank of each trial as a winner: 0 for the best eligible trial, ties to the
    earlier row, and the pool size for every ineligible trial."""
    pool_size = is_sharpe.size
    rows = np.flatnonzero(eligible)
    order = rows[np.argsort(-is_sharpe[rows], kind="stable")]
    ranks = np.full(pool_size, pool_size, dtype=np.intp)
    ranks[order] = np.arange(order.size, dtype=np.intp)
    return ranks


def _winner_rows(
    is_sharpe: NDArray[np.float64],
    eligible: NDArray[np.bool_],
    grid: list[int],
    draws: int,
    seed: int,
) -> NDArray[np.intp]:
    """Winner row for each draw (rows) and each N of ``grid`` (columns)."""
    if draws < 1:
        raise ValueError(f"draws must be at least 1, got {draws}")
    pool_size = is_sharpe.size
    winners = np.full((draws, len(grid)), NO_WINNER, dtype=np.intp)
    if not grid:
        return winners
    ranks = _ranks(is_sharpe, eligible)
    by_rank = np.argsort(ranks, kind="stable")
    at = np.asarray(grid, dtype=np.intp) - 1
    # One stream per draw, so a draw's subset does not depend on how many draws or
    # which N values are asked for.
    streams = np.random.SeedSequence([seed, _STREAM_BEST_OF_N]).spawn(draws)
    largest = grid[-1]
    for b, stream in enumerate(streams):
        # A full random ordering of the pool: its first N entries are a uniform
        # random subset of size N, for every N at once.
        ordering = np.random.default_rng(stream).permutation(pool_size)[:largest]
        best = np.minimum.accumulate(ranks[ordering])[at]
        found = best < pool_size
        winners[b, found] = by_rank[best[found]]
    return winners


def best_of_n_winners(
    trials: pd.DataFrame,
    n_grid: Sequence[int],
    draws: int,
    seed: int,
    max_n_fraction: float = 0.1,
) -> pd.DataFrame:
    """The winner of every subset behind `best_of_n_curve`.

    Returns one row per (N, draw) with columns ``n``, ``draw`` and ``winner``: the
    row position in ``trials`` of the eligible trial with the highest ``is_sharpe``
    in that subset, or -1 when the subset holds no eligible trial. Arguments and
    rules are those of `best_of_n_curve`.
    """
    is_sharpe, eligible = _checked_trials(trials)
    grid = _kept_grid(n_grid, len(trials), max_n_fraction)
    winners = _winner_rows(is_sharpe, eligible, grid, draws, seed)
    return pd.DataFrame(
        {
            "n": np.repeat(np.asarray(grid, dtype=np.int64), draws),
            "draw": np.tile(np.arange(draws, dtype=np.int64), len(grid)),
            "winner": winners.T.reshape(-1).astype(np.int64),
        }
    )


def best_of_n_curve(
    trials: pd.DataFrame,
    n_grid: Sequence[int],
    draws: int,
    seed: int,
    max_n_fraction: float = 0.1,
) -> pd.DataFrame:
    """Best-of-N curve: what the best-looking of N randomly chosen trials shows in
    sample and delivers out of sample.

    For each N of ``n_grid``, ``draws`` subsets of N trials are drawn from the pool
    without replacement. In each, the winner is the eligible trial with the highest
    ``is_sharpe`` (ineligible trials take a place in the subset but cannot win,
    D21). The winner's ``is_sharpe``, ``oos_sharpe``, ``is_excess_sharpe`` and
    ``oos_excess_sharpe`` are recorded, and the median and the 5th and 95th
    percentiles over the draws are returned.

    Source: `docs/SDD.md` section 7; D21, D29, D42. Units: those of the Sharpe
    columns of ``trials`` (annualised in the trial log).

    Rules:

    - N above ``max_n_fraction * len(trials)`` is dropped (D29); the pool is all of
      ``trials``, eligible or not.
    - A subset with no eligible trial has no winner; it is left out of the
      percentiles and counted in ``n_no_winner`` (D42).
    - A winner whose ``oos_sharpe`` is undefined (it never traded out of sample)
      counts as 0, and is counted in ``n_flat_oos``; the same holds for an undefined
      excess Sharpe (D42).
    - Equal ``is_sharpe``: the earlier row of ``trials`` wins.
    - Draw ``b`` uses one random ordering of the pool for every N, so its subsets
      are nested and its winner's ``is_sharpe`` never falls as N grows. Each subset
      on its own is still a uniform random subset of its size.
    - Percentiles use linear interpolation between order statistics.

    ``trials`` needs the four Sharpe columns and a boolean ``eligible`` column; its
    index is ignored. Returns one row per kept N with columns ``n``, ``draws``,
    ``n_no_winner``, ``n_flat_oos`` and ``<column>_median``, ``<column>_p05``,
    ``<column>_p95`` for each of the four Sharpe columns. Raises ``ValueError`` for
    a missing column, an eligible trial without a finite ``is_sharpe``, a grid that
    is not positive and strictly increasing, or ``max_n_fraction`` outside (0, 1].
    """
    is_sharpe, eligible = _checked_trials(trials)
    grid = _kept_grid(n_grid, len(trials), max_n_fraction)
    winners = _winner_rows(is_sharpe, eligible, grid, draws, seed)

    values: dict[str, NDArray[np.float64]] = {}
    for column in REPORTED_COLUMNS:
        column_values = trials[column].to_numpy(dtype=np.float64)
        if column in _FLAT_AS_ZERO:
            column_values = np.where(np.isnan(column_values), 0.0, column_values)
        values[column] = column_values
    oos_undefined = np.isnan(trials["oos_sharpe"].to_numpy(dtype=np.float64))

    n_no_winner: list[int] = []
    n_flat_oos: list[int] = []
    out: dict[str, list[float]] = {}
    names = [f"{column}_{name}" for column in REPORTED_COLUMNS for name, _ in _STATISTICS]
    for name in names:
        out[name] = []
    quantiles = [q for _, q in _STATISTICS]
    for j in range(len(grid)):
        rows = winners[:, j]
        rows = rows[rows != NO_WINNER]
        n_no_winner.append(int(draws - rows.size))
        n_flat_oos.append(int(oos_undefined[rows].sum()))
        for column in REPORTED_COLUMNS:
            if rows.size:
                points = np.quantile(values[column][rows], quantiles)
            else:
                points = np.full(len(quantiles), math.nan)
            for (name, _), point in zip(_STATISTICS, points, strict=True):
                out[f"{column}_{name}"].append(float(point))
    counts = {
        "n": list(grid),
        "draws": [draws] * len(grid),
        "n_no_winner": n_no_winner,
        "n_flat_oos": n_flat_oos,
    }
    frame = pd.DataFrame(counts | out)
    return frame.astype(
        {"n": np.int64, "draws": np.int64, "n_no_winner": np.int64, "n_flat_oos": np.int64}
        | dict.fromkeys(names, np.float64)
    )


# ------------------------------------------------------------- cluster bootstrap


@dataclass(frozen=True, eq=False)
class BootstrapResult:
    estimate: float
    """The statistic on the data as given."""
    low: float
    """Lower end of the percentile interval; ``nan`` if no draw was defined."""
    high: float
    """Upper end of the percentile interval."""
    level: float
    """Confidence level of the interval, e.g. 0.95."""
    draws: int
    n_clusters: int
    n_undefined: int
    """Draws on which the statistic was ``nan``; they are left out of the interval."""
    values: NDArray[np.float64]
    """The statistic on each draw, in draw order, ``nan`` where undefined."""


def cluster_bootstrap(
    df: pd.DataFrame,
    statistic: Callable[[pd.DataFrame], float],
    cluster: Sequence[str],
    draws: int,
    seed: int,
    level: float = 0.95,
) -> BootstrapResult:
    """Percentile confidence interval for ``statistic(df)`` from a bootstrap that
    resamples whole clusters.

    The clusters are the distinct value combinations of the ``cluster`` columns.
    Each draw picks as many clusters as the data has, with replacement and equal
    probability, and is made of every row of each picked cluster (a cluster picked
    twice appears twice), in the order picked. The interval runs from the
    ``(1 - level) / 2`` to the ``(1 + level) / 2`` quantile of the statistic over
    the draws, with linear interpolation.

    Source: `docs/SDD.md` section 7; D29, D42. Percentile interval: Efron and
    Tibshirani (1993), chapter 13. Units: those of ``statistic``.

    A draw on which the statistic is ``nan`` is left out of the interval and
    counted. Clusters are numbered in sorted key order, so the draws do not depend
    on the row order of ``df``; rows inside a cluster keep their order. ``statistic``
    is called once on ``df`` itself, then once per draw; each draw keeps the index
    labels of the rows it repeats. Raises ``ValueError`` for fewer than two clusters
    (no interval can be formed; such results are reported as point values, D29), a
    missing cluster column, a missing value in a cluster key, or ``level`` outside
    (0, 1).
    """
    keys = list(cluster)
    if not keys:
        raise ValueError("cluster must name at least one column")
    absent = [c for c in keys if c not in df.columns]
    if absent:
        raise ValueError(f"df is missing cluster column(s): {', '.join(absent)}")
    if draws < 1:
        raise ValueError(f"draws must be at least 1, got {draws}")
    if not 0 < level < 1:  # also false for nan
        raise ValueError(f"level must lie strictly between 0 and 1, got {level}")
    if bool(df[keys].isna().to_numpy().any()):
        raise ValueError("a cluster key has a missing value")

    codes = df.groupby(keys, sort=True).ngroup().to_numpy(dtype=np.intp)
    n_clusters = int(codes.max()) + 1 if codes.size else 0
    if n_clusters < 2:
        raise ValueError(f"need at least two clusters to resample, got {n_clusters}")
    order = np.argsort(codes, kind="stable")
    starts = np.searchsorted(codes[order], np.arange(n_clusters + 1))
    members = [order[starts[g] : starts[g + 1]] for g in range(n_clusters)]

    estimate = float(statistic(df))
    rng = np.random.default_rng(np.random.SeedSequence([seed, _STREAM_CLUSTER]))
    picks = rng.integers(0, n_clusters, size=(draws, n_clusters))
    values = np.empty(draws, dtype=np.float64)
    for b in range(draws):
        rows = np.concatenate([members[g] for g in picks[b]])
        values[b] = float(statistic(df.iloc[rows]))

    defined = values[~np.isnan(values)]
    if defined.size:
        low, high = (float(q) for q in np.quantile(defined, [(1 - level) / 2, (1 + level) / 2]))
    else:
        low = high = math.nan
    return BootstrapResult(
        estimate=estimate,
        low=low,
        high=high,
        level=float(level),
        draws=int(draws),
        n_clusters=n_clusters,
        n_undefined=int(values.size - defined.size),
        values=values,
    )
