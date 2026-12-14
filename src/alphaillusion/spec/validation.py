"""Two-stage spec validation with machine-readable reason codes.

Reference: docs/STRATEGY_SPEC.md section 4. Stage 1 (schema) is the pydantic model;
stage 2 (semantic) runs only on a spec that passed stage 1. Both generators go through
``parse_and_validate``. Nothing here repairs a spec (D16).
"""

from __future__ import annotations

import json
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, ConfigDict, ValidationError
from pydantic_core import ErrorDetails

from alphaillusion.spec.schema import ConstOperand, MacdIndicator, RefOperand, StrategySpec
from alphaillusion.spec.tree import condition_depth, condition_trees, iter_comparisons

MAX_DEPTH = 4
MAX_COMPARISONS = 12


class Reason(StrEnum):
    """Why a spec is invalid. The values are what is logged and reported."""

    # Parsing
    NOT_JSON = "not_json"
    DUPLICATE_KEY = "duplicate_key"
    NOT_OBJECT = "not_object"
    # Stage 1: schema
    MISSING_FIELD = "missing_field"
    UNKNOWN_FIELD = "unknown_field"
    WRONG_TYPE = "wrong_type"
    BAD_SPEC_VERSION = "bad_spec_version"
    BAD_ENUM_VALUE = "bad_enum_value"
    UNKNOWN_INDICATOR_TYPE = "unknown_indicator_type"
    UNKNOWN_OP = "unknown_op"
    BAD_OPERAND = "bad_operand"
    PARAM_OUT_OF_RANGE = "param_out_of_range"
    BAD_ARRAY_LENGTH = "bad_array_length"
    BAD_STRING_LENGTH = "bad_string_length"
    # Stage 2: semantic
    DUPLICATE_INDICATOR_ID = "duplicate_indicator_id"
    UNKNOWN_REF = "unknown_ref"
    UNUSED_INDICATOR = "unused_indicator"
    MACD_FAST_NOT_BELOW_SLOW = "macd_fast_not_below_slow"
    CONST_COMPARISON = "const_comparison"
    DEPTH_EXCEEDED = "depth_exceeded"
    TOO_MANY_COMPARISONS = "too_many_comparisons"
    MISSING_SHORT_CONDITION = "missing_short_condition"
    UNEXPECTED_SHORT_CONDITION = "unexpected_short_condition"


class ValidationResult(BaseModel):
    """``spec`` is set only when ``valid``. ``reasons`` is sorted and free of repeats."""

    model_config = ConfigDict(frozen=True)

    valid: bool
    reasons: list[str]
    spec: StrategySpec | None


class _DuplicateKeyError(ValueError):
    pass


def _reject_duplicate_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    keys = [key for key, _ in pairs]
    if len(set(keys)) != len(keys):
        raise _DuplicateKeyError
    return dict(pairs)


def _reject_constant(name: str) -> Any:
    # NaN, Infinity and -Infinity are not JSON, although Python's parser accepts them.
    raise ValueError(f"{name} is not valid JSON")


_RANGE_ERRORS = frozenset({"greater_than", "greater_than_equal", "less_than", "less_than_equal"})
_ARRAY_LENGTH_ERRORS = frozenset({"too_short", "too_long"})
_STRING_LENGTH_ERRORS = frozenset({"string_too_short", "string_too_long"})


def _schema_reason(error: ErrorDetails) -> Reason:
    kind = error["type"]
    loc = error["loc"]
    if kind == "missing" or kind == "union_tag_not_found":
        return Reason.MISSING_FIELD
    if kind == "extra_forbidden":
        return Reason.UNKNOWN_FIELD
    if loc and loc[0] == "spec_version":
        return Reason.BAD_SPEC_VERSION
    if kind == "union_tag_invalid":
        discriminator = str(error.get("ctx", {}).get("discriminator", ""))
        return Reason.UNKNOWN_INDICATOR_TYPE if "type" in discriminator else Reason.UNKNOWN_OP
    if kind == "bad_operand":
        return Reason.BAD_OPERAND
    if kind == "literal_error":
        return Reason.BAD_ENUM_VALUE
    if kind in _RANGE_ERRORS:
        return Reason.PARAM_OUT_OF_RANGE
    if kind in _ARRAY_LENGTH_ERRORS:
        return Reason.BAD_ARRAY_LENGTH
    if kind in _STRING_LENGTH_ERRORS:
        return Reason.BAD_STRING_LENGTH
    return Reason.WRONG_TYPE


def semantic_reasons(spec: StrategySpec) -> list[Reason]:
    """Stage 2: rules that need the whole spec. Empty when the spec is valid."""
    reasons: set[Reason] = set()

    ids = [indicator.id for indicator in spec.indicators]
    if len(set(ids)) != len(ids):
        reasons.add(Reason.DUPLICATE_INDICATOR_ID)

    for indicator in spec.indicators:
        if isinstance(indicator, MacdIndicator) and indicator.params.fast >= indicator.params.slow:
            reasons.add(Reason.MACD_FAST_NOT_BELOW_SLOW)

    trees = condition_trees(spec)
    comparisons = [comparison for tree in trees for comparison in iter_comparisons(tree)]

    used: set[str] = set()
    for comparison in comparisons:
        operands = (comparison.left, comparison.right)
        if all(isinstance(operand, ConstOperand) for operand in operands):
            reasons.add(Reason.CONST_COMPARISON)
        used.update(operand.ref for operand in operands if isinstance(operand, RefOperand))
    if used - set(ids):
        reasons.add(Reason.UNKNOWN_REF)
    if set(ids) - used:
        reasons.add(Reason.UNUSED_INDICATOR)

    if any(condition_depth(tree) > MAX_DEPTH for tree in trees):
        reasons.add(Reason.DEPTH_EXCEEDED)
    if len(comparisons) > MAX_COMPARISONS:
        reasons.add(Reason.TOO_MANY_COMPARISONS)

    has_short = [spec.short_entry is not None, spec.short_exit is not None]
    if spec.direction == "long_short" and not all(has_short):
        reasons.add(Reason.MISSING_SHORT_CONDITION)
    if spec.direction == "long_only" and any(has_short):
        reasons.add(Reason.UNEXPECTED_SHORT_CONDITION)

    return sorted(reasons)


def _invalid(*reasons: Reason) -> ValidationResult:
    return ValidationResult(valid=False, reasons=sorted({str(r) for r in reasons}), spec=None)


def parse_and_validate(raw: str | dict[str, Any]) -> ValidationResult:
    """Validate a spec given as JSON text or as an already parsed object.

    Text must be exactly one JSON value; pulling JSON out of surrounding prose is the
    LLM generator's job, not this function's.
    """
    data: Any = raw
    if isinstance(raw, str):
        try:
            data = json.loads(
                raw, object_pairs_hook=_reject_duplicate_keys, parse_constant=_reject_constant
            )
        except _DuplicateKeyError:
            return _invalid(Reason.DUPLICATE_KEY)
        except (ValueError, RecursionError):
            return _invalid(Reason.NOT_JSON)
    if not isinstance(data, dict):
        return _invalid(Reason.NOT_OBJECT)

    try:
        spec = StrategySpec.model_validate(data)
    except ValidationError as exc:
        return _invalid(*(_schema_reason(error) for error in exc.errors()))
    except RecursionError:
        return _invalid(Reason.DEPTH_EXCEEDED)

    reasons = semantic_reasons(spec)
    if reasons:
        return _invalid(*reasons)
    return ValidationResult(valid=True, reasons=[], spec=spec)
