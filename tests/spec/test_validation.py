"""Strategy spec models and two-stage validation (M2.1, T-S1)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from alphaillusion.spec import Reason, StrategySpec, parse_and_validate
from alphaillusion.spec.schema import (
    INDICATOR_TYPES,
    BBandsIndicator,
    Comparison,
    ConstOperand,
    Logical,
    MacdIndicator,
    Not,
    PriceOperand,
    RefOperand,
)
from alphaillusion.spec.tree import condition_depth, condition_trees, iter_comparisons

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "specs"
VALID = sorted((FIXTURES / "valid").glob("*.json"))
INVALID = sorted((FIXTURES / "invalid").glob("*.json"))


def read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def load_valid(name: str) -> StrategySpec:
    result = parse_and_validate(read(FIXTURES / "valid" / f"{name}.json"))
    assert result.spec is not None
    return result.spec


def expected_reason(path: Path) -> str:
    """Invalid fixtures are named ``<reason code>__<what is wrong>.json``."""
    return path.stem.split("__")[0]


# --------------------------------------------------------------------------- T-S1


def test_fixture_sets_are_present() -> None:
    assert len(VALID) == 10
    assert len(INVALID) == 61


@pytest.mark.parametrize("path", VALID, ids=lambda p: p.stem)
def test_valid_fixture_validates(path: Path) -> None:
    result = parse_and_validate(read(path))
    assert result.reasons == []
    assert result.valid
    assert isinstance(result.spec, StrategySpec)


@pytest.mark.parametrize("path", INVALID, ids=lambda p: p.stem)
def test_invalid_fixture_fails_with_exactly_its_reason(path: Path) -> None:
    result = parse_and_validate(read(path))
    assert result.reasons == [expected_reason(path)]
    assert not result.valid
    assert result.spec is None


def test_every_reason_code_has_an_invalid_fixture() -> None:
    assert {expected_reason(p) for p in INVALID} == {str(r) for r in Reason}


def test_valid_fixtures_cover_the_whole_vocabulary() -> None:
    indicator_types: set[str] = set()
    outputs: set[str] = set()
    inputs: set[str] = set()
    ops: set[str] = set()
    operands: set[type] = set()
    directions: set[str] = set()
    for path in VALID:
        spec = load_valid(path.stem)
        directions.add(spec.direction)
        for indicator in spec.indicators:
            indicator_types.add(indicator.type)
            inputs.add(indicator.input)
            if isinstance(indicator, MacdIndicator | BBandsIndicator):
                outputs.add(indicator.output)

        def visit(node: Comparison | Logical | Not) -> None:
            ops.add(node.op)
            if isinstance(node, Logical):
                for arg in node.args:
                    visit(arg)
            elif isinstance(node, Not):
                visit(node.arg)
            else:
                operands.update({type(node.left), type(node.right)})

        for tree in condition_trees(spec):
            visit(tree)

    assert indicator_types == set(INDICATOR_TYPES)
    assert outputs == {"line", "signal", "hist", "upper", "middle", "lower"}
    assert inputs == {"open", "high", "low", "close", "volume"}
    assert ops == {"gt", "lt", "ge", "le", "cross_above", "cross_below", "and", "or", "not"}
    assert operands == {RefOperand, PriceOperand, ConstOperand}
    assert directions == {"long_only", "long_short"}


# ------------------------------------------------------------------ parsed values


def test_doc_example_parses_to_the_documented_structure() -> None:
    spec = load_valid("doc_example_rsi_trend_filter")
    assert spec.spec_version == 1
    assert spec.direction == "long_only"
    assert [(i.id, i.type, i.input, i.params.model_dump()) for i in spec.indicators] == [
        ("rsi14", "rsi", "close", {"period": 14}),
        ("sma200", "sma", "close", {"period": 200}),
    ]
    assert isinstance(spec.entry, Logical)
    assert spec.entry.op == "and"
    first = spec.entry.args[0]
    assert isinstance(first, Comparison)
    assert first.left == RefOperand(ref="rsi14", lag=0)
    assert first.right == ConstOperand(const=30.0)
    assert spec.risk is not None
    assert spec.risk.model_dump() == {
        "stop_loss_pct": 5.0,
        "take_profit_pct": None,
        "max_holding_days": 20,
    }
    assert (spec.short_entry, spec.short_exit) == (None, None)


def test_defaults_input_close_lag_zero_no_risk() -> None:
    spec = load_valid("minimal_price_vs_sma")
    assert spec.indicators[0].input == "close"
    assert isinstance(spec.entry, Comparison)
    assert spec.entry.left == PriceOperand(price="close", lag=0)
    assert spec.description is None
    assert spec.risk is None


def test_whole_number_floats_become_integers_and_null_means_absent() -> None:
    # D35.
    spec = load_valid("lenient_whole_floats_and_nulls")
    period = spec.indicators[0].params.model_dump()["period"]
    assert (period, type(period)) == (14, int)
    assert isinstance(spec.entry, Comparison)
    assert isinstance(spec.entry.left, RefOperand)
    assert (spec.entry.left.lag, type(spec.entry.left.lag)) == (1, int)
    assert (spec.description, spec.risk, spec.short_entry, spec.short_exit) == (None,) * 4


def test_a_dict_is_validated_like_its_json_text() -> None:
    for path in VALID:
        text = read(path)
        assert parse_and_validate(json.loads(text)) == parse_and_validate(text)


def test_specs_are_immutable() -> None:
    spec = load_valid("minimal_price_vs_sma")
    with pytest.raises(Exception, match="frozen"):
        spec.name = "changed"  # type: ignore[misc]


# -------------------------------------------------------------- depth and counts


def test_depth_counts_a_lone_comparison_as_one() -> None:
    # D33. Hand counts from the fixture files.
    assert condition_depth(load_valid("minimal_price_vs_sma").entry) == 1
    doc = load_valid("doc_example_rsi_trend_filter")
    assert (condition_depth(doc.entry), condition_depth(doc.exit)) == (2, 1)
    assert condition_depth(load_valid("zscore_atr_not").entry) == 3  # and -> not -> comparison
    limits = load_valid("at_limits")
    assert (condition_depth(limits.entry), condition_depth(limits.exit)) == (4, 2)


def test_comparison_count_spans_all_condition_trees() -> None:
    def count(name: str) -> int:
        spec = load_valid(name)
        return sum(1 for tree in condition_trees(spec) for _ in iter_comparisons(tree))

    assert count("minimal_price_vs_sma") == 2
    assert count("doc_example_rsi_trend_filter") == 3
    assert count("macd_long_short") == 4  # entry, exit, short_entry, short_exit
    assert count("at_limits") == 12  # 7 in entry, 5 in exit: exactly the maximum


# ------------------------------------------------------------- several reasons


def minimal() -> dict[str, Any]:
    data: dict[str, Any] = json.loads(read(FIXTURES / "valid" / "minimal_price_vs_sma.json"))
    return data


def test_all_schema_reasons_are_reported_sorted_and_once() -> None:
    data = minimal()
    data["notes"] = "x"
    data["direction"] = "sideways"
    data["indicators"][0]["params"]["period"] = 0
    data["entry"]["right"]["lag"] = 99
    assert parse_and_validate(data).reasons == [
        "bad_enum_value",
        "param_out_of_range",
        "unknown_field",
    ]


def test_all_semantic_reasons_are_reported() -> None:
    data = minimal()
    data["indicators"].append({"id": "spare", "type": "rsi", "params": {"period": 14}})
    data["exit"]["right"]["ref"] = "gone"
    data["direction"] = "long_short"
    assert parse_and_validate(data).reasons == [
        "missing_short_condition",
        "unknown_ref",
        "unused_indicator",
    ]


def test_semantic_stage_does_not_run_on_a_schema_failure() -> None:
    data = minimal()
    data["exit"]["right"]["ref"] = "gone"  # semantic problem
    data["name"] = ""  # schema problem
    assert parse_and_validate(data).reasons == ["bad_string_length"]


def test_boundary_values_of_every_range_are_accepted_and_the_next_rejected() -> None:
    # Ranges from docs/STRATEGY_SPEC.md section 3.
    def with_indicator(indicator: dict[str, Any]) -> list[str]:
        data = minimal()
        data["indicators"] = [{"id": "ma", **indicator}]
        return parse_and_validate(data).reasons

    ranges = {
        "sma": (2, 400),
        "ema": (2, 400),
        "rsi": (2, 100),
        "roc": (1, 400),
        "stddev": (2, 400),
        "zscore": (5, 400),
        "atr": (2, 100),
        "highest": (2, 400),
        "lowest": (2, 400),
    }
    for kind, (low, high) in ranges.items():
        for period in (low, high):
            assert with_indicator({"type": kind, "params": {"period": period}}) == [], kind
        for period in (low - 1, high + 1):
            assert with_indicator({"type": kind, "params": {"period": period}}) == [
                "param_out_of_range"
            ], kind

    def macd(fast: int, slow: int, signal: int) -> list[str]:
        params = {"fast": fast, "slow": slow, "signal": signal}
        return with_indicator({"type": "macd", "params": params, "output": "line"})

    assert macd(2, 3, 2) == []
    assert macd(100, 400, 100) == []
    for bad in [(1, 26, 9), (101, 400, 9), (2, 2, 9), (12, 401, 9), (12, 26, 1), (12, 26, 101)]:
        assert macd(*bad) == ["param_out_of_range"], bad

    def bbands(period: int, k: float) -> list[str]:
        return with_indicator(
            {"type": "bbands", "params": {"period": period, "k": k}, "output": "lower"}
        )

    assert bbands(5, 0.5) == []
    assert bbands(400, 4.0) == []
    for bad_bb in [(4, 2.0), (401, 2.0), (20, 0.49), (20, 4.01)]:
        assert bbands(*bad_bb) == ["param_out_of_range"], bad_bb

    def with_risk(member: str, value: float) -> list[str]:
        data = minimal()
        data["risk"] = {member: value}
        return parse_and_validate(data).reasons

    risk_ranges = {
        "stop_loss_pct": (0.5, 50, 0.49, 50.01),
        "take_profit_pct": (0.5, 200, 0.49, 200.01),
        "max_holding_days": (1, 250, 0, 251),
    }
    for member, (low_ok, high_ok, low_bad, high_bad) in risk_ranges.items():
        assert with_risk(member, low_ok) == [], member
        assert with_risk(member, high_ok) == [], member
        assert with_risk(member, low_bad) == ["param_out_of_range"], member
        assert with_risk(member, high_bad) == ["param_out_of_range"], member


def test_non_dict_input_is_not_object() -> None:
    assert parse_and_validate("[1, 2]").reasons == ["not_object"]
    assert parse_and_validate("null").reasons == ["not_object"]
    assert parse_and_validate("42").reasons == ["not_object"]


def test_absurdly_deep_json_is_rejected_not_crashed() -> None:
    text = '{"a":' * 100_000 + "1" + "}" * 100_000
    assert parse_and_validate(text).reasons == ["not_json"]
