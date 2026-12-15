"""Sharpe, DSR, PBO, MinBTL, SPA, N_eff and best-of-N. Pure functions (docs/SDD.md section 7)."""

from alphaillusion.metrics.bestofn import (
    BootstrapResult,
    best_of_n_curve,
    best_of_n_winners,
    cluster_bootstrap,
)
from alphaillusion.metrics.dsr import (
    EULER_GAMMA,
    dsr,
    dsr_from_returns,
    expected_max_sharpe,
    per_period_sharpe,
    psr,
    sqrt_2lnN,
)
from alphaillusion.metrics.minbtl import min_btl, min_btl_upper_bound
from alphaillusion.metrics.neff import (
    NeffResult,
    cluster_count,
    correlation_eigenvalues,
    n_eff,
    participation_ratio,
)
from alphaillusion.metrics.pbo import PBOResult, n_cscv_combinations, pbo_cscv
from alphaillusion.metrics.sharpe import (
    TRADING_DAYS,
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
from alphaillusion.metrics.spa import SPAResult, spa_test, stationary_bootstrap_indices

__all__ = [
    "EULER_GAMMA",
    "TRADING_DAYS",
    "BootstrapResult",
    "NeffResult",
    "PBOResult",
    "SPAResult",
    "annualised_return",
    "annualised_volatility",
    "best_of_n_curve",
    "best_of_n_winners",
    "cluster_bootstrap",
    "cluster_count",
    "correlation_eigenvalues",
    "dsr",
    "dsr_from_returns",
    "excess_sharpe",
    "expected_max_sharpe",
    "exposure",
    "kurtosis",
    "max_drawdown",
    "min_btl",
    "min_btl_upper_bound",
    "n_cscv_combinations",
    "n_eff",
    "participation_ratio",
    "pbo_cscv",
    "per_period_sharpe",
    "psr",
    "sharpe",
    "skewness",
    "spa_test",
    "sqrt_2lnN",
    "stationary_bootstrap_indices",
    "turnover",
]
