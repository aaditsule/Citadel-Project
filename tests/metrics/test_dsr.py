"""Expected maximum Sharpe, its bound, PSR and DSR (M3.2: T-M2, T-M3, T-M4, T-M12).

Expected values come from the source papers, cited by page of the copies read on
2026-12-15, or from hand calculation:

* DSR: Bailey and López de Prado (2014), "The Deflated Sharpe Ratio", SSRN 2460551,
  version of 31 July 2014.
* PSR: Bailey and López de Prado (2012), "The Sharpe Ratio Efficient Frontier",
  SSRN 1821643, version of July 2012.
* MinBTL paper: Bailey, Borwein, López de Prado and Zhu (2014), "Pseudo-Mathematics
  and Financial Charlatanism", Notices of the AMS 61(5).

The papers print three or four decimals, so the comparisons use half a unit of the
last printed digit unless a test says otherwise.
"""

from __future__ import annotations

import math

import numpy as np
import pytest
from scipy import integrate
from scipy.stats import norm

from alphaillusion.metrics import (
    EULER_GAMMA,
    dsr,
    dsr_from_returns,
    expected_max_sharpe,
    kurtosis,
    per_period_sharpe,
    psr,
    sharpe,
    skewness,
    sqrt_2lnN,
)

# ---------------------------------------------------------------- T-M2: DSR example

# DSR paper, "A numerical example", pages 9-10: annualised Sharpe 2.5 on five years of
# daily data with 250 observations a year; N = 100, V[{SR_n}] = 1/2 (annualised),
# T = 1250, skewness -3, kurtosis 10.
PAPER_SR = 2.5 / math.sqrt(250)
PAPER_STD = math.sqrt(1 / (2 * 250))


def test_tm2_dsr_paper_rejection_threshold() -> None:
    # Page 10: "SR_0 = sqrt(1/(2*250)) * (...) ~ 0.1132, non-annualized".
    assert expected_max_sharpe(100, PAPER_STD) == pytest.approx(0.1132, abs=5e-5)


def test_tm2_dsr_paper_worked_example() -> None:
    # Page 10: "DSR ~ Z[...] = 0.9004 < 0.95".
    value = dsr(PAPER_SR, n_trials=100, sharpe_std=PAPER_STD, n_obs=1250, skew=-3, kurt=10)
    assert value == pytest.approx(0.9004, abs=5e-5)


def test_tm2_dsr_paper_variants() -> None:
    # Page 10: "after running only N=46 independent trials ... DSR would have been
    # 0.9505", and with Normal returns (skewness 0, kurtosis 3) "DSR = 0.9505 after
    # N=88 independent trials".
    assert dsr(PAPER_SR, 46, PAPER_STD, 1250, -3, 10) == pytest.approx(0.9505, abs=5e-5)
    assert dsr(PAPER_SR, 88, PAPER_STD, 1250, 0, 3) == pytest.approx(0.9505, abs=5e-5)


def test_dsr_is_psr_at_the_expected_maximum() -> None:
    # DSR paper, Eq. (2), page 8.
    threshold = expected_max_sharpe(100, PAPER_STD)
    assert dsr(PAPER_SR, 100, PAPER_STD, 1250, -3, 10) == psr(PAPER_SR, threshold, 1250, -3, 10)


def test_dsr_falls_as_trials_or_their_spread_grow() -> None:
    values = [dsr(PAPER_SR, n, PAPER_STD, 1250, -3, 10) for n in (1, 2, 10, 100, 1000, 9000)]
    assert values == sorted(values, reverse=True)
    spreads = [dsr(PAPER_SR, 100, s, 1250, -3, 10) for s in (0.0, 0.02, 0.05, 0.1)]
    assert spreads == sorted(spreads, reverse=True)


def test_dsr_with_one_trial_is_psr_against_zero() -> None:
    assert dsr(0.1, 1, 0.05, 500, -1, 5) == psr(0.1, 0.0, 500, -1, 5)


def test_dsr_accepts_a_fractional_trial_count() -> None:
    # N_eff is not an integer; the value lies between its integer neighbours.
    low, mid, high = (dsr(PAPER_SR, n, PAPER_STD, 1250, -3, 10) for n in (57, 57.4, 58))
    assert high < mid < low


# ------------------------------------------------------------------------ T-M3: PSR


def test_psr_paper_example() -> None:
    # PSR paper, page 10: monthly track record of two years (n = 24), SR = 0.458.
    # "This yields a reassuring PSR(0) = 0.982" under Normality; with skewness -2.448
    # and kurtosis 10.164 "PSR(0) = 0.913"; "should we have 3 years instead of 2,
    # PSR(0) = 0.953".
    # The paper's inputs are themselves rounded to three decimals (the Sharpe ratio
    # 0.458 comes from its Figure 6), which moves the result by about 0.0002 either
    # way; the third case evaluates to 0.9535 on the printed inputs.  The tolerance
    # is therefore one unit of the last printed digit, not half.
    assert psr(0.458, 0.0, 24, 0.0, 3.0) == pytest.approx(0.982, abs=1e-3)
    assert psr(0.458, 0.0, 24, -2.448, 10.164) == pytest.approx(0.913, abs=1e-3)
    assert psr(0.458, 0.0, 36, -2.448, 10.164) == pytest.approx(0.953, abs=1e-3)


def test_psr_by_hand() -> None:
    # SR = 0.1, benchmark 0, n = 101, Normal returns:
    # z = 0.1 * sqrt(100) / sqrt(1 + 0.5 * 0.01) = 1 / sqrt(1.005).
    assert psr(0.1, 0.0, 101, 0.0, 3.0) == pytest.approx(norm.cdf(1 / math.sqrt(1.005)))
    # Skewness -2, kurtosis 9: 1 - (-2)(0.1) + (9 - 1)/4 * 0.01 = 1.22.
    assert psr(0.1, 0.0, 101, -2.0, 9.0) == pytest.approx(norm.cdf(1 / math.sqrt(1.22)))


@pytest.mark.parametrize("sr", [-0.3, 0.0, 0.07, 0.5])
def test_tm3_psr_is_half_at_the_benchmark(sr: float) -> None:
    assert psr(sr, sr, 250, -1.5, 8.0) == 0.5


def test_tm3_psr_increases_with_length() -> None:
    values = [psr(0.08, 0.02, n, -1.0, 6.0) for n in (10, 50, 250, 1250, 5000)]
    assert values == sorted(values)
    assert values[0] < values[-1]


def test_tm3_psr_decreases_with_negative_skew() -> None:
    values = [psr(0.08, 0.0, 500, skew, 6.0) for skew in (1.0, 0.0, -1.0, -2.0, -3.0)]
    assert values == sorted(values, reverse=True)
    assert values[0] > values[-1]


def test_psr_decreases_with_fatter_tails_and_below_benchmark_is_under_half() -> None:
    values = [psr(0.08, 0.0, 500, 0.0, kurt) for kurt in (3.0, 6.0, 12.0)]
    assert values == sorted(values, reverse=True)
    assert psr(0.01, 0.05, 500, 0.0, 3.0) < 0.5


def test_psr_undefined_cases_are_nan() -> None:
    assert math.isnan(psr(0.1, 0.0, 1, 0.0, 3.0))  # one observation
    assert math.isnan(psr(math.nan, 0.0, 100, 0.0, 3.0))  # undefined Sharpe
    assert math.isnan(psr(0.1, 0.0, 100, math.nan, 3.0))
    # 1 - 3 * 1 + (1 - 1)/4 * 1 = -2: the variance estimate is not positive.
    assert math.isnan(psr(1.0, 0.0, 100, 3.0, 1.0))
    assert math.isnan(dsr(math.nan, 10, 0.1, 100, 0.0, 3.0))


# ------------------------------------------------- T-M4: expected maximum and bound


def exact_expected_max(n: int) -> float:
    """E[max of n standard normals] from its definition, by numerical integration of
    x times the density of the maximum, n * phi(x) * Phi(x)^(n - 1)."""
    value, _ = integrate.quad(
        lambda x: x * n * norm.pdf(x) * norm.cdf(x) ** (n - 1), -12, 12, epsabs=1e-12
    )
    return float(value)


def test_expected_max_formula_by_hand() -> None:
    # DSR paper, Eq. (1), page 7, written out for N = 10 and unit standard deviation.
    by_hand = (1 - EULER_GAMMA) * norm.ppf(1 - 1 / 10) + EULER_GAMMA * norm.ppf(
        1 - 1 / (10 * math.e)
    )
    assert expected_max_sharpe(10, 1.0) == pytest.approx(by_hand)
    assert expected_max_sharpe(10, 0.25) == pytest.approx(0.25 * by_hand)


def test_expected_max_values_printed_in_the_minbtl_paper() -> None:
    # Page 462: with N = 10 "she is expected to find a strategy with a Sharpe ratio IS
    # of 1.57".  Page 463: N = 2^7 = 128 trials give "an expected maximum Sharpe ratio
    # above 2.6".
    assert expected_max_sharpe(10, 1.0) == pytest.approx(1.57, abs=5e-3)
    assert 2.6 < expected_max_sharpe(128, 1.0) < 2.7


def test_exact_reference_for_two_trials() -> None:
    # E[max of two standard normals] = 1/sqrt(pi), a textbook result.
    assert exact_expected_max(2) == pytest.approx(1 / math.sqrt(math.pi))


@pytest.mark.parametrize("n", [10, 100, 1000, 10000])
def test_tm4_expected_max_against_monte_carlo(n: int) -> None:
    draws = 4000
    rng = np.random.default_rng(np.random.SeedSequence([20261215, n]))
    maxima = np.array([rng.standard_normal(n).max() for _ in range(draws)])
    estimate = float(maxima.mean())
    standard_error = float(maxima.std(ddof=1)) / math.sqrt(draws)
    exact = exact_expected_max(n)
    # The simulation and the integral agree within sampling error.
    assert abs(estimate - exact) < 4 * standard_error
    # Eq. (1) is an approximation for large N.  Against the exact value it is 2.3%
    # high at N = 10 and 0.24% high at N = 10,000, so it matches the simulation within
    # sampling error plus that approximation error.
    formula = expected_max_sharpe(n, 1.0)
    assert exact < formula < 1.025 * exact
    assert abs(formula - estimate) < 4 * standard_error + 0.025 * exact
    # ... and stays below the bound.
    assert formula < sqrt_2lnN(n)


def test_tm4_approximation_error_shrinks_with_n() -> None:
    errors = [expected_max_sharpe(n, 1.0) / exact_expected_max(n) - 1 for n in (10, 100, 1000)]
    assert errors == sorted(errors, reverse=True)
    assert errors[-1] < 0.005


def test_bound_by_hand() -> None:
    assert sqrt_2lnN(1) == 0.0
    assert sqrt_2lnN(math.e**2) == pytest.approx(2.0)  # sqrt(2 * 2)
    assert sqrt_2lnN(100) == pytest.approx(math.sqrt(2 * math.log(100)))


def test_expected_max_below_bound_over_a_wide_range() -> None:
    for n in (2, 3, 7, 46, 88, 500, 9000, 13962, 1e6, 1234.5):
        assert expected_max_sharpe(n, 1.0) < sqrt_2lnN(n)


def test_expected_max_increases_with_trials() -> None:
    values = [expected_max_sharpe(n, 1.0) for n in (1, 1.5, 2, 5, 10, 100, 1000, 9000)]
    assert values == sorted(values)


def test_expected_max_edge_cases() -> None:
    assert expected_max_sharpe(1, 1.0) == 0.0  # one trial: its own mean, zero
    assert expected_max_sharpe(500, 0.0) == 0.0  # identical trial Sharpes
    # Just above one trial the large-N approximation turns negative (about -0.32 at
    # N = 1.1); the expected maximum of zero-mean trials cannot be, so it is floored.
    assert expected_max_sharpe(1.1, 1.0) == 0.0
    assert expected_max_sharpe(1.5, 1.0) > 0.0
    assert math.isnan(expected_max_sharpe(math.nan, 1.0))
    assert math.isnan(expected_max_sharpe(10, math.nan))


@pytest.mark.parametrize(("n", "std"), [(0.5, 1.0), (0, 1.0), (-3, 1.0), (10, -0.1)])
def test_expected_max_bad_arguments(n: float, std: float) -> None:
    with pytest.raises(ValueError, match=r"n_trials|sharpe_std"):
        expected_max_sharpe(n, std)


def test_bound_bad_argument() -> None:
    with pytest.raises(ValueError, match="n_trials"):
        sqrt_2lnN(0.9)


# ---------------------------------------------------------------------- T-M12: units


def daily_returns() -> np.ndarray:  # type: ignore[type-arg]
    rng = np.random.default_rng(7)
    return 0.001 + 0.01 * rng.standard_normal(1250)


def test_per_period_sharpe_undoes_annualisation() -> None:
    returns = daily_returns()
    annualised = sharpe(returns)
    per_period = float(returns.mean() / returns.std(ddof=1))
    assert per_period_sharpe(annualised) == pytest.approx(per_period)
    assert per_period_sharpe(2.5, periods=250) == pytest.approx(PAPER_SR)
    assert sharpe(returns, periods=1) == pytest.approx(per_period)


def test_wrapper_equals_dsr_on_the_series_own_statistics() -> None:
    returns = daily_returns()
    sr = per_period_sharpe(sharpe(returns))
    expected = dsr(sr, 100, 0.03, returns.size, skewness(returns), kurtosis(returns))
    assert dsr_from_returns(returns, sr=sr, n_trials=100, sharpe_std=0.03) == pytest.approx(
        expected
    )


def test_tm12_annualised_sharpe_is_caught_by_the_wrapper() -> None:
    returns = daily_returns()
    annualised = sharpe(returns)
    with pytest.raises(ValueError, match="annualised"):
        dsr_from_returns(returns, sr=annualised, n_trials=100, sharpe_std=0.03)


def test_tm12_the_mistake_would_otherwise_pass_silently() -> None:
    # Why the wrapper exists: fed an annualised Sharpe, plain `dsr` cannot tell and
    # reports near-certainty where the correct value is far lower.
    returns = daily_returns()
    annualised = sharpe(returns)
    args = (100, 0.03, returns.size, skewness(returns), kurtosis(returns))
    wrong = dsr(annualised, *args)
    right = dsr(per_period_sharpe(annualised), *args)
    assert wrong > 0.999
    assert right < wrong - 0.05


def test_wrapper_on_a_flat_series_is_nan() -> None:
    assert math.isnan(dsr_from_returns(np.zeros(100), sr=math.nan, n_trials=10, sharpe_std=0.1))


def test_wrapper_refuses_bad_series() -> None:
    with pytest.raises(ValueError, match="returns"):
        dsr_from_returns(np.zeros((5, 2)), sr=0.0, n_trials=10, sharpe_std=0.1)
