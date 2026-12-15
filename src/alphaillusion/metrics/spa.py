"""Test for superior predictive ability (SPA) with the stationary bootstrap.

Source: Hansen (2005), "A Test for Superior Predictive Ability", Journal of Business
and Economic Statistics 23(4); Sections 2.1 and 3 of the April 2005 version. The
bootstrap is that of Politis and Romano (1994), "The Stationary Bootstrap", JASA 89.

Here the benchmark is zero return (docs/SDD.md section 7), so the relative performance
of strategy ``k`` on day ``t`` is its return ``d[t, k]``. The null hypothesis is that
no strategy has a positive expected return: ``E[d_k] <= 0`` for every ``k``.

Procedure, for a ``T x N`` matrix (``n = T`` observations, ``q = 1 / mean_block``):

1. Variance of each mean (the paper's recommended estimator, page 18):
   ``w_k^2 = g_0 + 2 * sum_{i=1}^{n-1} kappa(n, i) * g_i`` with empirical
   autocovariances ``g_i`` and ``kappa(n, i) = (n-i)/n (1-q)^i + i/n (1-q)^(n-i)``.
2. Statistic: ``T_SPA = max(max_k sqrt(n) * mean_k / w_k, 0)``.
3. Resample days: each resample starts at a uniformly drawn day; each next day is,
   with probability ``q``, a new uniformly drawn day, and otherwise the day after the
   previous one (the day after the last is the first).
4. Recentre each resampled mean by ``g(mean_k)`` to impose the null, compute the
   statistic on the result, and report the share of resamples whose statistic
   exceeds ``T_SPA``. Three choices of ``g`` give three p-values:

   * consistent (the paper's SPA_c, the one to report): ``g(x) = x`` if
     ``sqrt(n) x / w_k >= -sqrt(2 ln ln n)``, else 0, so clearly poor strategies keep
     their negative mean and stop inflating the p-value;
   * lower (SPA_l): ``g(x) = max(x, 0)``;
   * upper (SPA_u): ``g(x) = x``, the least favourable configuration.

Strategies whose return never changes, or whose variance estimate is not positive,
violate the paper's Assumption 1 and cannot beat the benchmark; they are left out and
counted (D41).

Units: p-values are probabilities; the statistic and the per-strategy t-statistics are
in standard errors of the mean. Nothing is annualised, and the result does not depend
on the scale of any column.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np
from numpy.typing import ArrayLike, NDArray

FloatArray = NDArray[np.float64]
IntArray = NDArray[np.intp]

# Resamples handled at a time: bounds the (resamples x strategies) temporary.
_CHUNK_ROWS = 256
# Columns handled at a time when estimating variances.
_CHUNK_COLUMNS = 512


@dataclass(frozen=True, eq=False)
class SPAResult:
    p_value: float
    """Consistent p-value (SPA_c). ``nan`` when no strategy has usable variation."""
    p_lower: float
    """Lower bound (SPA_l)."""
    p_upper: float
    """Upper bound (SPA_u), the least-favourable-configuration test."""
    statistic: float
    """``T_SPA``: the largest t-statistic, or 0 if none is positive."""
    best: int
    """Column index of the largest t-statistic; -1 when no strategy is usable."""
    t_statistics: FloatArray
    """Per column, ``sqrt(n) * mean / w``; ``nan`` for columns left out."""
    n_strategies: int
    n_left_out: int
    """Columns with no variation or a non-positive variance estimate."""
    n_obs: int
    bootstrap: int
    mean_block: float


def _matrix(returns: ArrayLike) -> FloatArray:
    matrix = np.asarray(returns, dtype=np.float64)
    if matrix.ndim != 2:
        raise ValueError(f"returns must be a T x N matrix, got {matrix.ndim} dimension(s)")
    if matrix.shape[1] < 1:
        raise ValueError("returns must have at least one strategy column")
    if matrix.shape[0] < 3:
        raise ValueError(f"returns must have at least 3 rows, got {matrix.shape[0]}")
    if not np.isfinite(matrix).all():
        raise ValueError("returns must be finite (no nan or inf)")
    return matrix


def _restart_probability(mean_block: float) -> float:
    if not mean_block >= 1.0 or math.isinf(mean_block):
        raise ValueError(f"mean_block must be a finite number of at least 1, got {mean_block}")
    return 1.0 / mean_block


def _generators(seed: int) -> tuple[np.random.Generator, np.random.Generator]:
    """Separate streams for the restart decisions and the start days, so the resamples
    do not depend on how the work is chunked."""
    restart_seed, start_seed = np.random.SeedSequence(seed).spawn(2)
    return np.random.default_rng(restart_seed), np.random.default_rng(start_seed)


def _draw_indices(
    n_obs: int,
    rows: int,
    q: float,
    restart_rng: np.random.Generator,
    start_rng: np.random.Generator,
) -> IntArray:
    restart = restart_rng.random((rows, n_obs)) < q
    restart[:, 0] = True
    starts = np.minimum((start_rng.random((rows, n_obs)) * n_obs).astype(np.intp), n_obs - 1)
    position = np.arange(n_obs, dtype=np.intp)
    last_restart = np.maximum.accumulate(np.where(restart, position, 0), axis=1)
    base = np.take_along_axis(starts, last_restart, axis=1)
    indices: IntArray = (base + position - last_restart) % n_obs
    return indices


def stationary_bootstrap_indices(
    n_obs: int, bootstrap: int, mean_block: float, seed: int
) -> IntArray:
    """Row indices of ``bootstrap`` stationary-bootstrap resamples of ``n_obs``
    observations; shape ``bootstrap x n_obs``, values in ``0 .. n_obs - 1``.

    Source: Politis and Romano (1994); Hansen (2005), page 17. Block lengths are
    geometric with mean ``mean_block`` (restart probability ``1 / mean_block``) and
    blocks wrap from the last observation to the first. Deterministic in ``seed``.
    These are exactly the resamples `spa_test` uses for the same arguments.
    """
    if n_obs < 1 or bootstrap < 1:
        raise ValueError("n_obs and bootstrap must be at least 1")
    q = _restart_probability(mean_block)
    restart_rng, start_rng = _generators(seed)
    return _draw_indices(n_obs, bootstrap, q, restart_rng, start_rng)


def _kernel_weights(n_obs: int, q: float) -> FloatArray:
    """Weights on the autocovariances at lags ``0 .. n-1``: 1, then ``2 kappa(n, i)``."""
    lag = np.arange(n_obs, dtype=np.float64)
    kappa = (n_obs - lag) / n_obs * (1.0 - q) ** lag + lag / n_obs * (1.0 - q) ** (n_obs - lag)
    weights: FloatArray = 2.0 * kappa
    weights[0] = 1.0
    return weights


def _mean_variances(centred: FloatArray, q: float) -> FloatArray:
    """``w_k^2`` for each column of a centred ``n x N`` matrix (Hansen 2005, page 18).
    Autocovariances at every lag come from one Fourier transform per column."""
    n_obs, n = centred.shape
    weights = _kernel_weights(n_obs, q)
    size = 1 << (2 * n_obs - 1).bit_length()
    out = np.empty(n, dtype=np.float64)
    for start in range(0, n, _CHUNK_COLUMNS):
        block = centred[:, start : start + _CHUNK_COLUMNS]
        spectrum = np.fft.rfft(block, size, axis=0)
        autocovariance = np.fft.irfft(spectrum * np.conj(spectrum), size, axis=0)[:n_obs] / n_obs
        out[start : start + _CHUNK_COLUMNS] = weights @ autocovariance
    return out


def spa_test(returns: ArrayLike, bootstrap: int, mean_block: float, seed: int) -> SPAResult:
    """Hansen's test of the null that no strategy beats a zero benchmark.

    ``returns`` is ``T x N``, one column per strategy; ``bootstrap`` is the number of
    resamples; ``mean_block`` is the mean block length in observations (at least 1;
    1 gives the ordinary i.i.d. bootstrap); ``seed`` fixes the resamples.

    Source: Hansen (2005), Sections 2.1 and 3; see the module docstring for the
    procedure. Units: p-values are probabilities, the statistic is in standard errors;
    nothing is annualised. Small p-values reject the null. Raises ``ValueError`` unless
    ``returns`` is a finite two-dimensional array with at least 3 rows and 1 column.
    """
    matrix = _matrix(returns)
    if bootstrap < 1:
        raise ValueError(f"bootstrap must be at least 1, got {bootstrap}")
    q = _restart_probability(mean_block)
    n_obs, total = matrix.shape
    root_n = math.sqrt(n_obs)

    # The test is unchanged by rescaling a column, so each varying column is divided
    # by its largest deviation; squares of very small returns then cannot underflow.
    varying = np.ptp(matrix, axis=0) != 0.0
    kept = matrix[:, varying]
    means = kept.mean(axis=0)
    scale = np.abs(kept - means).max(axis=0) if kept.size else np.empty(0)
    kept = kept / scale
    means = kept.mean(axis=0)
    variances = _mean_variances(kept - means, q)
    usable = variances > 0.0
    kept, means, omega = kept[:, usable], means[usable], np.sqrt(variances[usable])
    columns = np.flatnonzero(varying)[usable]

    t_statistics = np.full(total, np.nan)
    n = columns.size
    if n == 0:
        nan = math.nan
        return SPAResult(
            nan, nan, nan, nan, -1, t_statistics, total, total, n_obs, bootstrap, mean_block
        )

    t = root_n * means / omega
    t_statistics[columns] = t
    statistic = max(float(t.max()), 0.0)
    best = int(columns[int(np.argmax(t))])

    threshold = math.sqrt(2.0 * math.log(math.log(n_obs)))
    offsets = (
        np.maximum(t, 0.0),  # lower
        np.where(t >= -threshold, t, 0.0),  # consistent
        t,  # upper
    )

    studentised = kept / (omega * root_n)  # resampled sums of this are sqrt(n) mean*/w
    restart_rng, start_rng = _generators(seed)
    exceed = [0, 0, 0]
    for first in range(0, bootstrap, _CHUNK_ROWS):
        rows = min(_CHUNK_ROWS, bootstrap - first)
        indices = _draw_indices(n_obs, rows, q, restart_rng, start_rng)
        indices += np.arange(rows, dtype=np.intp)[:, None] * n_obs
        counts = np.bincount(indices.ravel(), minlength=rows * n_obs).reshape(rows, n_obs)
        resampled = counts.astype(np.float64) @ studentised
        for which, offset in enumerate(offsets):
            values = np.maximum((resampled - offset).max(axis=1), 0.0)
            exceed[which] += int(np.count_nonzero(values > statistic))

    p_lower, p_consistent, p_upper = (count / bootstrap for count in exceed)
    return SPAResult(
        p_value=p_consistent,
        p_lower=p_lower,
        p_upper=p_upper,
        statistic=statistic,
        best=best,
        t_statistics=t_statistics,
        n_strategies=total,
        n_left_out=total - n,
        n_obs=n_obs,
        bootstrap=bootstrap,
        mean_block=mean_block,
    )
