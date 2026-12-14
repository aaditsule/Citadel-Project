"""Complexity measures and parameter perturbation.

Reference: docs/STRATEGY_SPEC.md sections 6 and 7. Both work on the spec as written,
not on its canonical form: an indicator declared twice is counted twice.

A *free numeric value* is an indicator parameter, a ``const``, a non-zero ``lag`` or a
non-null risk member. ``n_params`` counts them; ``perturbations`` moves them one at a time.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from fractions import Fraction
from typing import Annotated, Any, get_args, get_origin

from pydantic import BaseModel, ConfigDict
from pydantic.fields import FieldInfo

from alphaillusion.spec.schema import (
    Comparison,
    ConstOperand,
    Logical,
    PriceOperand,
    RefOperand,
    Risk,
    StrategySpec,
)
from alphaillusion.spec.tree import (
    ConditionNode,
    condition_depth,
    condition_trees,
    iter_comparisons,
)
from alphaillusion.spec.validation import parse_and_validate

Path = tuple[str | int, ...]

_TREE_FIELDS = ("entry", "exit", "short_entry", "short_exit")


class Complexity(BaseModel):
    """docs/STRATEGY_SPEC.md section 6. All four are plain counts."""

    model_config = ConfigDict(frozen=True)

    n_params: int
    """Free numeric values: indicator parameters, constants, non-zero lags, non-null
    risk members. The "number of parameters" in the paper."""
    n_indicators: int
    """Length of ``indicators``."""
    n_conditions: int
    """Comparison nodes across all condition trees."""
    depth: int
    """Deepest condition tree; a lone comparison has depth 1 (D33)."""


@dataclass(frozen=True)
class NumericSlot:
    """One free numeric value: where it sits in the dumped spec, and its valid range."""

    path: Path
    value: int | float
    low: float | None
    high: float | None


# ------------------------------------------------------------------------- bounds


def _constraints(annotation: Any, out: list[Any]) -> None:
    if get_origin(annotation) is Annotated:
        base, *metadata = get_args(annotation)
        for item in metadata:
            out.extend(item.metadata if isinstance(item, FieldInfo) else [item])
        _constraints(base, out)
    else:
        for arg in get_args(annotation):
            _constraints(arg, out)


def field_bounds(model: type[BaseModel], field: str) -> tuple[float | None, float | None]:
    """The inclusive ``(low, high)`` range the schema declares for a numeric field."""
    info = model.model_fields[field]
    constraints: list[Any] = list(info.metadata)
    _constraints(info.annotation, constraints)
    lows = [c.ge for c in constraints if getattr(c, "ge", None) is not None]
    highs = [c.le for c in constraints if getattr(c, "le", None) is not None]
    return (max(lows) if lows else None, min(highs) if highs else None)


# -------------------------------------------------------------------------- slots


def _operand_slots(
    operand: RefOperand | PriceOperand | ConstOperand, path: Path
) -> list[NumericSlot]:
    if isinstance(operand, ConstOperand):
        return [NumericSlot((*path, "const"), operand.const, None, None)]
    if operand.lag:
        low, high = field_bounds(type(operand), "lag")
        return [NumericSlot((*path, "lag"), operand.lag, low, high)]
    return []


def _condition_slots(node: ConditionNode, path: Path) -> list[NumericSlot]:
    if isinstance(node, Comparison):
        return [
            *_operand_slots(node.left, (*path, "left")),
            *_operand_slots(node.right, (*path, "right")),
        ]
    if isinstance(node, Logical):
        return [
            slot
            for n, arg in enumerate(node.args)
            for slot in _condition_slots(arg, (*path, "args", n))
        ]
    return _condition_slots(node.arg, (*path, "arg"))


def numeric_slots(spec: StrategySpec) -> list[NumericSlot]:
    """Every free numeric value, in a fixed order: indicator parameters in listed
    order, then the condition trees (entry, exit, short_entry, short_exit; left before
    right), then the risk members."""
    slots: list[NumericSlot] = []
    for n, indicator in enumerate(spec.indicators):
        params = indicator.params
        for name in type(params).model_fields:
            low, high = field_bounds(type(params), name)
            slots.append(
                NumericSlot(("indicators", n, "params", name), getattr(params, name), low, high)
            )
    for field in _TREE_FIELDS:
        tree = getattr(spec, field)
        if tree is not None:
            slots.extend(_condition_slots(tree, (field,)))
    if spec.risk is not None:
        for name in Risk.model_fields:
            value = getattr(spec.risk, name)
            if value is not None:
                low, high = field_bounds(Risk, name)
                slots.append(NumericSlot(("risk", name), value, low, high))
    return slots


# --------------------------------------------------------------------- complexity


def complexity(spec: StrategySpec) -> Complexity:
    trees = condition_trees(spec)
    return Complexity(
        n_params=len(numeric_slots(spec)),
        n_indicators=len(spec.indicators),
        n_conditions=sum(1 for tree in trees for _ in iter_comparisons(tree)),
        depth=max(condition_depth(tree) for tree in trees),
    )


# ------------------------------------------------------------------- perturbation


def _clip(value: int | float, low: float | None, high: float | None) -> int | float:
    if low is not None and value < low:
        value = type(value)(low)
    if high is not None and value > high:
        value = type(value)(high)
    return value


def perturbed_values(slot: NumericSlot, pct: float) -> list[int | float]:
    """The slot's value moved down and then up by ``pct`` percent, clipped to its range.

    An integer is rounded away from the original, so it always moves by at least 1
    before clipping. A result equal to the original (a value of 0, or a value already
    at the edge of its range) is dropped.
    """
    if pct <= 0:
        raise ValueError("pct must be positive")
    moved: list[int | float]
    if isinstance(slot.value, int):
        # Exact arithmetic: 20 * 1.1 in floating point is just above 22 and would round to 23.
        delta = abs(Fraction(slot.value) * Fraction(str(pct)) / 100)
        moved = [math.floor(slot.value - delta), math.ceil(slot.value + delta)]
    else:
        # Twelve significant digits removes binary noise such as 33.000000000000004.
        low_value, high_value = sorted(slot.value * (1 + sign * pct / 100) for sign in (-1, 1))
        moved = [float(f"{low_value:.12g}"), float(f"{high_value:.12g}")]
    clipped = [_clip(value, slot.low, slot.high) for value in moved]
    return [value for value in clipped if value != slot.value]


def _replace(data: dict[str, Any], path: Path, value: int | float) -> dict[str, Any]:
    """A copy of ``data`` with the value at ``path`` replaced; only the path is copied."""

    def rebuild(node: Any, rest: Path) -> Any:
        if not rest:
            return value
        key = rest[0]
        if isinstance(node, list):
            assert isinstance(key, int)
            return [*node[:key], rebuild(node[key], rest[1:]), *node[key + 1 :]]
        return {**node, key: rebuild(node[key], rest[1:])}

    result: dict[str, Any] = rebuild(data, path)
    return result


def perturbations(spec: StrategySpec, pct: float) -> list[StrategySpec]:
    """Variants of ``spec`` for the parameter-sensitivity feature (section 7).

    Each free numeric value is moved by -pct% and +pct% in turn, one at a time, in the
    order of ``numeric_slots`` with the lower value first. A variant that fails
    validation (for example a ``macd`` whose fast period reaches its slow period) is
    skipped. Every variant differs from ``spec`` in exactly one value.
    """
    data = spec.model_dump()
    variants: list[StrategySpec] = []
    for slot in numeric_slots(spec):
        for value in perturbed_values(slot, pct):
            result = parse_and_validate(_replace(data, slot.path, value))
            if result.spec is not None:
                variants.append(result.spec)
    return variants
