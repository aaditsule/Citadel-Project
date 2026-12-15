"""Effective number of independent strategies, N_eff.

Two estimators, both read from the correlations between the columns of a ``T x N``
matrix of daily returns (in-sample rows, one column per strategy). Definitions are
D12 as refined by D39 in docs/DECISIONS.md; summary in docs/SDD.md section 7.

**Participation ratio (primary).** D12 defines ``N_eff = (sum l)^2 / sum l^2`` over the
eigenvalues ``l`` of the correlation matrix. Because ``sum l = N`` and ``sum l^2`` is
the sum of all squared correlations, this equals ``N^2 / (N + sum_{i != j} r_ij^2)``.
Computed from sample correlations it is biased low: for independent series
``E[r^2] = 1/(T - 1)``, so the value is near ``N / (1 + (N - 1)/(T - 1))`` however
large N is. D39 therefore replaces each off-diagonal ``r^2`` by its adjusted value
``1 - (1 - r^2)(T - 1)/(T - 2)`` (the adjusted R-squared of a one-regressor fit;
Ezekiel 1930), which has expectation zero for independent series and is 1 for
identical ones. Adjusted values may be negative; only their total is floored at zero,
so ``1 <= N_eff <= N``. The uncorrected value is returned beside it.

**Cluster count (robustness).** Average-linkage hierarchical clustering on the
distance ``1 - r``; clusters are merged while their average correlation is at least
the threshold (0.5 by default, D39). N_eff is the number of clusters. Unlike the
participation ratio this uses the sign of the correlation: a strategy and its mirror
image are two clusters.

Strategies whose return never changes (flat throughout) have no correlation with
anything; they are left out and counted (D39).

Units: all results are counts of strategies, not annualised, and do not depend on the
scale or mean of the returns.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np
from numpy.typing import ArrayLike, NDArray
from scipy.cluster.hierarchy import fcluster, linkage

FloatArray = NDArray[np.float64]

METHODS = ("participation_ratio", "clustering")
DEFAULT_CLUSTER_THRESHOLD = 0.5

# Upper bound on the elements of one temporary (strategies x strategies) slab.
_CHUNK_ELEMENTS = 4_000_000


@dataclass(frozen=True)
class NeffResult:
    n_eff: float
    """Participation ratio with the finite-sample correction (D39). ``nan`` when no
    strategy varies."""
    n_eff_raw: float
    """Participation ratio exactly as in D12, from sample correlations. Biased low
    when strategies are many relative to days."""
    n_strategies: int
    """Columns supplied, flat ones included."""
    n_flat: int
    """Columns left out because their return never changes."""
    n_rows: int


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


def _standardised(matrix: FloatArray) -> FloatArray:
    """Varying columns, centred and scaled to unit length, so that the product of two
    columns is their correlation. Flat columns are dropped; they are found on the data
    itself (range exactly zero), not from a computed variance."""
    varying = np.ptp(matrix, axis=0) != 0.0
    kept = matrix[:, varying]
    deviations = kept - kept.mean(axis=0)
    # Scale by the largest deviation first so squares of tiny values do not underflow.
    deviations /= np.abs(deviations).max(axis=0)
    deviations /= np.sqrt(np.einsum("tn,tn->n", deviations, deviations))
    return deviations


def _gram(z: FloatArray) -> FloatArray:
    """The smaller of ``z'z`` (the N x N correlation matrix) and ``zz'`` (T x T). Both
    have the same non-zero eigenvalues and the same sum of squared entries."""
    rows, n = z.shape
    gram: FloatArray = z @ z.T if rows < n else z.T @ z
    return gram


def participation_ratio(returns: ArrayLike) -> NeffResult:
    """Participation-ratio N_eff of a ``T x N`` return matrix, corrected and raw.

    Source: D12 (eigenvalue participation ratio) and D39 (adjusted-R-squared
    correction, flat strategies left out); see the module docstring. Units: a count
    of strategies between 1 and the number of varying columns. Raises ``ValueError``
    unless ``returns`` is a finite two-dimensional array with at least 3 rows and 1
    column.
    """
    matrix = _matrix(returns)
    rows, total = matrix.shape
    z = _standardised(matrix)
    n = z.shape[1]
    if n == 0:
        return NeffResult(math.nan, math.nan, total, total, rows)
    if n == 1:
        return NeffResult(1.0, 1.0, total, total - 1, rows)
    gram = _gram(z)
    # Sum of r^2 over ordered pairs i != j; the N diagonal entries are each 1.
    off_diagonal = min(max(float(np.einsum("ij,ij->", gram, gram)) - n, 0.0), n * (n - 1.0))
    raw = n * n / (n + off_diagonal)
    a = (rows - 1.0) / (rows - 2.0)
    adjusted = max(n * (n - 1.0) * (1.0 - a) + a * off_diagonal, 0.0)
    corrected = n * n / (n + adjusted)
    return NeffResult(corrected, raw, total, total - n, rows)


def correlation_eigenvalues(returns: ArrayLike) -> FloatArray:
    """Eigenvalues of the correlation matrix of the varying columns, largest first.

    At most ``min(N, T)`` are returned; any others are exactly zero. They sum to the
    number of varying columns, and ``(sum l)^2 / sum l^2`` is ``n_eff_raw`` (D12).
    Units: none. Same input rules as ``participation_ratio``.
    """
    z = _standardised(_matrix(returns))
    if z.shape[1] == 0:
        return np.empty(0, dtype=np.float64)
    eigenvalues: FloatArray = np.linalg.eigvalsh(_gram(z))[::-1]
    return np.clip(eigenvalues, 0.0, None)


def _condensed_distances(z: FloatArray) -> FloatArray:
    """``1 - r`` for every pair ``i < j`` in row-major order, built in slabs so the
    full square matrix is never held."""
    n = z.shape[1]
    out = np.empty(n * (n - 1) // 2, dtype=np.float64)
    step = max(1, _CHUNK_ELEMENTS // n)
    position = 0
    for start in range(0, n, step):
        slab = z[:, start : start + step].T @ z
        for offset in range(slab.shape[0]):
            row = slab[offset, start + offset + 1 :]
            out[position : position + row.size] = row
            position += row.size
    np.subtract(1.0, out, out=out)
    np.clip(out, 0.0, 2.0, out=out)
    return out


def cluster_count(returns: ArrayLike, threshold: float = DEFAULT_CLUSTER_THRESHOLD) -> int:
    """Number of clusters of correlated strategies in a ``T x N`` return matrix.

    Source: D12 (clustering as the robustness estimator) and D39 (method): average
    linkage (UPGMA; Sokal and Michener 1958) on the distance ``1 - r``, cut where the
    average correlation between merged clusters falls below ``threshold``. Flat
    columns are left out; the result is 0 when no column varies. Units: a count of
    strategies. Deterministic. Same input rules as ``participation_ratio``;
    ``threshold`` must lie strictly between 0 and 1.
    """
    if not 0.0 < threshold < 1.0:
        raise ValueError(f"threshold must be strictly between 0 and 1, got {threshold}")
    z = _standardised(_matrix(returns))
    n = int(z.shape[1])
    if n <= 1:
        return n
    tree = linkage(_condensed_distances(z), method="average")
    labels = fcluster(tree, t=1.0 - threshold, criterion="distance")
    count: int = np.unique(np.asarray(labels, dtype=np.intp)).size
    return count


def n_eff(
    returns: ArrayLike,
    method: str = "participation_ratio",
    cluster_threshold: float = DEFAULT_CLUSTER_THRESHOLD,
) -> float:
    """N_eff of a ``T x N`` return matrix by the named method.

    ``"participation_ratio"`` gives the corrected participation ratio (the primary
    estimator, D12 and D39); ``"clustering"`` gives the cluster count. Units: a count
    of strategies; ``nan`` when no strategy varies. ``cluster_threshold`` is used by
    the clustering method only.
    """
    if method == "participation_ratio":
        return participation_ratio(returns).n_eff
    if method == "clustering":
        count = cluster_count(returns, cluster_threshold)
        return float(count) if count else math.nan
    raise ValueError(f"method must be one of {METHODS}, got {method!r}")
