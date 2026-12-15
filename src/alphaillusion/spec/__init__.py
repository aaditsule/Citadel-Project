"""Strategy spec schema, validation, canonical hash and complexity (docs/STRATEGY_SPEC.md)."""

from alphaillusion.spec.canonical import (
    canonical_form,
    canonical_json,
    spec_from_canonical,
    spec_hash,
)
from alphaillusion.spec.complexity import Complexity, complexity, perturbations
from alphaillusion.spec.export import export_json_schema, json_schema
from alphaillusion.spec.schema import IndicatorSpec, StrategySpec
from alphaillusion.spec.validation import Reason, ValidationResult, parse_and_validate

__all__ = [
    "Complexity",
    "IndicatorSpec",
    "Reason",
    "StrategySpec",
    "ValidationResult",
    "canonical_form",
    "canonical_json",
    "complexity",
    "export_json_schema",
    "json_schema",
    "parse_and_validate",
    "perturbations",
    "spec_from_canonical",
    "spec_hash",
]
