"""Condition trees to one true/false value per bar (docs/STRATEGY_SPEC.md section 3).

A value at bar *t* depends on bars up to *t* only. Where an operand has no value yet,
its comparison is neither true nor false but unknown, and unknown is carried through
``and``, ``or`` and ``not`` by the rules of three-valued logic (D51). A signal is given
only where the whole condition is true.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

import numpy as np
import pandas as pd
from numpy.typing import NDArray

from alphaillusion.backtest.indicators import compute_indicator, warmup_bars
from alphaillusion.spec.schema import (
    Comparison,
    ConstOperand,
    Logical,
    PriceOperand,
    RefOperand,
    StrategySpec,
)
from alphaillusion.spec.tree import ConditionNode, condition_trees, iter_comparisons

Floats = NDArray[np.float64]
Bools = NDArray[np.bool_]
_CROSSES = ("cross_above", "cross_below")


@dataclass(frozen=True)
class Signals:
    """Where each condition is true, one value per bar. None: the spec has no such tree."""

    entry: Bools
    exit: Bools
    short_entry: Bools | None
    short_exit: Bools | None


@dataclass(frozen=True)
class _Truth:
    """``yes`` where true, ``no`` where false, neither where unknown."""

    yes: Bools
    no: Bools


def _shift(values: Floats, bars: int) -> Floats:
    """The value ``bars`` bars earlier; NaN where there is none."""
    if bars == 0:
        return values
    out = np.full(len(values), np.nan)
    out[bars:] = values[:-bars]
    return out


def _compare(node: Comparison, left: Floats, right: Floats) -> _Truth:
    # NaN compares as false, so an unknown value never counts as true below.
    known = ~(np.isnan(left) | np.isnan(right))
    match node.op:
        case "gt":
            yes = left > right
        case "lt":
            yes = left < right
        case "ge":
            yes = left >= right
        case "le":
            yes = left <= right
        case "cross_above" | "cross_below":
            before_left, before_right = _shift(left, 1), _shift(right, 1)
            known &= ~(np.isnan(before_left) | np.isnan(before_right))
            if node.op == "cross_above":
                yes = (before_left <= before_right) & (left > right)
            else:
                yes = (before_left >= before_right) & (left < right)
    return _Truth(yes=yes & known, no=~yes & known)


def _evaluate(node: ConditionNode, prices: Mapping[str, Floats], refs: Mapping[str, Floats],
              n: int) -> _Truth:  # fmt: skip
    def operand(side: RefOperand | PriceOperand | ConstOperand) -> Floats:
        if isinstance(side, ConstOperand):
            return np.full(n, side.const)
        series = refs[side.ref] if isinstance(side, RefOperand) else prices[side.price]
        return _shift(series, side.lag)

    if isinstance(node, Comparison):
        return _compare(node, operand(node.left), operand(node.right))
    if isinstance(node, Logical):
        parts = [_evaluate(arg, prices, refs, n) for arg in node.args]
        all_yes, all_no = [p.yes for p in parts], [p.no for p in parts]
        if node.op == "and":
            return _Truth(np.logical_and.reduce(all_yes), np.logical_or.reduce(all_no))
        return _Truth(np.logical_or.reduce(all_yes), np.logical_and.reduce(all_no))
    inner = _evaluate(node.arg, prices, refs, n)
    return _Truth(yes=inner.no, no=inner.yes)


def compute_signals(spec: StrategySpec, bars: pd.DataFrame) -> Signals:
    """Evaluate every condition of ``spec`` on every bar."""
    n = len(bars)
    prices = {
        name: bars[name].to_numpy(dtype=np.float64) for name in ("open", "high", "low", "close")
    }
    refs = {ind.id: compute_indicator(bars, ind) for ind in spec.indicators}

    def signal(tree: ConditionNode) -> Bools:
        return _evaluate(tree, prices, refs, n).yes

    return Signals(
        entry=signal(spec.entry),
        exit=signal(spec.exit),
        short_entry=None if spec.short_entry is None else signal(spec.short_entry),
        short_exit=None if spec.short_exit is None else signal(spec.short_exit),
    )


def signal_warmup(spec: StrategySpec) -> int:
    """Bars needed before the first bar on which every operand of ``spec`` has a value.

    An indicator can still lack one later, where its definition divides by zero.
    """
    warmup = {ind.id: warmup_bars(ind) for ind in spec.indicators}
    needed = 0
    for tree in condition_trees(spec):
        for comparison in iter_comparisons(tree):
            for side in (comparison.left, comparison.right):
                if isinstance(side, ConstOperand):
                    continue
                own = warmup[side.ref] if isinstance(side, RefOperand) else 0
                needed = max(needed, own + side.lag + (comparison.op in _CROSSES))
    return needed
