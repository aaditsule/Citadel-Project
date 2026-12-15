"""Minimum backtest length (M3.4: T-M8).

Source of the expected figures: Bailey, Borwein, López de Prado and Zhu (2014),
"Pseudo-Mathematics and Financial Charlatanism", Notices of the AMS 61(5), pages
461-463 (Theorem 2, Eq. (6), and the caption of Figure 2).
"""

from __future__ import annotations

import math

import pytest
from scipy.stats import norm

from alphaillusion.metrics import (
    EULER_GAMMA,
    expected_max_sharpe,
    min_btl,
    min_btl_upper_bound,
)

# ------------------------------------------------------------- T-M8: paper's figures


def test_tm8_five_years_allow_forty_five_trials() -> None:
    # Figure 2 caption, page 461, and page 463: "if only five years of data are
    # available, no more than forty-five independent model configurations should be
    # tried", for an expected maximum in-sample Sharpe ratio of 1.
    assert min_btl(45, 1.0) <= 5.0 < min_btl(46, 1.0)


def test_tm8_two_years_allow_seven_trials() -> None:
    # Figure 2 caption, page 461: "After trying only seven independent strategy
    # configurations, the expected maximum SR IS is 1 for a two-year long backtest".
    assert min_btl(7, 1.0) <= 2.0 < min_btl(8, 1.0)


# ------------------------------------------------------------------ hand calculation


def test_formula_by_hand() -> None:
    # Eq. (6), page 462, written out for N = 100 and a target of 1.5.
    z = (1 - EULER_GAMMA) * norm.ppf(1 - 1 / 100) + EULER_GAMMA * norm.ppf(1 - 1 / (100 * math.e))
    assert min_btl(100, 1.5) == pytest.approx((z / 1.5) ** 2)


def test_inverts_the_expected_maximum() -> None:
    # Eq. (5), page 462: over y years the expected maximum annualised Sharpe ratio is
    # y^(-1/2) times the unit-variance expected maximum.  At y = MinBTL it is the
    # target.
    for n, target in ((10, 1.0), (500, 0.8), (9000, 2.0), (123.4, 1.0)):
        years = min_btl(n, target)
        assert expected_max_sharpe(n, 1.0) / math.sqrt(years) == pytest.approx(target)


def test_scales_with_the_inverse_square_of_the_target() -> None:
    assert min_btl(200, 2.0) == pytest.approx(min_btl(200, 1.0) / 4)
    assert min_btl(200, 0.5) == pytest.approx(min_btl(200, 1.0) * 4)


def test_grows_with_the_number_of_trials() -> None:
    values = [min_btl(n, 1.0) for n in (1, 2, 7, 45, 100, 1000, 9000, 13962)]
    assert values == sorted(values)
    assert values[1] < values[-1]


# -------------------------------------------------------------------------- the bound


def test_upper_bound_by_hand() -> None:
    # Eq. (6): MinBTL < 2 ln(N) / target^2.
    assert min_btl_upper_bound(100, 1.0) == pytest.approx(2 * math.log(100))
    assert min_btl_upper_bound(math.e, 2.0) == pytest.approx(0.5)
    assert min_btl_upper_bound(1, 1.0) == 0.0


def test_value_is_below_the_bound() -> None:
    for n in (2, 7, 45, 100, 1000, 9000, 1e6, 57.3):
        for target in (0.5, 1.0, 2.5):
            assert min_btl(n, target) < min_btl_upper_bound(n, target)


# ------------------------------------------------------------------------ edge cases


def test_one_trial_needs_no_minimum() -> None:
    # One trial has an expected maximum of zero (D40), so any length will do.
    assert min_btl(1, 1.0) == 0.0
    assert min_btl(1.1, 1.0) == 0.0  # the floor of D40


def test_nan_propagates() -> None:
    assert math.isnan(min_btl(math.nan, 1.0))
    assert math.isnan(min_btl(10, math.nan))
    assert math.isnan(min_btl_upper_bound(math.nan, 1.0))


@pytest.mark.parametrize(("n", "target"), [(0.5, 1.0), (0, 1.0), (10, 0.0), (10, -1.0)])
def test_bad_arguments(n: float, target: float) -> None:
    with pytest.raises(ValueError, match=r"n_trials|target_sharpe"):
        min_btl(n, target)
    with pytest.raises(ValueError, match=r"n_trials|target_sharpe"):
        min_btl_upper_bound(n, target)
