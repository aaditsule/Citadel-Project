"""Probability of backtest overfitting (PBO) by combinatorially symmetric
cross-validation (CSCV).

Source: Bailey, Borwein, López de Prado and Zhu (2017), "The probability of backtest
overfitting", Journal of Computational Finance 20(4); checked against the authors'
February 2015 revision: Algorithm 2.3 (procedure) and section 3.1 (PBO as the mass of
the logit distribution up to zero). Details the paper leaves open are fixed by D38.

Procedure, for a ``T x N`` matrix of daily returns (one column per strategy):

1. Cut the rows into ``S`` consecutive blocks of equal length. If ``T`` is not a
   multiple of ``S`` the earliest ``T mod S`` rows are dropped.
2. For every way of choosing ``S/2`` blocks as the in-sample set (the rest are the
   out-of-sample set), compute each strategy's Sharpe ratio on both sets.
3. Take the strategy with the highest in-sample Sharpe and find its rank among all
   ``N`` out-of-sample Sharpes (1 = worst). The relative rank is ``rank / (N + 1)``
   and the logit is ``ln(w / (1 - w))``.
4. PBO is the share of combinations whose logit is at most zero: how often the
   in-sample winner lands in the bottom half out of sample. A logit of exactly zero
   (the winner is the median strategy, possible only for odd ``N`` or with ties) counts.

Details (D38): a strategy with no variation on a set has Sharpe 0 there; tied
out-of-sample Sharpes share their average rank; a tie for in-sample best goes to the
lowest column index.

PBO is a probability and has no units. The Sharpe ratios inside are per-period; only
their order matters, so annualising would change nothing.
"""

from __future__ import annotations

import itertools
import math
from dataclasses import dataclass

import numpy as np
from numpy.typing import ArrayLike, NDArray

FloatArray = NDArray[np.float64]
IntArray = NDArray[np.intp]

# Upper bound on the elements of one temporary (combinations x strategies) array.
# 2e6 float64 values are 16 MB; about ten such arrays exist at once.
_CHUNK_ELEMENTS = 2_000_000


@dataclass(frozen=True, eq=False)
class PBOResult:
    pbo: float
    """Share of combinations with logit <= 0. A probability in [0, 1]."""
    logits: FloatArray
    """One logit per combination, in lexicographic order of the in-sample blocks."""
    is_best: IntArray
    """Column index of the in-sample best strategy, per combination."""
    n_strategies: int
    n_blocks: int
    block_length: int
    """Rows per block."""
    rows_dropped: int
    """Earliest rows discarded so that the blocks are equal."""

    @property
    def n_combinations(self) -> int:
        return int(self.logits.size)


@dataclass(frozen=True, eq=False)
class _BlockStats:
    """Per-block sufficient statistics, each ``S x N``, from which the Sharpe ratio of
    any union of blocks follows by a matrix product with a 0/1 membership matrix."""

    sums: FloatArray
    squares: FloatArray
    varying: FloatArray
    """1.0 where the strategy's return changes within the block, else 0.0."""
    code: FloatArray
    """For each strategy, a small integer naming the block's constant value: equal
    codes mean equal values. Meaningful only where ``varying`` is 0."""
    code_squares: FloatArray


def _dense_rank(values: FloatArray) -> FloatArray:
    """Per column, replace each value by the index of its distinct value (0, 1, ...)."""
    order = np.argsort(values, axis=0, kind="stable")
    ordered = np.take_along_axis(values, order, axis=0)
    steps = np.vstack([np.zeros((1, values.shape[1])), np.diff(ordered, axis=0) != 0])
    ranks = np.empty_like(values)
    np.put_along_axis(ranks, order, np.cumsum(steps, axis=0), axis=0)
    return ranks


def _block_stats(blocks: FloatArray, raw: FloatArray) -> _BlockStats:
    """``blocks`` is ``S x L x N``, centred per column; ``raw`` is the same uncentred."""
    low = raw.min(axis=1)
    code = _dense_rank(low)
    return _BlockStats(
        sums=blocks.sum(axis=1),
        squares=np.einsum("sln,sln->sn", blocks, blocks),
        varying=(raw.max(axis=1) != low).astype(np.float64),
        code=code,
        code_squares=code * code,
    )


def _sharpe_on_sets(
    member: FloatArray, stats: _BlockStats, centre: FloatArray, block_length: int
) -> FloatArray:
    """Per-period Sharpe of every strategy on each set of blocks; ``K x N``.

    ``member`` is ``K x S`` with 1.0 where the block belongs to the set. No row of the
    data is touched again. A strategy constant on a set gets 0 (D38).

    Constancy is decided exactly, not from the computed variance: a strategy is
    constant on a set when it varies in none of the set's blocks and those blocks all
    hold the same value. The second part uses the codes: for ``m`` blocks,
    ``m * sum(code^2) - sum(code)^2`` is zero only if the codes are all equal, and it
    is computed in small integers, so the test is exact.
    """
    blocks_per_set = round(float(member[0].sum()))
    n = blocks_per_set * block_length
    total = member @ stats.sums
    total_sq = member @ stats.squares
    code_sum = member @ stats.code
    constant = ((member @ stats.varying) == 0.0) & (
        blocks_per_set * (member @ stats.code_squares) - code_sum * code_sum == 0.0
    )

    variance = (total_sq - total * total / n) / (n - 1)
    mean = total / n + centre  # undo the centring; the variance is unaffected by it
    usable = ~constant & (variance > 0.0)
    out: FloatArray = np.zeros_like(mean)
    np.divide(
        mean, np.sqrt(variance, where=usable, out=np.ones_like(variance)), out=out, where=usable
    )
    return out


def pbo_cscv(returns: ArrayLike, blocks: int = 16) -> PBOResult:
    """PBO of a set of strategies by CSCV. See the module docstring for the procedure.

    ``returns`` is ``T x N``: one row per day, one column per strategy, simple returns
    including flat days. ``blocks`` is ``S``; it must be even. With ``S = 16`` there
    are 12,870 combinations.
    """
    matrix = np.asarray(returns, dtype=np.float64)
    if matrix.ndim != 2:
        raise ValueError(f"returns must be a T x N matrix, got shape {matrix.shape}")
    if not np.isfinite(matrix).all():
        raise ValueError("returns contains a non-finite value")
    if blocks < 2 or blocks % 2:
        raise ValueError("blocks must be an even number, at least 2")
    n_rows, n_strategies = matrix.shape
    if n_strategies < 2:
        raise ValueError("PBO needs at least two strategies")
    block_length = n_rows // blocks
    half = blocks // 2
    if half * block_length < 2:
        raise ValueError(
            f"{n_rows} rows are too few for {blocks} blocks: each half needs two observations"
        )

    rows_dropped = n_rows - block_length * blocks
    matrix = matrix[rows_dropped:]
    # Centring each column keeps the sum-of-squares arithmetic well conditioned.
    centre = matrix.mean(axis=0)
    shape = (blocks, block_length, n_strategies)
    stats = _block_stats((matrix - centre).reshape(shape), matrix.reshape(shape))

    combinations = np.array(list(itertools.combinations(range(blocks), half)), dtype=np.intp)
    n_combinations = combinations.shape[0]
    in_sample = np.zeros((n_combinations, blocks), dtype=np.float64)
    np.put_along_axis(in_sample, combinations, 1.0, axis=1)

    logits = np.empty(n_combinations, dtype=np.float64)
    is_best = np.empty(n_combinations, dtype=np.intp)

    def record(rows: IntArray, sharpe_is: FloatArray, sharpe_oos: FloatArray) -> None:
        best = sharpe_is.argmax(axis=1)  # the first of any tied columns
        chosen = np.take_along_axis(sharpe_oos, best[:, None], axis=1)
        below = (sharpe_oos < chosen).sum(axis=1)
        tied = (sharpe_oos == chosen).sum(axis=1)  # includes the chosen strategy itself
        rank = below + (tied + 1) / 2.0  # average rank, 1 = worst
        relative = rank / (n_strategies + 1)
        logits[rows] = np.log(relative / (1.0 - relative))
        is_best[rows] = best

    # In lexicographic order the complement of combination i is combination C - 1 - i,
    # so the two halves of combination i are the halves of its mirror with the roles
    # swapped. Each pair of Sharpe matrices therefore serves two combinations.
    half_count = n_combinations // 2
    chunk = max(1, _CHUNK_ELEMENTS // n_strategies)
    for start in range(0, half_count, chunk):
        rows = np.arange(start, min(start + chunk, half_count), dtype=np.intp)
        first = _sharpe_on_sets(in_sample[rows], stats, centre, block_length)
        second = _sharpe_on_sets(1.0 - in_sample[rows], stats, centre, block_length)
        record(rows, first, second)
        record(n_combinations - 1 - rows, second, first)

    return PBOResult(
        pbo=float(np.mean(logits <= 0.0)),
        logits=logits,
        is_best=is_best,
        n_strategies=n_strategies,
        n_blocks=blocks,
        block_length=block_length,
        rows_dropped=rows_dropped,
    )


def n_cscv_combinations(blocks: int) -> int:
    """Number of in-sample block sets: ``S choose S/2``."""
    return math.comb(blocks, blocks // 2)
