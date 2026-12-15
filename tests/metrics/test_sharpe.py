"""Sharpe, moments, drawdown, turnover, exposure, excess Sharpe (M3.1: T-M1).

Every expected value is a hand calculation, written out beside the test. Where the
exact value is irrational it is left as the closed-form expression the hand
calculation ends in, so no rounded constant is typed in.
"""

from __future__ import annotations

import math

import numpy as np
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st
from hypothesis.extra import numpy as hnp

from alphaillusion.metrics import (
    annualised_return,
    annualised_volatility,
    excess_sharpe,
    exposure,
    kurtosis,
    max_drawdown,
    sharpe,
    skewness,
    turnover,
)

# Five daily returns used for several hand calculations.
#   sum = 0.04, mean = 0.008
#   deviations: 0.002, -0.028, 0.022, -0.008, 0.012
#   squares (x 1e-6): 4, 784, 484, 64, 144          -> sum 1480
#   cubes   (x 1e-9): 8, -21952, 10648, -512, 1728  -> sum -10080
#   fourths (x 1e-12): 16, 614656, 234256, 4096, 20736 -> sum 873760
R = [0.01, -0.02, 0.03, 0.00, 0.02]
MEAN = 0.008
SAMPLE_VAR = 1480e-6 / 4  # 0.00037
M2 = 1480e-6 / 5
M3 = -10080e-9 / 5
M4 = 873760e-12 / 5


# --------------------------------------------------------------------------- T-M1


def test_sharpe_matches_hand_calculation() -> None:
    # 0.008 / sqrt(0.00037) * sqrt(252)
    assert sharpe(R) == pytest.approx(MEAN / math.sqrt(SAMPLE_VAR) * math.sqrt(252), rel=1e-12)
    # As a number, to guard the expression itself: 0.41590... x 15.8745... = 6.6022...
    assert sharpe(R) == pytest.approx(6.6022, abs=5e-5)


def test_annualisation_factor_is_applied_exactly_once() -> None:
    daily = sharpe(R, periods=1)
    assert daily == pytest.approx(MEAN / math.sqrt(SAMPLE_VAR), rel=1e-12)
    assert sharpe(R) == pytest.approx(daily * math.sqrt(252), rel=1e-12)
    assert sharpe(R) / daily == pytest.approx(math.sqrt(252), rel=1e-12)  # not 252
    assert sharpe(R, periods=12) == pytest.approx(daily * math.sqrt(12), rel=1e-12)


def test_sharpe_equals_annualised_return_over_annualised_volatility() -> None:
    assert annualised_return(R) == pytest.approx(MEAN * 252, rel=1e-12)  # 2.016
    assert annualised_volatility(R) == pytest.approx(math.sqrt(SAMPLE_VAR * 252), rel=1e-12)
    assert sharpe(R) == pytest.approx(annualised_return(R) / annualised_volatility(R), rel=1e-12)


def test_sharpe_uses_the_sample_standard_deviation() -> None:
    # Two observations: mean 0.01, deviations +-0.01, sample variance 0.0002 / 1.
    assert sharpe([0.0, 0.02], periods=1) == pytest.approx(0.01 / math.sqrt(0.0002), rel=1e-12)


def test_sharpe_includes_flat_days() -> None:
    # Padding with zero-return days changes both mean and deviation.
    assert sharpe([*R, 0.0, 0.0, 0.0]) != pytest.approx(sharpe(R))


def test_sharpe_sign_and_scale() -> None:
    assert sharpe([-x for x in R]) == pytest.approx(-sharpe(R), rel=1e-12)
    assert sharpe([10 * x for x in R]) == pytest.approx(sharpe(R), rel=1e-12)  # scale-free


@pytest.mark.parametrize(
    "returns",
    [[], [0.01], [0.0, 0.0, 0.0], [0.01, 0.01, 0.01, 0.01], [0.1] * 7],
    ids=["empty", "one", "all-zero", "constant", "constant-0.1"],
)
def test_sharpe_is_nan_when_undefined(returns: list[float]) -> None:
    # SDD 6.6: zero variance is treated as null. [0.1] * 7 has a computed standard
    # deviation that is tiny but not zero; it must not become a huge Sharpe.
    assert math.isnan(sharpe(returns))


# ------------------------------------------------------------------------ moments


def test_skewness_and_kurtosis_match_hand_calculation() -> None:
    assert skewness(R) == pytest.approx(M3 / M2**1.5, rel=1e-12)
    assert kurtosis(R) == pytest.approx(M4 / M2**2, rel=1e-12)
    # As numbers: -2.016e-6 / 5.0926e-6 and 1.74752e-7 / 8.7616e-8.
    assert skewness(R) == pytest.approx(-0.39587, abs=5e-6)
    assert kurtosis(R) == pytest.approx(1.99452, abs=5e-6)


def test_moments_of_simple_series_are_exact() -> None:
    # [0, 0, 0, 1]: mean 1/4; m2 = 3/16, m3 = 3/32, m4 = 21/256.
    #   skew = (3/32) / (3/16)^1.5 = 2 / sqrt(3);  kurt = (21/256) / (9/256) = 7/3.
    assert skewness([0, 0, 0, 1]) == pytest.approx(2 / math.sqrt(3), rel=1e-12)
    assert kurtosis([0, 0, 0, 1]) == pytest.approx(7 / 3, rel=1e-12)
    # [-1, 1]: symmetric, m2 = m4 = 1.
    assert skewness([-1, 1]) == 0.0
    assert kurtosis([-1, 1]) == 1.0
    assert skewness([0, 0, 0, -1]) == pytest.approx(-2 / math.sqrt(3), rel=1e-12)


def test_kurtosis_is_raw_so_a_normal_sample_is_near_three() -> None:
    sample = np.random.default_rng(20261215).standard_normal(200_000)
    # Standard error of sample kurtosis is sqrt(24 / n) = 0.011; 0.06 is over five of them.
    assert kurtosis(sample) == pytest.approx(3.0, abs=0.06)
    assert skewness(sample) == pytest.approx(0.0, abs=0.03)  # se = sqrt(6 / n) = 0.0055


def test_moments_are_nan_without_variation() -> None:
    for returns in ([], [0.01], [0.02, 0.02, 0.02]):
        assert math.isnan(skewness(returns))
        assert math.isnan(kurtosis(returns))


# ----------------------------------------------------------------------- drawdown


def test_max_drawdown_matches_hand_calculation() -> None:
    # Equity: 1 -> 1.1 -> 0.88 -> 0.924 -> 0.8316 -> 1.08108.
    # Peak 1.1, trough 0.8316: 1 - 0.8 * 1.05 * 0.9 = 0.244.
    assert max_drawdown([0.10, -0.20, 0.05, -0.10, 0.30]) == pytest.approx(0.244, rel=1e-12)


def test_max_drawdown_counts_a_loss_on_the_first_day() -> None:
    assert max_drawdown([-0.10, 0.05]) == pytest.approx(0.10, rel=1e-12)


def test_max_drawdown_is_zero_when_equity_never_falls() -> None:
    assert max_drawdown([0.01, 0.0, 0.02]) == 0.0
    assert max_drawdown([0.0, 0.0]) == 0.0


def test_max_drawdown_takes_the_largest_of_several() -> None:
    # Falls of 10% then, from a new peak, 1 - 0.5 = 50%.
    assert max_drawdown([-0.10, 0.50, -0.50, 0.10]) == pytest.approx(0.50, rel=1e-12)


def test_max_drawdown_compounds() -> None:
    # Two 10% losses: 1 - 0.9 * 0.9 = 0.19, not 0.20.
    assert max_drawdown([-0.10, -0.10]) == pytest.approx(0.19, rel=1e-12)
    assert math.isnan(max_drawdown([]))


# ----------------------------------------------------------- turnover, exposure

POSITIONS = [0, 1, 1, 0, 0, -1, -1, 1]


def test_turnover_matches_hand_calculation() -> None:
    # Changes from flat: 0, 1, 0, 1, 0, 1, 0, 2 -> 5 over 8 days -> 5/8 * 252 = 157.5.
    assert turnover(POSITIONS) == 157.5
    assert turnover(POSITIONS, periods=1) == 0.625


def test_turnover_counts_an_opening_position_but_not_an_open_end() -> None:
    assert turnover([1, 1, 1, 1], periods=1) == 0.25  # one entry, never closed
    assert turnover([0, 0, 0, 0]) == 0.0
    assert turnover([1, -1], periods=1) == 1.5  # entry 1, flip 2, over 2 days


def test_ten_round_trips_a_year_give_turnover_twenty() -> None:
    year = np.zeros(252)
    for trip in range(10):
        year[20 * trip + 1 : 20 * trip + 6] = 1  # in for five days, then out
    assert turnover(year) == pytest.approx(20.0, rel=1e-12)


def test_exposure_is_the_mean_position() -> None:
    assert exposure(POSITIONS) == 0.125  # (1 + 1 - 1 - 1 + 1) / 8
    assert exposure([1, 1, 1]) == 1.0
    assert exposure([-1, 0]) == -0.5
    assert math.isnan(exposure([]))
    assert math.isnan(turnover([]))


# ------------------------------------------------------------------ excess Sharpe


def test_excess_sharpe_matches_hand_calculation() -> None:
    # Long for two days, then flat. exposure = 0.5.
    #   b = 0.01, -0.02, 0.03, 0.01;  r = position * b = 0.01, -0.02, 0, 0
    #   e = r - 0.5 b = 0.005, -0.01, -0.015, -0.005;  mean = -0.00625
    #   deviations: 0.01125, -0.00375, -0.00875, 0.00125
    #   squares (x 1e-6): 126.5625, 14.0625, 76.5625, 1.5625 -> sum 218.75; / 3
    positions = [1, 1, 0, 0]
    benchmark = [0.01, -0.02, 0.03, 0.01]
    returns = [0.01, -0.02, 0.0, 0.0]
    expected = -0.00625 / math.sqrt(218.75e-6 / 3) * math.sqrt(252)
    assert excess_sharpe(returns, positions, benchmark) == pytest.approx(expected, rel=1e-12)
    assert excess_sharpe(returns, positions, benchmark, periods=1) == pytest.approx(
        expected / math.sqrt(252), rel=1e-12
    )


def test_buy_and_hold_has_no_excess_return() -> None:
    # Fully long every day with no costs: e = b - 1 * b = 0, so the ratio is undefined.
    benchmark = [0.01, -0.02, 0.03, 0.01]
    assert math.isnan(excess_sharpe(benchmark, [1, 1, 1, 1], benchmark))


def test_excess_sharpe_is_nan_wherever_sharpe_is() -> None:
    # A strategy that never trades has a null Sharpe; its excess Sharpe is null too,
    # even though the benchmark varies.
    benchmark = [0.01, -0.02, 0.03, 0.01]
    assert math.isnan(excess_sharpe([0.0] * 4, [0, 0, 0, 0], benchmark))


def test_excess_sharpe_differs_from_raw_sharpe_in_a_rising_market() -> None:
    # Half-invested in a market that only rises: raw Sharpe is positive, but holding
    # the same average position would have done exactly as well on average.
    benchmark = [0.01, 0.02, 0.01, 0.02]
    positions = [1, 0, 1, 0]
    returns = [0.01, 0.0, 0.01, 0.0]
    assert sharpe(returns) > 0
    # e = r - 0.5 b = 0.005, -0.01, 0.005, -0.01 -> mean -0.0025 < 0
    assert excess_sharpe(returns, positions, benchmark) < 0


def test_excess_sharpe_rejects_mismatched_lengths() -> None:
    with pytest.raises(ValueError, match="differ in length"):
        excess_sharpe([0.01, 0.02], [1, 1, 1], [0.01, 0.02])


def test_values_too_small_for_their_variance_do_not_raise() -> None:
    # Found by the property test below: a series that is not constant, but whose
    # variance underflows to exactly zero, used to divide by zero.
    assert math.isnan(sharpe([2.2e-309, 0.0]))
    # Squares of values near 1e-160 are subnormal and carry few digits, so the ratio
    # is only approximate there. Such returns never occur; it must simply not fail.
    assert sharpe([1.9e-160, 0.0]) == pytest.approx(math.sqrt(126), rel=1e-3)
    for tiny in ([2.2e-309, 0.0], [1.9e-160, 0.0]):
        # The moments do not depend on scale: [x, 0] is symmetric with kurtosis 1.
        assert skewness(tiny) == pytest.approx(0.0, abs=1e-9)
        assert kurtosis(tiny) == pytest.approx(1.0, rel=1e-9)
    assert skewness([0, 0, 0, 1e-200]) == pytest.approx(2 / math.sqrt(3), rel=1e-12)
    assert kurtosis([0, 0, 0, 1e-200]) == pytest.approx(7 / 3, rel=1e-12)


def test_small_but_representable_variation_is_measured() -> None:
    # mean = 2e-9 / 3; deviations (x 1e-9): 1/3, -5/3, 4/3; sample variance = sum / 2.
    expected = (2e-9 / 3) / math.sqrt(((1 / 3) ** 2 + (5 / 3) ** 2 + (4 / 3) ** 2) / 2 * 1e-18)
    assert sharpe([1e-9, -1e-9, 2e-9], periods=1) == pytest.approx(expected, rel=1e-9)


# ------------------------------------------------------------------ input checks


@pytest.mark.parametrize(
    "function", [sharpe, annualised_return, annualised_volatility, skewness, kurtosis, max_drawdown]
)
def test_non_finite_and_two_dimensional_inputs_are_rejected(function) -> None:  # type: ignore[no-untyped-def]
    with pytest.raises(ValueError, match="non-finite"):
        function([0.01, math.nan, 0.02])
    with pytest.raises(ValueError, match="non-finite"):
        function([0.01, math.inf])
    with pytest.raises(ValueError, match="one-dimensional"):
        function([[0.01, 0.02], [0.03, 0.04]])


def test_inputs_are_not_modified() -> None:
    returns = np.array(R)
    positions = np.array(POSITIONS, dtype=float)
    for function in (sharpe, skewness, kurtosis, max_drawdown, annualised_return):
        function(returns)
    turnover(positions)
    assert returns.tolist() == R
    assert positions.tolist() == POSITIONS


# --------------------------------------------------------------------- properties

_returns = hnp.arrays(
    np.float64,
    st.integers(2, 60),
    # Realistic magnitudes: anything below a billionth is rounded to a flat day.
    elements=st.floats(-0.2, 0.2, allow_nan=False, allow_infinity=False).map(
        lambda x: 0.0 if abs(x) < 1e-9 else x
    ),
)


@settings(max_examples=200, deadline=None)
@given(_returns)
def test_properties_of_the_statistics(returns: np.ndarray) -> None:  # type: ignore[type-arg]
    drawdown = max_drawdown(returns)
    assert 0.0 <= drawdown < 1.0  # no return here reaches -100%
    value = sharpe(returns)
    if not math.isnan(value):
        assert value == pytest.approx(
            annualised_return(returns) / annualised_volatility(returns), rel=1e-9
        )
        assert kurtosis(returns) >= 1.0 - 1e-9  # kurtosis >= skewness^2 + 1 >= 1
        assert kurtosis(returns) >= skewness(returns) ** 2 + 1 - 1e-6
