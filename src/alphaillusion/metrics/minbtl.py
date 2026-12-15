"""Minimum backtest length (MinBTL).

Source: Bailey, Borwein, López de Prado and Zhu (2014), "Pseudo-Mathematics and
Financial Charlatanism: The Effects of Backtest Overfitting on Out-of-Sample
Performance", Notices of the AMS 61(5), Theorem 2 and Eq. (6).

Among N independent strategies with no skill, the best annualised in-sample Sharpe
ratio over a backtest of ``y`` years is expected to be ``y^(-1/2) * E[max_N]``, where
``E[max_N]`` is the expected maximum of N standard Normal draws (Eq. (5)). MinBTL is
the ``y`` at which that equals a target: a backtest shorter than MinBTL is expected to
produce the target Sharpe ratio from noise alone.

Units: years. The target Sharpe ratio is annualised. The result does not depend on
the number of observations per year. The paper notes it is a necessary condition, not
a sufficient one: a longer backtest can still be overfitted.
"""

from __future__ import annotations

import math

from alphaillusion.metrics.dsr import expected_max_sharpe, sqrt_2lnN


def _target(target_sharpe: float) -> float:
    if target_sharpe <= 0:
        raise ValueError(f"target_sharpe must be positive, got {target_sharpe}")
    return float(target_sharpe)


def min_btl(n_trials: float, target_sharpe: float) -> float:
    """Minimum backtest length, in years, below which the best of ``n_trials``
    skill-less independent strategies is expected to show an annualised in-sample
    Sharpe ratio of ``target_sharpe``: ``(E[max_N] / target_sharpe)^2``.

    Source: Bailey, Borwein, López de Prado and Zhu (2014), Eq. (6). Units: years;
    ``target_sharpe`` is annualised and must be positive. ``n_trials`` may be
    fractional (an effective number of trials) and must be at least 1; one trial
    gives zero (D40). ``nan`` in gives ``nan`` out.
    """
    if math.isnan(n_trials) or math.isnan(target_sharpe):
        return math.nan
    return (expected_max_sharpe(n_trials, 1.0) / _target(target_sharpe)) ** 2


def min_btl_upper_bound(n_trials: float, target_sharpe: float) -> float:
    """Upper bound on `min_btl`: ``2 ln(N) / target_sharpe^2``.

    Source: Bailey, Borwein, López de Prado and Zhu (2014), Eq. (6). Units: years;
    ``target_sharpe`` is annualised. Same argument rules as `min_btl`.
    """
    if math.isnan(n_trials) or math.isnan(target_sharpe):
        return math.nan
    return (sqrt_2lnN(n_trials) / _target(target_sharpe)) ** 2
