"""Complexity measures and parameter perturbation (M2.3: T-S5, T-S8)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from hypothesis import given, settings

from alphaillusion.spec import (
    Complexity,
    StrategySpec,
    complexity,
    parse_and_validate,
    perturbations,
    spec_hash,
)
from alphaillusion.spec.complexity import NumericSlot, field_bounds, numeric_slots, perturbed_values
from alphaillusion.spec.schema import (
    BBandsParams,
    MacdParams,
    PeriodParams1To400,
    PeriodParams2To100,
    PeriodParams5To400,
    RefOperand,
    Risk,
)
from helpers.spec_strategies import spec_dicts

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "specs" / "valid"

Spec = dict[str, Any]


def load(name: str) -> Spec:
    data: Spec = json.loads((FIXTURES / f"{name}.json").read_text(encoding="utf-8"))
    return data


def build(data: Spec) -> StrategySpec:
    result = parse_and_validate(data)
    assert result.spec is not None, result.reasons
    return result.spec


def slot_values(spec: StrategySpec) -> list[int | float]:
    return [slot.value for slot in numeric_slots(spec)]


# --------------------------------------------------------------------------- T-S5

# Counted by hand from the fixture files, following docs/STRATEGY_SPEC.md section 6.
# n_params = indicator parameters + constants + non-zero lags + non-null risk members.
HAND_COUNTS = {
    # 2 periods + consts 30, 55 + stop_loss, max_holding
    "doc_example_rsi_trend_filter": (6, 2, 3, 2),
    # 1 period
    "minimal_price_vs_sma": (1, 1, 2, 1),
    # 2 periods + stop_loss
    "sma_ema_cross": (3, 2, 2, 1),
    # 2 periods + consts 2.5, 0.02, 0, 0.04 + take_profit, max_holding
    "roc_stddev_or": (8, 2, 4, 2),
    # 2 periods + consts -2, 0 + one lag of 5; depth: and -> not -> comparison
    "zscore_atr_not": (5, 2, 3, 3),
    # 2 periods + one lag of 20 + three risk members
    "donchian_highest_lowest_lag": (6, 2, 3, 2),
    # 3 macd x (fast, slow, signal) + consts 0, 0
    "macd_long_short": (11, 3, 4, 1),
    # 3 bbands x (period, k) + 2 periods
    "bbands_volume": (8, 5, 4, 2),
    # 1 period + consts 30, 70 + one lag of 1; risk is null
    "lenient_whole_floats_and_nulls": (4, 1, 2, 1),
    # 8 periods + consts 100, 0 + one lag of 20 + three risk members
    "at_limits": (14, 8, 12, 4),
}


def test_hand_counts_cover_all_ten_fixtures() -> None:
    assert set(HAND_COUNTS) == {p.stem for p in FIXTURES.glob("*.json")}
    assert len(HAND_COUNTS) == 10


@pytest.mark.parametrize("name", sorted(HAND_COUNTS))
def test_complexity_matches_hand_count(name: str) -> None:
    n_params, n_indicators, n_conditions, depth = HAND_COUNTS[name]
    assert complexity(build(load(name))) == Complexity(
        n_params=n_params, n_indicators=n_indicators, n_conditions=n_conditions, depth=depth
    )


def test_zero_constant_counts_but_zero_lag_and_null_risk_do_not() -> None:
    data = load("minimal_price_vs_sma")
    base = complexity(build(data)).n_params
    data["exit"]["right"] = {"const": 0}
    data["indicators"][0]["params"]["period"] = 50
    assert complexity(build(data)).n_params == base + 1
    data["entry"]["left"]["lag"] = 0
    data["risk"] = {"stop_loss_pct": None, "take_profit_pct": None, "max_holding_days": None}
    assert complexity(build(data)).n_params == base + 1
    data["entry"]["left"]["lag"] = 3
    data["risk"]["take_profit_pct"] = 10
    assert complexity(build(data)).n_params == base + 3


def test_an_indicator_declared_twice_is_counted_twice() -> None:
    data = load("minimal_price_vs_sma")
    data["indicators"].append({**data["indicators"][0], "id": "again"})
    data["exit"]["right"]["ref"] = "again"
    measured = complexity(build(data))
    assert (measured.n_indicators, measured.n_params) == (2, 2)


# ----------------------------------------------------------------- slots, bounds


def test_field_bounds_match_the_documented_ranges() -> None:
    # docs/STRATEGY_SPEC.md section 3.
    assert field_bounds(PeriodParams1To400, "period") == (1, 400)
    assert field_bounds(PeriodParams2To100, "period") == (2, 100)
    assert field_bounds(PeriodParams5To400, "period") == (5, 400)
    assert field_bounds(MacdParams, "fast") == (2, 100)
    assert field_bounds(MacdParams, "slow") == (3, 400)
    assert field_bounds(MacdParams, "signal") == (2, 100)
    assert field_bounds(BBandsParams, "k") == (0.5, 4.0)
    assert field_bounds(RefOperand, "lag") == (0, 20)
    assert field_bounds(Risk, "stop_loss_pct") == (0.5, 50)
    assert field_bounds(Risk, "take_profit_pct") == (0.5, 200)
    assert field_bounds(Risk, "max_holding_days") == (1, 250)


def test_slots_of_the_doc_example_in_order() -> None:
    slots = numeric_slots(build(load("doc_example_rsi_trend_filter")))
    assert [(slot.path, slot.value) for slot in slots] == [
        (("indicators", 0, "params", "period"), 14),
        (("indicators", 1, "params", "period"), 200),
        (("entry", "args", 0, "right", "const"), 30.0),
        (("exit", "right", "const"), 55.0),
        (("risk", "stop_loss_pct"), 5.0),
        (("risk", "max_holding_days"), 20),
    ]


# ------------------------------------------------------------------ perturbation


def slot(value: int | float, low: float | None = None, high: float | None = None) -> NumericSlot:
    return NumericSlot(("x",), value, low, high)


def test_integers_round_away_from_the_original() -> None:
    # Hand arithmetic at 10%: 14 -> 12.6 and 15.4; 200 -> 180 and 220; 5 -> 4.5 and 5.5.
    assert perturbed_values(slot(14), 10) == [12, 16]
    assert perturbed_values(slot(200), 10) == [180, 220]
    assert perturbed_values(slot(20), 10) == [18, 22]  # not 23: 20 * 1.1 is exact here
    assert perturbed_values(slot(5), 10) == [4, 6]
    assert perturbed_values(slot(1), 10) == [0, 2]
    assert all(isinstance(v, int) for v in perturbed_values(slot(14), 10))


def test_floats_move_by_exactly_the_percentage() -> None:
    assert perturbed_values(slot(30.0), 10) == [27.0, 33.0]
    assert perturbed_values(slot(55.0), 10) == [49.5, 60.5]
    assert perturbed_values(slot(2.0), 10) == [1.8, 2.2]
    assert perturbed_values(slot(0.02), 10) == [0.018, 0.022]
    assert perturbed_values(slot(-2.0), 10) == [-2.2, -1.8]
    assert perturbed_values(slot(30.0), 25) == [22.5, 37.5]


def test_values_are_clipped_to_the_range_and_unchanged_ones_dropped() -> None:
    assert perturbed_values(slot(2, 2, 400), 10) == [3]  # 1 clips back to 2
    assert perturbed_values(slot(400, 2, 400), 10) == [360]  # 440 clips back to 400
    assert perturbed_values(slot(395, 2, 400), 10) == [355, 400]  # 435 clips to 400
    assert perturbed_values(slot(4.0, 0.5, 4.0), 10) == [3.6]
    assert perturbed_values(slot(0.5, 0.5, 4.0), 10) == [0.55]
    assert perturbed_values(slot(1, 0, 20), 10) == [0, 2]  # a lag may fall to 0
    assert perturbed_values(slot(0.0), 10) == []  # a zero constant cannot move
    with pytest.raises(ValueError, match="positive"):
        perturbed_values(slot(5), 0)


def test_perturbations_of_the_doc_example() -> None:
    spec = build(load("doc_example_rsi_trend_filter"))
    variants = perturbations(spec, 10)
    # Six free values, each moved down then up; the other five stay as they were.
    assert [slot_values(v) for v in variants] == [
        [12, 200, 30.0, 55.0, 5.0, 20],
        [16, 200, 30.0, 55.0, 5.0, 20],
        [14, 180, 30.0, 55.0, 5.0, 20],
        [14, 220, 30.0, 55.0, 5.0, 20],
        [14, 200, 27.0, 55.0, 5.0, 20],
        [14, 200, 33.0, 55.0, 5.0, 20],
        [14, 200, 30.0, 49.5, 5.0, 20],
        [14, 200, 30.0, 60.5, 5.0, 20],
        [14, 200, 30.0, 55.0, 4.5, 20],
        [14, 200, 30.0, 55.0, 5.5, 20],
        [14, 200, 30.0, 55.0, 5.0, 18],
        [14, 200, 30.0, 55.0, 5.0, 22],
    ]
    assert all(v.name == spec.name for v in variants)


def test_perturbation_that_breaks_validation_is_skipped() -> None:
    data = load("macd_long_short")
    data["indicators"] = [data["indicators"][0]]
    data["indicators"][0]["params"] = {"fast": 25, "slow": 26, "signal": 9}
    for field in ("entry", "exit", "short_entry", "short_exit"):
        data[field] = {"op": "gt", "left": {"ref": "line"}, "right": {"price": "close"}}
    variants = [slot_values(v) for v in perturbations(build(data), 10)]
    # fast 25 -> 22 or 28, slow 26 -> 23 or 29, signal 9 -> 8 or 10.
    # fast 28 with slow 26, and slow 23 with fast 25, break fast < slow and are skipped.
    assert variants == [[22, 26, 9], [25, 29, 9], [25, 26, 8], [25, 26, 10]]


def test_spec_with_one_parameter_at_its_lower_bound() -> None:
    data = load("minimal_price_vs_sma")
    data["indicators"][0]["params"]["period"] = 2
    assert [slot_values(v) for v in perturbations(build(data), 10)] == [[3]]


@settings(max_examples=200, deadline=None)
@given(spec_dicts())
def test_perturbations_stay_valid_and_differ_in_exactly_one_value(data: Spec) -> None:
    # T-S8.
    spec = build(data)
    original = numeric_slots(spec)
    assert len(original) == complexity(spec).n_params
    variants = perturbations(spec, 10)
    assert len(variants) <= 2 * len(original)
    for variant in variants:
        assert variant != spec
        assert spec_hash(variant) != spec_hash(spec)
        # Re-validating the variant from scratch confirms every value is in range.
        assert parse_and_validate(variant.model_dump_json()).reasons == []
        changed = [
            (before, after)
            for before, after in zip(original, numeric_slots_padded(variant, original), strict=True)
            if after is None or before.value != after.value
        ]
        assert len(changed) == 1
        before, after = changed[0]
        if after is not None:  # None: a lag fell to 0 and is no longer a free value
            assert type(after.value) is type(before.value)
            assert before.low is None or after.value >= before.low
            assert before.high is None or after.value <= before.high


def numeric_slots_padded(
    variant: StrategySpec, original: list[NumericSlot]
) -> list[NumericSlot | None]:
    """The variant's slots aligned to the original's paths; None where a slot vanished."""
    by_path = {slot.path: slot for slot in numeric_slots(variant)}
    assert set(by_path) <= {slot.path for slot in original}
    return [by_path.get(slot.path) for slot in original]
