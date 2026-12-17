"""Indicators, signals, engine and costs. Pure functions only (docs/SDD.md section 6)."""

from alphaillusion.backtest.costs import CostModel
from alphaillusion.backtest.engine import BacktestResult, SegmentStats, run_backtest, run_many
from alphaillusion.backtest.indicators import compute_indicator
from alphaillusion.backtest.sensitivity import param_sensitivities

__all__ = [
    "BacktestResult",
    "CostModel",
    "SegmentStats",
    "compute_indicator",
    "param_sensitivities",
    "run_backtest",
    "run_many",
]
