"""Effective number of independent strategies (M3.6: T-M10)."""

from __future__ import annotations

import math

import numpy as np
import pytest

from alphaillusion.metrics import (
    NeffResult,
    cluster_count,
    correlation_eigenvalues,
    n_eff,
    participation_ratio,
)

# Three hand-made columns over five days.
#   x = 1, 2, 3, 4, 5      deviations -2, -1, 0, 1, 2     sum of squares 10
#   y = 1, 3, 2, 5, 4      deviations -2, 0, -1, 2, 1     sum of squares 10
#   z = 2, -1, -2, -1, 2   deviations  2, -1, -2, -1, 2   sum of squares 14
#   x.y = 4 + 0 + 0 + 2 + 2 = 8     r_xy = 8 / 10 = 0.8        r^2 = 16/25
#   x.z = -4 + 1 + 0 - 1 + 4 = 0    r_xz = 0                   r^2 = 0
#   y.z = -4 + 0 + 2 - 2 + 2 = -2   r_yz = -2 / sqrt(140)      r^2 = 1/35
X = [1.0, 2.0, 3.0, 4.0, 5.0]
Y = [1.0, 3.0, 2.0, 5.0, 4.0]
Z = [2.0, -1.0, -2.0, -1.0, 2.0]


def columns(*series: list[float]) -> np.ndarray:  # type: ignore[type-arg]
    return np.array(series, dtype=np.float64).T


def noise(rows: int, cols: int, seed: int) -> np.ndarray:  # type: ignore[type-arg]
    return np.random.default_rng(seed).standard_normal((rows, cols))


def blocks_of_copies(rows: int, sizes: list[int], seed: int) -> np.ndarray:  # type: ignore[type-arg]
    """One independent base series per block; every member of a block is the base
    series under its own positive scale and shift, so within-block correlation is 1."""
    base = noise(rows, len(sizes), seed)
    out = []
    for b, size in enumerate(sizes):
        for m in range(size):
            out.append(base[:, b] * (1.0 + m) + 0.01 * m)
    return np.array(out).T


# ------------------------------------------------------------------ hand calculations


def test_two_columns_by_hand() -> None:
    result = participation_ratio(columns(X, Y))
    assert isinstance(result, NeffResult)
    # Raw (D12): N^2 / sum of all squared correlations = 4 / (1 + 1 + 2 * 0.64).
    assert result.n_eff_raw == pytest.approx(4 / 3.28)
    # Corrected (D39): T = 5, so a = (T - 1)/(T - 2) = 4/3 and the pair's squared
    # correlation becomes 1 - (1 - 0.64) * 4/3 = 0.52.  N_eff = 4 / (2 + 2 * 0.52).
    assert result.n_eff == pytest.approx(4 / 3.04)
    assert (result.n_strategies, result.n_flat, result.n_rows) == (2, 0, 5)


def test_three_columns_by_hand() -> None:
    result = participation_ratio(columns(X, Y, Z))
    # Raw: 9 / (3 + 2 * (16/25 + 0 + 1/35)).
    assert result.n_eff_raw == pytest.approx(9 / (3 + 2 * (16 / 25 + 1 / 35)))
    # Corrected: the three adjusted values are 0.52, 1 - 4/3 = -1/3 and
    # 1 - (34/35)(4/3) = -31/105.  Their sum is negative (about -0.109), so the
    # off-diagonal total is set to zero and N_eff is N.
    assert 0.52 - 1 / 3 - 31 / 105 < 0
    assert result.n_eff == pytest.approx(3.0)


def test_raw_value_is_the_eigenvalue_formula_of_d12() -> None:
    data = noise(40, 7, seed=1)
    data[:, 3] = data[:, 0] + 0.5 * data[:, 1]
    eigenvalues = correlation_eigenvalues(data)
    assert eigenvalues.shape == (7,)
    assert np.all(np.diff(eigenvalues) <= 0)  # largest first
    assert eigenvalues.sum() == pytest.approx(7.0)  # trace of a correlation matrix
    expected = eigenvalues.sum() ** 2 / (eigenvalues**2).sum()
    assert participation_ratio(data).n_eff_raw == pytest.approx(expected)


def test_eigenvalues_against_numpy_correlation_matrix() -> None:
    data = noise(30, 6, seed=2)
    reference = np.sort(np.linalg.eigvalsh(np.corrcoef(data, rowvar=False)))[::-1]
    assert correlation_eigenvalues(data) == pytest.approx(reference)


def test_eigenvalues_when_strategies_outnumber_days() -> None:
    data = noise(8, 20, seed=3)
    eigenvalues = correlation_eigenvalues(data)
    assert eigenvalues.shape == (8,)  # the other twelve are zero
    reference = np.sort(np.linalg.eigvalsh(np.corrcoef(data, rowvar=False)))[::-1]
    assert eigenvalues == pytest.approx(reference[:8], abs=1e-9)
    assert reference[8:] == pytest.approx(0.0, abs=1e-9)


def test_clusters_by_hand() -> None:
    data = columns(X, Y, Z)
    # r_xy = 0.8 joins x and y at any threshold up to 0.8; z stays apart.
    assert cluster_count(data, threshold=0.5) == 2
    assert cluster_count(data, threshold=0.9) == 3


def test_clustering_uses_average_linkage() -> None:
    # Orthonormal, zero-mean directions over four days.
    e1 = np.array([1.0, -1.0, 0.0, 0.0]) / math.sqrt(2)
    e2 = np.array([1.0, 1.0, -2.0, 0.0]) / math.sqrt(6)
    e3 = np.array([1.0, 1.0, 1.0, -3.0]) / math.sqrt(12)
    a = e1
    b = 0.8 * e1 + 0.6 * e2  # r_ab = 0.8
    # r_ac = 0.45, r_bc = 0.8 * 0.45 + 0.6 * 0.65 = 0.75.  a and b join first; c then
    # joins at the average (0.45 + 0.75) / 2 = 0.6 >= 0.5.  Complete linkage would use
    # 0.45 and keep c apart.
    c = 0.45 * e1 + 0.65 * e2 + math.sqrt(1 - 0.45**2 - 0.65**2) * e3
    assert cluster_count(np.array([a, b, c]).T, threshold=0.5) == 1
    # r_ad = 0, r_bd = 0.6: the average is 0.3 < 0.5.  Single linkage would use 0.6
    # and join d.
    d = e2
    assert cluster_count(np.array([a, b, d]).T, threshold=0.5) == 2


# ----------------------------------------------------------------------------- T-M10


def test_tm10_independent_series_give_n() -> None:
    data = noise(1500, 200, seed=10)
    result = participation_ratio(data)
    assert result.n_eff == pytest.approx(200, rel=0.02)
    assert n_eff(data) == result.n_eff
    assert n_eff(data, method="clustering") == 200.0


def test_tm10_identical_series_give_one() -> None:
    data = blocks_of_copies(300, [25], seed=11)
    result = participation_ratio(data)
    assert result.n_eff == pytest.approx(1.0)
    assert result.n_eff_raw == pytest.approx(1.0)
    assert n_eff(data, method="clustering") == 1.0


@pytest.mark.parametrize("k", [2, 5, 12])
def test_tm10_k_blocks_of_identical_series_give_k(k: int) -> None:
    data = blocks_of_copies(1500, [6] * k, seed=12 + k)
    result = participation_ratio(data)
    assert result.n_eff == pytest.approx(k, rel=0.02)
    assert n_eff(data, method="clustering") == float(k)


def test_blocks_of_unequal_size() -> None:
    # The participation ratio weights blocks by size: N^2 / sum of squared sizes,
    # here 36 / (1 + 4 + 9).  The cluster count is the number of blocks.
    data = blocks_of_copies(1500, [1, 2, 3], seed=20)
    assert participation_ratio(data).n_eff == pytest.approx(36 / 14, rel=0.02)
    assert cluster_count(data) == 3


# ------------------------------------------------------------- the bias and its repair


def test_raw_is_biased_low_when_strategies_outnumber_days() -> None:
    rows, n = 250, 2000
    result = participation_ratio(noise(rows, n, seed=30))
    # For independent series E[r^2] = 1/(T - 1), so the raw value is close to
    # N / (1 + (N - 1)/(T - 1)): about 221 here, although all 2,000 are independent.
    assert result.n_eff_raw == pytest.approx(n / (1 + (n - 1) / (rows - 1)), rel=0.02)
    assert result.n_eff == pytest.approx(n, rel=0.05)


def test_corrected_never_exceeds_n_nor_falls_below_one() -> None:
    for seed in range(20):
        data = noise(6, 9, seed=100 + seed)
        result = participation_ratio(data)
        assert 1.0 <= result.n_eff <= 9.0
        assert 1.0 <= result.n_eff_raw <= 9.0


def test_invariant_to_scale_shift_sign_and_column_order() -> None:
    data = noise(60, 8, seed=40)
    data[:, 5] = data[:, 1] + 0.3 * data[:, 2]
    base = participation_ratio(data)
    changed = data * np.array([1, 250, 1e-6, 3, 1, 1, 7, 1]) + np.arange(8)
    changed[:, 4] *= -1  # a squared correlation ignores sign
    permuted = changed[:, [3, 0, 7, 1, 6, 2, 5, 4]]
    for other in (participation_ratio(changed), participation_ratio(permuted)):
        assert other.n_eff == pytest.approx(base.n_eff)
        assert other.n_eff_raw == pytest.approx(base.n_eff_raw)


def test_clustering_keeps_a_strategy_and_its_mirror_apart() -> None:
    series = noise(50, 1, seed=41)[:, 0]
    data = np.array([series, -series]).T
    assert cluster_count(data) == 2  # correlation -1
    assert participation_ratio(data).n_eff == pytest.approx(1.0)  # r^2 = 1


def test_tiny_values_do_not_underflow() -> None:
    data = columns(X, Y) * 1e-170
    assert participation_ratio(data).n_eff == pytest.approx(4 / 3.04)
    assert cluster_count(data) == 1


# -------------------------------------------------------------------- flat strategies


def test_flat_strategies_are_left_out_and_counted() -> None:
    flat = [0.0] * 5
    constant = [0.25] * 5
    result = participation_ratio(columns(flat, X, constant, Y, flat))
    assert (result.n_strategies, result.n_flat) == (5, 3)
    assert result.n_eff == pytest.approx(4 / 3.04)
    assert result.n_eff_raw == pytest.approx(4 / 3.28)
    assert cluster_count(columns(flat, X, constant, Z)) == 2
    assert correlation_eigenvalues(columns(flat, X, Y)) == pytest.approx([1.8, 0.2])


def test_single_varying_strategy() -> None:
    data = columns(X, [0.0] * 5)
    result = participation_ratio(data)
    assert (result.n_eff, result.n_eff_raw) == (1.0, 1.0)
    assert n_eff(data, method="clustering") == 1.0


def test_all_flat_is_undefined() -> None:
    data = np.zeros((5, 3))
    result = participation_ratio(data)
    assert math.isnan(result.n_eff)
    assert math.isnan(result.n_eff_raw)
    assert result.n_flat == 3
    assert cluster_count(data) == 0
    assert math.isnan(n_eff(data, method="clustering"))
    assert correlation_eigenvalues(data).size == 0


# ------------------------------------------------------------------------- bad input


@pytest.mark.parametrize(
    "bad",
    [
        np.zeros(5),
        np.zeros((2, 2, 2)),
        np.zeros((5, 0)),
        np.zeros((2, 3)),  # fewer than three rows
        np.array([[1.0, 2.0], [np.nan, 1.0], [0.0, 3.0]]),
        np.array([[1.0, 2.0], [np.inf, 1.0], [0.0, 3.0]]),
    ],
)
def test_bad_input_is_refused(bad: np.ndarray) -> None:  # type: ignore[type-arg]
    with pytest.raises(ValueError, match="returns"):
        participation_ratio(bad)
    with pytest.raises(ValueError, match="returns"):
        cluster_count(bad)
    with pytest.raises(ValueError, match="returns"):
        correlation_eigenvalues(bad)


def test_unknown_method_is_refused() -> None:
    with pytest.raises(ValueError, match="method"):
        n_eff(columns(X, Y), method="kmeans")


@pytest.mark.parametrize("threshold", [0.0, 1.0, -0.2, 1.5, math.nan])
def test_threshold_must_be_strictly_between_zero_and_one(threshold: float) -> None:
    with pytest.raises(ValueError, match="threshold"):
        cluster_count(columns(X, Y), threshold=threshold)


def test_input_is_not_modified() -> None:
    data = noise(20, 4, seed=50)
    copy = data.copy()
    participation_ratio(data)
    cluster_count(data)
    assert np.array_equal(data, copy)


def test_deterministic() -> None:
    data = noise(120, 30, seed=60)
    assert participation_ratio(data) == participation_ratio(data)
    assert cluster_count(data) == cluster_count(data)
