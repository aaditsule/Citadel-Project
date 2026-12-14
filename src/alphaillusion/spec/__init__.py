"""Strategy spec schema, validation, canonical hash and complexity (docs/STRATEGY_SPEC.md)."""

from alphaillusion.spec.canonical import (
    canonical_form,
    canonical_json,
    spec_from_canonical,
    spec_hash,
)
from alphaillusion.spec.schema import IndicatorSpec, StrategySpec
from alphaillusion.spec.validation import Reason, ValidationResult, parse_and_validate

__all__ = [
    "IndicatorSpec",
    "Reason",
    "StrategySpec",
    "ValidationResult",
    "canonical_form",
    "canonical_json",
    "parse_and_validate",
    "spec_from_canonical",
    "spec_hash",
]
