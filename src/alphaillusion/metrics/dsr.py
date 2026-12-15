"""Expected maximum Sharpe ratio, its upper bound, the probabilistic Sharpe ratio (PSR)
and the deflated Sharpe ratio (DSR).

Sources:

* Bailey and López de Prado (2012), "The Sharpe Ratio Efficient Frontier", Journal of
  Risk 15(2): PSR, Eq. (11).
* Bailey and López de Prado (2014), "The Deflated Sharpe Ratio: Correcting for
  Selection Bias, Backtest Overfitting and Non-Normality", Journal of Portfolio
  Management 40(5): expected maximum, Eq. (1); DSR, Eq. (2).
* Bailey, Borwein, López de Prado and Zhu (2014), "Pseudo-Mathematics and Financial
  Charlatanism", Notices of the AMS 61(5): the bound sqrt(2 ln N), after Proposition 1.

**Units.** Every Sharpe ratio taken or returned here is per period (non-annualised):
the mean return of one observation over its standard deviation, in the frequency of
the data, as both papers require. `sharpe()` returns an annualised value; divide it by
``sqrt(periods)`` (`per_period_sharpe`) first. The spread of the trials' Sharpe ratios
must be in the same per-period units. PSR and DSR are probabilities. Kurtosis is raw
(Normal = 3).

Undefined statistics are ``nan``; arguments that cannot be meant (fewer than one
trial, a negative spread) raise ``ValueError``.
"""

from __future__ import annotations

import math

import numpy as np
from numpy.typing import ArrayLike
from scipy.special import ndtr, ndtri

from alphaillusion.metrics.sharpe import TRADING_DAYS, kurtosis, sharpe, skewness

EULER_GAMMA = 0.5772156649015329
"""The Euler-Mascheroni constant."""

# Relative tolerance of the unit check in `dsr_from_returns`. Annualising multiplies a
# Sharpe ratio by about 16 for daily data, so any value near 1 separates the cases.
_UNIT_TOLERANCE = 1e-6


def _trials(n_trials: float) -> float:
    if n_trials < 1:
        raise ValueError(f"n_trials must be at least 1, got {n_trials}")
    return float(n_trials)


def per_period_sharpe(sharpe_annualised: float, periods: int = TRADING_DAYS) -> float:
    """Convert an annualised Sharpe ratio (or a spread of annualised Sharpe ratios) to
    per-period units by dividing by ``sqrt(periods)``.

    Source: the annualisation convention of Bailey et al. (2014), Eq. (2), inverted.
    Units: per period.
    """
    return sharpe_annualised / math.sqrt(periods)


def sqrt_2lnN(n_trials: float) -> float:
    """Upper bound ``sqrt(2 ln N)`` on the expected maximum of N independent standard
    Normal draws.

    Source: Bailey, Borwein, López de Prado and Zhu (2014), text after Proposition 1.
    Units: standard deviations of the trials' Sharpe ratios; multiply by that spread
    to get a Sharpe ratio. ``n_trials`` may be fractional and must be at least 1.
    """
    if math.isnan(n_trials):
        return math.nan
    return math.sqrt(2.0 * math.log(_trials(n_trials)))


def expected_max_sharpe(n_trials: float, sharpe_std: float) -> float:
    """Expected maximum Sharpe ratio among N independent trials whose true Sharpe
    ratio is zero:
    ``sharpe_std * ((1 - g) * Phi^-1(1 - 1/N) + g * Phi^-1(1 - 1/(N e)))``,
    with ``g`` the Euler-Mascheroni constant.

    Source: Bailey and López de Prado (2014), Eq. (1); derivation in Bailey et al.
    (2014), Proposition 1. Units: those of ``sharpe_std``, the standard deviation of
    the trials' estimated Sharpe ratios (per period when used for DSR).

    ``n_trials`` may be fractional (an effective number of trials) and must be at
    least 1. The formula is an approximation for large N: it is about 2% high at
    N = 10 and turns negative below N of about 1.28. The expected maximum of zero-mean
    trials is never negative, so the result is floored at zero, and one trial gives
    exactly zero.
    """
    if math.isnan(n_trials) or math.isnan(sharpe_std):
        return math.nan
    n = _trials(n_trials)
    if sharpe_std < 0:
        raise ValueError(f"sharpe_std must not be negative, got {sharpe_std}")
    if n == 1.0 or sharpe_std == 0.0:
        return 0.0
    standard = (1.0 - EULER_GAMMA) * float(ndtri(1.0 - 1.0 / n)) + EULER_GAMMA * float(
        ndtri(1.0 - 1.0 / (n * math.e))
    )
    return sharpe_std * max(standard, 0.0)


def psr(sr: float, sr_benchmark: float, n_obs: int, skew: float, kurt: float) -> float:
    """Probabilistic Sharpe ratio: the probability that the true Sharpe ratio exceeds
    ``sr_benchmark``,
    ``Phi((sr - sr_benchmark) * sqrt(n_obs - 1) / sqrt(1 - skew*sr + (kurt - 1)/4 * sr^2))``.

    Source: Bailey and López de Prado (2012), Eq. (11). Units: a probability. ``sr``
    and ``sr_benchmark`` are per period (non-annualised), ``n_obs`` is the number of
    return observations, ``kurt`` is raw kurtosis (Normal = 3).

    ``nan`` when there are fewer than two observations, when an input is ``nan``, or
    when the estimated variance of the Sharpe ratio (the expression under the root)
    is not positive.
    """
    if n_obs < 2 or any(math.isnan(x) for x in (sr, sr_benchmark, skew, kurt)):
        return math.nan
    variance = 1.0 - skew * sr + (kurt - 1.0) / 4.0 * sr * sr
    if not variance > 0.0:
        return math.nan
    if sr == sr_benchmark:
        return 0.5
    z = (sr - sr_benchmark) * math.sqrt(n_obs - 1.0) / math.sqrt(variance)
    return float(ndtr(z))


def dsr(
    sr: float, n_trials: float, sharpe_std: float, n_obs: int, skew: float, kurt: float
) -> float:
    """Deflated Sharpe ratio: PSR with the benchmark set to the expected maximum
    Sharpe ratio of ``n_trials`` skill-less trials, ``expected_max_sharpe(n_trials,
    sharpe_std)``.

    Source: Bailey and López de Prado (2014), Eq. (2). Units: a probability. ``sr``
    and ``sharpe_std`` are per period (non-annualised); ``sharpe_std`` is the standard
    deviation of the trials' estimated Sharpe ratios; ``n_trials`` is the number of
    independent trials and may be an effective number; ``kurt`` is raw kurtosis.
    A plain number carries no unit, so this function cannot detect an annualised
    ``sr``; `dsr_from_returns` can.
    """
    return psr(sr, expected_max_sharpe(n_trials, sharpe_std), n_obs, skew, kurt)


def dsr_from_returns(returns: ArrayLike, *, sr: float, n_trials: float, sharpe_std: float) -> float:
    """DSR of one strategy from its return series, with a check on units.

    Length, skewness and kurtosis are taken from ``returns``. ``sr`` is the per-period
    Sharpe ratio the caller holds for the series; it must equal the per-period Sharpe
    ratio of ``returns``. If it does not (typically because an annualised value was
    passed), ``ValueError`` is raised instead of returning a probability that looks
    plausible and is wrong.

    Source: Bailey and López de Prado (2014), Eq. (2). Units: a probability;
    ``sharpe_std`` per period. ``nan`` when the series has no variation.
    """
    own = sharpe(returns, periods=1)
    if math.isnan(own):
        return math.nan
    if math.isnan(sr) or not math.isclose(sr, own, rel_tol=_UNIT_TOLERANCE, abs_tol=1e-12):
        raise ValueError(
            f"sr = {sr!r} is not the per-period Sharpe ratio of returns ({own!r}); "
            "an annualised Sharpe ratio must be divided by sqrt(periods) first"
        )
    n_obs = int(np.asarray(returns).size)
    return dsr(own, n_trials, sharpe_std, n_obs, skewness(returns), kurtosis(returns))
