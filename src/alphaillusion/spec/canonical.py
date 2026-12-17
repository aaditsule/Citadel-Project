"""Canonical form and hash of a strategy spec.

Reference: docs/STRATEGY_SPEC.md section 5. ``spec_hash`` identifies a strategy's
logic: it ignores the name, the description, what the indicators are called, the order
they are listed in, and the order of ``and``/``or`` arguments.

Procedure:

1. Drop ``name`` and ``description``.
2. Reduce each indicator to its definition: type, input, params and, where it has
   one, output. ``atr`` ignores its input, so its input is written as ``close``.
   Indicators with equal definitions are one indicator (D36).
3. Write every condition tree with each ``ref`` replaced by the definition it points
   to, and sort the ``args`` of every ``and``/``or``, innermost first, by the canonical
   JSON string of that form. The order then depends on no indicator id.
4. Walk the sorted trees (entry, exit, short_entry, short_exit; depth first, left
   before right) and name the definitions ``i0, i1, ...`` in order of first use.
5. Serialise with sorted keys, no whitespace, numbers in shortest round-trip form.
   Omitted: a ``lag`` of 0, null risk members, an empty ``risk``, absent short conditions.
6. ``spec_hash`` is the first 16 hex characters of the SHA-256 of that string (UTF-8).
"""

from __future__ import annotations

import hashlib
import json
from typing import Any

from alphaillusion.spec.schema import (
    SPEC_VERSION,
    AtrIndicator,
    BBandsIndicator,
    Comparison,
    ConstOperand,
    IndicatorSpec,
    Logical,
    MacdIndicator,
    PriceOperand,
    RefOperand,
    StrategySpec,
)
from alphaillusion.spec.tree import ConditionNode
from alphaillusion.spec.validation import parse_and_validate

HASH_LENGTH = 16
CANONICAL_NAME = "canonical"
"""Name given to a spec rebuilt from its canonical JSON, which carries no name."""

# Whole-number floats below this are written as integers. Every integer up to 2**53
# is exact in a float; 1e15 stays well inside that.
_MAX_INTEGRAL_FLOAT = 1e15


def _number(value: int | float) -> str:
    """Shortest text that reads back to the same number; ``30.0`` and ``30`` both give ``30``."""
    if isinstance(value, int):
        return str(value)
    if value.is_integer() and abs(value) < _MAX_INTEGRAL_FLOAT:
        return str(int(value))  # also turns -0.0 into 0
    return repr(value)


def _dumps(value: Any) -> str:
    """Compact JSON with sorted keys and canonical numbers."""
    if isinstance(value, dict):
        items = (f"{json.dumps(key)}:{_dumps(value[key])}" for key in sorted(value))
        return "{" + ",".join(items) + "}"
    if isinstance(value, list):
        return "[" + ",".join(_dumps(item) for item in value) + "]"
    if isinstance(value, str):
        return json.dumps(value, ensure_ascii=False)
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise TypeError(f"unexpected value in canonical form: {value!r}")
    return _number(value)


def _definition(indicator: IndicatorSpec) -> dict[str, Any]:
    definition: dict[str, Any] = {
        "type": indicator.type,
        "input": "close" if isinstance(indicator, AtrIndicator) else indicator.input,
        "params": indicator.params.model_dump(),
    }
    if isinstance(indicator, MacdIndicator | BBandsIndicator):
        definition["output"] = indicator.output
    return definition


def indicator_key(indicator: IndicatorSpec) -> str:
    """Canonical JSON of an indicator's definition: equal for equal values (D36)."""
    return _dumps(_definition(indicator))


def _operand(
    operand: RefOperand | PriceOperand | ConstOperand, definitions: dict[str, dict[str, Any]]
) -> dict[str, Any]:
    if isinstance(operand, ConstOperand):
        return {"const": operand.const}
    out: dict[str, Any]
    if isinstance(operand, RefOperand):
        if operand.ref not in definitions:
            raise ValueError(f"ref {operand.ref!r} names no indicator")
        out = {"ref": definitions[operand.ref]}
    else:
        out = {"price": operand.price}
    if operand.lag:
        out["lag"] = operand.lag
    return out


def _inlined(node: ConditionNode, definitions: dict[str, dict[str, Any]]) -> dict[str, Any]:
    """The tree with refs replaced by definitions and and/or args sorted (step 3)."""
    if isinstance(node, Comparison):
        return {
            "op": node.op,
            "left": _operand(node.left, definitions),
            "right": _operand(node.right, definitions),
        }
    if isinstance(node, Logical):
        args = sorted((_inlined(arg, definitions) for arg in node.args), key=_dumps)
        return {"op": node.op, "args": args}
    return {"op": node.op, "arg": _inlined(node.arg, definitions)}


def _name_refs(node: dict[str, Any], names: dict[str, str]) -> None:
    """Replace inlined definitions by ``i0, i1, ...`` in order of first use (step 4)."""
    if "args" in node:
        for arg in node["args"]:
            _name_refs(arg, names)
    elif "arg" in node:
        _name_refs(node["arg"], names)
    else:
        for side in ("left", "right"):
            operand = node[side]
            if "ref" in operand:
                key = _dumps(operand["ref"])
                operand["ref"] = names.setdefault(key, f"i{len(names)}")


def canonical_form(spec: StrategySpec) -> dict[str, Any]:
    """The canonical spec as plain data. Raises ValueError if a ref names no indicator."""
    definitions = {indicator.id: _definition(indicator) for indicator in spec.indicators}
    form: dict[str, Any] = {"spec_version": SPEC_VERSION, "direction": spec.direction}

    names: dict[str, str] = {}
    trees = {
        "entry": spec.entry,
        "exit": spec.exit,
        "short_entry": spec.short_entry,
        "short_exit": spec.short_exit,
    }
    for field, tree in trees.items():
        if tree is not None:
            inlined = _inlined(tree, definitions)
            _name_refs(inlined, names)
            form[field] = inlined

    # `names` maps each used definition's JSON to its id, in order of first use.
    form["indicators"] = [{"id": name, **json.loads(key)} for key, name in names.items()]

    if spec.risk is not None:
        risk = {k: v for k, v in spec.risk.model_dump().items() if v is not None}
        if risk:
            form["risk"] = risk
    return form


def canonical_json(spec: StrategySpec) -> str:
    """The canonical JSON string of ``spec`` (docs/STRATEGY_SPEC.md section 5)."""
    return _dumps(canonical_form(spec))


def spec_hash(spec: StrategySpec) -> str:
    """First 16 hex characters of the SHA-256 of the canonical JSON."""
    digest = hashlib.sha256(canonical_json(spec).encode("utf-8")).hexdigest()
    return digest[:HASH_LENGTH]


def spec_from_canonical(text: str) -> StrategySpec:
    """Rebuild a spec from its canonical JSON. It has the same hash as the original.

    Canonical JSON has no name, so the result is named ``CANONICAL_NAME``.
    """
    data = json.loads(text)
    if not isinstance(data, dict):
        raise ValueError("canonical JSON must be an object")
    result = parse_and_validate({**data, "name": CANONICAL_NAME})
    if result.spec is None:
        raise ValueError(f"not a canonical spec: {result.reasons}")
    return result.spec
