"""SPA test with the stationary bootstrap (M3.5: T-M9).

Source of the procedure: Hansen (2005), "A Test for Superior Predictive Ability",
April 2005 version, Sections 2.1 and 3 (pages 6-8 and 16-19). The reference
implementation below is written from those pages with explicit loops and shares no
code with the module except the resample indices, which have their own tests.
"""

from __future__ import annotations

import math

import numpy as np
import pytest

from alphaillusion.metrics import SPAResult, spa_test, stationary_bootstrap_indices
from alphaillusion.metrics import spa as spa_module


def noise(rows: int, cols: int, seed: int) -> np.ndarray:  # type: ignore[type-arg]
    return np.random.default_rng(seed).standard_normal((rows, cols))


# ----------------------------------------------------------- brute-force reference


def reference_variance(series: np.ndarray, q: float) -> float:  # type: ignore[type-arg]
    """Page 18: w^2 = g_0 + 2 sum_{i=1}^{n-1} kappa(n, i) g_i."""
    n = len(series)
    mean = sum(series) / n
    total = 0.0
    for lag in range(n):
        g = sum((series[j] - mean) * (series[j + lag] - mean) for j in range(n - lag)) / n
        if lag == 0:
            total += g
        else:
            kappa = (n - lag) / n * (1 - q) ** lag + lag / n * (1 - q) ** (n - lag)
            total += 2 * kappa * g
    return total


def reference_spa(
    data: np.ndarray,  # type: ignore[type-arg]
    indices: np.ndarray,  # type: ignore[type-arg]
    q: float,
) -> tuple[float, float, float, float]:
    """Statistic and the lower, consistent and upper p-values (pages 8, 18 and 19)."""
    n, m = data.shape
    means = [sum(data[:, k]) / n for k in range(m)]
    omegas = [math.sqrt(reference_variance(data[:, k], q)) for k in range(m)]
    statistic = max(max(math.sqrt(n) * means[k] / omegas[k] for k in range(m)), 0.0)
    limit = math.sqrt(2 * math.log(math.log(n)))

    def g_lower(k: int) -> float:
        return max(0.0, means[k])

    def g_consistent(k: int) -> float:
        return means[k] if means[k] >= -math.sqrt(omegas[k] ** 2 / n) * limit else 0.0

    def g_upper(k: int) -> float:
        return means[k]

    p_values = []
    for g in (g_lower, g_consistent, g_upper):
        exceed = 0
        for row in indices:
            resampled = []
            for k in range(m):
                z_mean = sum(data[t, k] - g(k) for t in row) / n
                resampled.append(math.sqrt(n) * z_mean / omegas[k])
            if max(0.0, max(resampled)) > statistic:
                exceed += 1
        p_values.append(exceed / len(indices))
    return statistic, p_values[0], p_values[1], p_values[2]


# --------------------------------------------------------------- resample indices


def test_indices_shape_range_and_determinism() -> None:
    a = stationary_bootstrap_indices(50, 200, mean_block=5, seed=1)
    assert a.shape == (200, 50)
    assert a.min() >= 0
    assert a.max() <= 49
    assert np.array_equal(a, stationary_bootstrap_indices(50, 200, mean_block=5, seed=1))
    assert not np.array_equal(a, stationary_bootstrap_indices(50, 200, mean_block=5, seed=2))


def test_indices_follow_on_with_probability_one_minus_q() -> None:
    n, rows, block = 400, 500, 10.0
    idx = stationary_bootstrap_indices(n, rows, mean_block=block, seed=3)
    follows = (idx[:, 1:] == (idx[:, :-1] + 1) % n).mean()
    # A step continues the block with probability 1 - q, or by chance after a restart
    # (q / n).  Standard error over 199,500 steps is about 0.0007.
    expected = (1 - 1 / block) + (1 / block) / n
    assert follows == pytest.approx(expected, abs=0.004)


def test_indices_wrap_from_the_last_day_to_the_first() -> None:
    idx = stationary_bootstrap_indices(7, 300, mean_block=50, seed=4)
    after_last = idx[:, 1:][idx[:, :-1] == 6]
    # With a mean block of 50 nearly every step continues, so day 6 is followed by 0.
    assert after_last.size > 100
    assert (after_last == 0).mean() > 0.9


def test_indices_are_uniform_over_days() -> None:
    n, rows = 20, 2000
    idx = stationary_bootstrap_indices(n, rows, mean_block=4, seed=5)
    share = np.bincount(idx.ravel(), minlength=n) / idx.size
    assert share == pytest.approx(np.full(n, 1 / n), abs=0.006)


def test_mean_block_of_one_is_the_iid_bootstrap() -> None:
    n = 300
    idx = stationary_bootstrap_indices(n, 400, mean_block=1, seed=6)
    follows = (idx[:, 1:] == (idx[:, :-1] + 1) % n).mean()
    assert follows == pytest.approx(1 / n, abs=0.002)


# ----------------------------------------------------------------- variance of mean


@pytest.mark.parametrize("q", [1.0, 0.5, 0.1, 0.02])
def test_variance_estimator_against_explicit_sums(q: float) -> None:
    data = noise(37, 5, seed=10)
    data[:, 2] = np.cumsum(data[:, 2]) * 0.3  # a strongly autocorrelated column
    centred = data - data.mean(axis=0)
    fast = spa_module._mean_variances(centred, q)
    slow = [reference_variance(data[:, k], q) for k in range(5)]
    assert fast == pytest.approx(slow, rel=1e-10)


def test_variance_with_iid_resampling_is_the_population_variance() -> None:
    # q = 1: kappa(n, i) = 0 for every lag, so w^2 = g_0 = sum of squares / n.
    series = np.array([[1.0], [2.0], [3.0], [6.0]])  # mean 3, squares 4 + 1 + 0 + 9
    centred = series - series.mean()
    assert spa_module._mean_variances(centred, 1.0) == pytest.approx([14 / 4])


def test_variance_is_the_variance_of_the_resampled_mean() -> None:
    # Page 18: w^2 is the bootstrap-population value of var(sqrt(n) * mean*).
    n, q = 60, 0.2
    series = np.cumsum(noise(n, 1, seed=11)[:, 0]) * 0.2
    idx = stationary_bootstrap_indices(n, 20000, mean_block=1 / q, seed=12)
    simulated = float(np.var(series[idx].mean(axis=1)) * n)
    exact = float(spa_module._mean_variances((series - series.mean())[:, None], q)[0])
    assert simulated == pytest.approx(exact, rel=0.05)


# ------------------------------------------------------------------------ statistic


def test_statistic_by_hand() -> None:
    # Two columns over four days, i.i.d. resampling (mean_block = 1), so w^2 is the
    # population variance.
    #   a = 1, 2, 3, 6    mean 3     w^2 = 14/4    t = 2 * 3 / sqrt(3.5)
    #   b = 1, -1, 1, -3  mean -0.5  w^2 = (2.25 + 0.25 + 2.25 + 6.25)/4 = 2.75
    #                                t = 2 * (-0.5) / sqrt(2.75)
    data = np.array([[1.0, 1.0], [2.0, -1.0], [3.0, 1.0], [6.0, -3.0]])
    result = spa_test(data, bootstrap=50, mean_block=1, seed=0)
    assert isinstance(result, SPAResult)
    assert result.t_statistics == pytest.approx([6 / math.sqrt(3.5), -1 / math.sqrt(2.75)])
    assert result.statistic == pytest.approx(6 / math.sqrt(3.5))
    assert result.best == 0
    assert (result.n_strategies, result.n_left_out, result.n_obs) == (2, 0, 4)


def test_statistic_is_zero_when_nothing_beats_the_benchmark() -> None:
    data = noise(100, 6, seed=20) - 0.5
    result = spa_test(data, bootstrap=200, mean_block=5, seed=1)
    assert result.statistic == 0.0
    assert np.all(result.t_statistics < 0)
    assert result.p_lower <= result.p_value <= result.p_upper


# ------------------------------------------------------- agreement with reference


@pytest.mark.parametrize(
    ("rows", "cols", "block", "shift"),
    [(30, 4, 1.0, 0.0), (40, 6, 5.0, 0.0), (25, 5, 3.0, 0.3), (60, 8, 10.0, -0.4)],
)
def test_matches_brute_force_reference(rows: int, cols: int, block: float, shift: float) -> None:
    data = noise(rows, cols, seed=rows + cols)
    data[:, 0] += shift
    data[:, 1] -= 1.5  # a clearly poor strategy, below the consistent test's threshold
    bootstrap = 120
    result = spa_test(data, bootstrap=bootstrap, mean_block=block, seed=99)
    indices = stationary_bootstrap_indices(rows, bootstrap, mean_block=block, seed=99)
    statistic, p_lower, p_consistent, p_upper = reference_spa(data, indices, 1 / block)
    assert result.statistic == pytest.approx(statistic)
    assert (result.p_lower, result.p_value, result.p_upper) == (p_lower, p_consistent, p_upper)


# ----------------------------------------------------------------------------- T-M9


def test_tm9_p_value_is_roughly_uniform_under_the_null() -> None:
    simulations, rows, cols = 300, 200, 20
    seeds = np.random.SeedSequence(20261216).spawn(simulations)
    p_values = np.array(
        [
            spa_test(
                np.random.default_rng(s).standard_normal((rows, cols)),
                bootstrap=300,
                mean_block=1,
                seed=i,
            ).p_value
            for i, s in enumerate(seeds)
        ]
    )
    # A uniform variable has mean 1/2 and standard deviation sqrt(1/12); the share
    # below a level a has standard error sqrt(a (1 - a) / simulations).  Four standard
    # errors each.
    assert p_values.mean() == pytest.approx(0.5, abs=4 * math.sqrt(1 / 12 / simulations))
    # (No test asserts that one noise dataset "is not rejected": by construction that
    # fails for about one dataset in twenty at the 5% level.)
    for level in (0.05, 0.1, 0.25, 0.5, 0.75):
        share = (p_values < level).mean()
        assert share == pytest.approx(level, abs=4 * math.sqrt(level * (1 - level) / simulations))


def test_tm9_planted_winner_is_rejected() -> None:
    data = noise(500, 50, seed=30)
    data[:, 17] += 0.3  # true mean of 0.3 standard deviations: t of about 6.7
    result = spa_test(data, bootstrap=1000, mean_block=5, seed=2)
    assert result.best == 17
    assert result.p_value < 0.01
    assert result.p_upper < 0.01


# ----------------------------------------------------------- properties of the test


def test_p_values_are_ordered() -> None:
    # Theorem 3: F_l <= F_c <= F_u, so p_lower <= p_consistent <= p_upper.
    for seed in range(12):
        data = noise(80, 15, seed=40 + seed) - 0.1 * (seed % 4)
        result = spa_test(data, bootstrap=200, mean_block=4, seed=seed)
        assert 0.0 <= result.p_lower <= result.p_value <= result.p_upper <= 1.0


def test_poor_strategies_do_not_move_the_consistent_p_value() -> None:
    # The point of the paper: clearly poor alternatives keep their negative mean under
    # the consistent null, so they never set the resampled maximum.  The resamples
    # depend only on the seed, so the consistent p-value is unchanged exactly, while
    # the upper (reality-check-style) p-value can only rise.
    data = noise(150, 10, seed=50)
    data[:, 3] += 0.15
    poor = noise(150, 40, seed=51) - 3.0
    alone = spa_test(data, bootstrap=400, mean_block=5, seed=7)
    padded = spa_test(np.hstack([data, poor]), bootstrap=400, mean_block=5, seed=7)
    assert padded.statistic == pytest.approx(alone.statistic)
    assert padded.p_value == alone.p_value
    assert padded.p_lower == alone.p_lower
    assert padded.p_upper >= alone.p_upper


def test_invariant_to_column_scale_and_order() -> None:
    data = noise(120, 9, seed=60)
    data[:, 4] += 0.2
    base = spa_test(data, bootstrap=300, mean_block=6, seed=3)
    scaled = spa_test(data * np.logspace(-6, 3, 9), bootstrap=300, mean_block=6, seed=3)
    order = [8, 2, 4, 0, 7, 1, 6, 3, 5]
    permuted = spa_test(data[:, order], bootstrap=300, mean_block=6, seed=3)
    for other in (scaled, permuted):
        assert other.statistic == pytest.approx(base.statistic)
        assert (other.p_lower, other.p_value, other.p_upper) == (
            base.p_lower,
            base.p_value,
            base.p_upper,
        )
    assert scaled.best == base.best == 4
    assert permuted.best == order.index(4)


def test_tiny_returns_do_not_underflow() -> None:
    data = noise(60, 5, seed=61)
    base = spa_test(data, bootstrap=100, mean_block=3, seed=1)
    tiny = spa_test(data * 1e-170, bootstrap=100, mean_block=3, seed=1)
    assert tiny.statistic == pytest.approx(base.statistic)
    assert tiny.p_value == base.p_value


def test_result_does_not_depend_on_chunking(monkeypatch: pytest.MonkeyPatch) -> None:
    data = noise(70, 11, seed=62)
    base = spa_test(data, bootstrap=130, mean_block=4, seed=5)
    monkeypatch.setattr(spa_module, "_CHUNK_ROWS", 7)
    monkeypatch.setattr(spa_module, "_CHUNK_COLUMNS", 3)
    small = spa_test(data, bootstrap=130, mean_block=4, seed=5)
    assert (small.p_lower, small.p_value, small.p_upper) == (
        base.p_lower,
        base.p_value,
        base.p_upper,
    )
    assert small.t_statistics == pytest.approx(base.t_statistics)


def test_deterministic_in_the_seed() -> None:
    data = noise(90, 12, seed=63)
    a = spa_test(data, bootstrap=250, mean_block=5, seed=11)
    b = spa_test(data, bootstrap=250, mean_block=5, seed=11)
    assert (a.p_lower, a.p_value, a.p_upper, a.statistic) == (
        b.p_lower,
        b.p_value,
        b.p_upper,
        b.statistic,
    )


def test_input_is_not_modified() -> None:
    data = noise(40, 4, seed=64)
    copy = data.copy()
    spa_test(data, bootstrap=50, mean_block=3, seed=0)
    assert np.array_equal(data, copy)


# ---------------------------------------------------------------- flat strategies


def test_flat_strategies_are_left_out_and_counted() -> None:
    data = noise(80, 5, seed=70)
    flat = np.zeros((80, 1))
    constant = np.full((80, 1), 0.01)
    padded = np.hstack([flat, data[:, :2], constant, data[:, 2:]])
    base = spa_test(data, bootstrap=150, mean_block=4, seed=9)
    result = spa_test(padded, bootstrap=150, mean_block=4, seed=9)
    assert (result.n_strategies, result.n_left_out) == (7, 2)
    assert math.isnan(result.t_statistics[0])
    assert math.isnan(result.t_statistics[3])
    assert np.delete(result.t_statistics, [0, 3]) == pytest.approx(base.t_statistics)
    assert (result.p_lower, result.p_value, result.p_upper) == (
        base.p_lower,
        base.p_value,
        base.p_upper,
    )
    assert result.best == [1, 2, 4, 5, 6][base.best]


def test_all_flat_is_undefined() -> None:
    result = spa_test(np.zeros((10, 3)), bootstrap=20, mean_block=2, seed=0)
    assert math.isnan(result.p_value)
    assert math.isnan(result.statistic)
    assert result.best == -1
    assert result.n_left_out == 3


# ------------------------------------------------------------------------ bad input


@pytest.mark.parametrize(
    "bad",
    [
        np.zeros(5),
        np.zeros((2, 3)),
        np.zeros((5, 0)),
        np.array([[1.0, 2.0], [np.nan, 1.0], [0.0, 3.0]]),
    ],
)
def test_bad_returns_are_refused(bad: np.ndarray) -> None:  # type: ignore[type-arg]
    with pytest.raises(ValueError, match="returns"):
        spa_test(bad, bootstrap=10, mean_block=2, seed=0)


@pytest.mark.parametrize("block", [0.5, 0.0, -1.0, math.inf, math.nan])
def test_bad_mean_block_is_refused(block: float) -> None:
    with pytest.raises(ValueError, match="mean_block"):
        spa_test(noise(10, 2, seed=0), bootstrap=10, mean_block=block, seed=0)
    with pytest.raises(ValueError, match="mean_block"):
        stationary_bootstrap_indices(10, 5, mean_block=block, seed=0)


def test_bad_bootstrap_count_is_refused() -> None:
    with pytest.raises(ValueError, match="bootstrap"):
        spa_test(noise(10, 2, seed=0), bootstrap=0, mean_block=2, seed=0)
