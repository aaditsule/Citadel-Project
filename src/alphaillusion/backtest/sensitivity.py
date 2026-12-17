"""How much a strategy's in-sample Sharpe depends on its exact parameter values
(docs/SDD.md section 6.4, docs/STRATEGY_SPEC.md section 7, D57)."""

from __future__ import annotations

import math
from collections.abc import Sequence

import numpy as np
import pandas as pd

from alphaillusion.backtest.costs import CostModel
from alphaillusion.backtest.engine import run_backtest
from alphaillusion.backtest.market import Market
from alphaillusion.backtest.positions import InstrumentKind, era_windows
from alphaillusion.config.models import Era
from alphaillusion.spec import perturbations
from alphaillusion.spec.schema import StrategySpec


def _in_sample_sharpe(
    spec: StrategySpec, market: Market, era: Era, costs: CostModel, kind: InstrumentKind
) -> float | None:
    """0 for a strategy that never trades; None where there is nothing to measure."""
    result = run_backtest(spec, market, era, costs, kind)
    if result.status == "no_trades":
        return 0.0
    return None if result.is_stats is None else result.is_stats.sharpe


def param_sensitivities(
    specs: Sequence[StrategySpec],
    bars: pd.DataFrame,
    era: Era,
    costs: CostModel,
    kind: InstrumentKind,
    pct: float,
) -> list[float | None]:
    """Standard deviation (``ddof=1``) of the in-sample Sharpe ratio across the variants
    of each spec, in the order of ``specs``. **Annualised**, like the Sharpe ratio.

    The variants move one value at a time by ``pct`` percent; the spec itself is not one
    of them. A variant that never trades counts as Sharpe 0; one that is not applicable
    is left out. None if the spec itself is not ``ok`` or fewer than two variants have a
    Sharpe ratio. Bars after the in-sample window are cut off before anything is run.
    """
    in_sample, _ = era_windows(bars, era)
    market = Market(bars.iloc[: in_sample.stop])
    out: list[float | None] = []
    for spec in specs:
        if run_backtest(spec, market, era, costs, kind).status != "ok":
            out.append(None)
            continue
        found = [
            _in_sample_sharpe(variant, market, era, costs, kind)
            for variant in perturbations(spec, pct)
        ]
        sharpes = [s for s in found if s is not None and math.isfinite(s)]
        out.append(float(np.std(sharpes, ddof=1)) if len(sharpes) > 1 else None)
    return out
