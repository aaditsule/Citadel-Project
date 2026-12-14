"""Canonical form and spec hash (M2.2: T-S2, T-S3, T-S4)."""

from __future__ import annotations

import copy
import hashlib
import json
import re
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from alphaillusion.spec import (
    StrategySpec,
    canonical_json,
    parse_and_validate,
    spec_from_canonical,
    spec_hash,
)
from helpers.spec_strategies import spec_dicts

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "specs" / "valid"
VALID = sorted(FIXTURES.glob("*.json"))

Spec = dict[str, Any]


def load(name: str) -> Spec:
    data: Spec = json.loads((FIXTURES / f"{name}.json").read_text(encoding="utf-8"))
    return data


def build(data: Spec) -> StrategySpec:
    result = parse_and_validate(data)
    assert result.spec is not None, result.reasons
    return result.spec


def hash_of(data: Spec) -> str:
    return spec_hash(build(data))


def changed(data: Spec, change: Callable[[Spec], None]) -> Spec:
    out = copy.deepcopy(data)
    change(out)
    return out


# ---------------------------------------------------------------- canonical string

# Derived by hand from docs/STRATEGY_SPEC.md section 5 for the document's own example.
# The two `and` arguments sort with the price comparison first ('{"left":{"price"...'
# is below '{"left":{"ref"...'), so sma200 is used first and becomes i0; rsi14 is i1.
DOC_EXAMPLE_CANONICAL = (
    '{"direction":"long_only",'
    '"entry":{"args":['
    '{"left":{"price":"close"},"op":"gt","right":{"ref":"i0"}},'
    '{"left":{"ref":"i1"},"op":"lt","right":{"const":30}}'
    '],"op":"and"},'
    '"exit":{"left":{"ref":"i1"},"op":"gt","right":{"const":55}},'
    '"indicators":['
    '{"id":"i0","input":"close","params":{"period":200},"type":"sma"},'
    '{"id":"i1","input":"close","params":{"period":14},"type":"rsi"}'
    "],"
    '"risk":{"max_holding_days":20,"stop_loss_pct":5},'
    '"spec_version":1}'
)


def test_doc_example_canonical_json_matches_hand_derivation() -> None:
    spec = build(load("doc_example_rsi_trend_filter"))
    assert canonical_json(spec) == DOC_EXAMPLE_CANONICAL


def test_hash_is_first_16_hex_of_sha256_of_the_canonical_string() -> None:
    spec = build(load("doc_example_rsi_trend_filter"))
    expected = hashlib.sha256(DOC_EXAMPLE_CANONICAL.encode("utf-8")).hexdigest()[:16]
    assert spec_hash(spec) == expected
    assert re.fullmatch(r"[0-9a-f]{16}", spec_hash(spec))


def test_canonical_json_has_no_whitespace_name_or_description() -> None:
    for path in VALID:
        text = canonical_json(build(json.loads(path.read_text(encoding="utf-8"))))
        data = json.loads(text)
        assert "name" not in data
        assert "description" not in data
        assert text == json.dumps(data, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def test_numbers_use_shortest_round_trip_form() -> None:
    data = load("minimal_price_vs_sma")
    data["entry"] = {
        "op": "and",
        "args": [
            {"op": "gt", "left": {"price": "close"}, "right": {"const": value}}
            for value in (30.0, 2.5, -0.0, 1e-05, 0.1, 1e300)
        ],
    }
    data["exit"] = {"op": "gt", "left": {"ref": "ma"}, "right": {"const": -7}}
    consts = re.findall(r'"const":([^}]+)}', canonical_json(build(data)))
    assert sorted(consts) == sorted(["30", "2.5", "0", "1e-05", "0.1", "1e+300", "-7"])


def test_distinct_fixtures_have_distinct_hashes() -> None:
    hashes = {hash_of(json.loads(p.read_text(encoding="utf-8"))) for p in VALID}
    assert len(hashes) == len(VALID)


# --------------------------------------------------------------------------- T-S2

DOC = "doc_example_rsi_trend_filter"


def rename_ids(data: Spec, mapping: dict[str, str]) -> None:
    def visit(node: Any) -> None:
        if isinstance(node, dict):
            if "ref" in node:
                node["ref"] = mapping[node["ref"]]
            for value in node.values():
                visit(value)
        elif isinstance(node, list):
            for item in node:
                visit(item)

    for indicator in data["indicators"]:
        indicator["id"] = mapping[indicator["id"]]
    for key in ("entry", "exit", "short_entry", "short_exit"):
        visit(data.get(key))


def reverse_args(node: Any) -> None:
    if isinstance(node, dict):
        if "args" in node:
            node["args"].reverse()
        for value in node.values():
            reverse_args(value)
    elif isinstance(node, list):
        for item in node:
            reverse_args(item)


@pytest.mark.parametrize(
    "change",
    [
        lambda d: d.update(name="Something else entirely"),
        lambda d: d.update(description="A different description."),
        lambda d: d.pop("description"),
        lambda d: rename_ids(d, {"rsi14": "sma200", "sma200": "rsi14"}),  # names swapped
        lambda d: rename_ids(d, {"rsi14": "a", "sma200": "b"}),
        lambda d: d["entry"]["args"].reverse(),
        lambda d: d["indicators"].reverse(),
        lambda d: d["indicators"][0].pop("input"),  # the default input, left implicit
        lambda d: d["entry"]["args"][0]["left"].update(lag=0),  # the default lag, made explicit
        lambda d: d["entry"]["args"][0]["right"].update(const=30.0),  # 30 written as 30.0
        lambda d: d["risk"].pop("take_profit_pct"),  # a null member, left out
        lambda d: d.update(short_entry=None, short_exit=None),
    ],
    ids=[
        "name",
        "description",
        "no-description",
        "ids-swapped",
        "ids-renamed",
        "and-args-reversed",
        "indicators-reordered",
        "implicit-input",
        "explicit-zero-lag",
        "whole-float-const",
        "null-risk-member-omitted",
        "explicit-null-shorts",
    ],
)
def test_hash_is_invariant_to_presentation(change: Callable[[Spec], None]) -> None:
    original = load(DOC)
    variant = changed(original, change)
    assert json.dumps(variant) != json.dumps(original)  # the text differs...
    assert hash_of(variant) == hash_of(original)


def test_risk_of_all_nulls_equals_no_risk() -> None:
    data = load("minimal_price_vs_sma")
    nulls = {"stop_loss_pct": None, "take_profit_pct": None, "max_holding_days": None}
    assert hash_of({**data, "risk": nulls}) == hash_of(data)
    assert hash_of({**data, "risk": None}) == hash_of(data)
    assert hash_of({**data, "risk": {}}) == hash_of(data)


def test_nested_and_or_argument_order_does_not_matter() -> None:
    data = load("at_limits")
    variant = changed(data, reverse_args)
    assert variant != data
    assert hash_of(variant) == hash_of(data)


def test_indicators_with_equal_definitions_are_one_indicator() -> None:
    # D36: two ids for the same definition describe the same logic as one id.
    one = load("minimal_price_vs_sma")
    two = changed(one, lambda d: d["indicators"].append({**d["indicators"][0], "id": "again"}))
    two["exit"]["right"]["ref"] = "again"
    assert hash_of(two) == hash_of(one)
    assert len(json.loads(canonical_json(build(two)))["indicators"]) == 1


def test_atr_input_is_ignored() -> None:
    data = load("zscore_atr_not")
    variant = changed(data, lambda d: d["indicators"][1].update(input="open"))
    assert hash_of(variant) == hash_of(data)
    # ...but input matters for every other type.
    other = changed(data, lambda d: d["indicators"][0].update(input="open"))
    assert hash_of(other) != hash_of(data)


# --------------------------------------------------------------------------- T-S3


@pytest.mark.parametrize(
    "change",
    [
        lambda d: d["indicators"][0]["params"].update(period=15),
        lambda d: d["indicators"][1]["params"].update(period=199),
        lambda d: d["indicators"][1].update(type="ema"),
        lambda d: d["indicators"][0].update(input="open"),
        lambda d: d["entry"]["args"][0]["right"].update(const=31),
        lambda d: d["exit"]["right"].update(const=55.5),
        lambda d: d["entry"]["args"][0].update(op="le"),
        lambda d: d["exit"].update(op="cross_above"),
        lambda d: d["entry"].update(op="or"),
        lambda d: d["entry"]["args"][0]["left"].update(lag=1),
        lambda d: d["entry"]["args"][1]["left"].update(price="open"),
        lambda d: d["entry"]["args"][1].update(left={"ref": "sma200"}, right={"price": "close"}),
        lambda d: d.update(exit={"op": "not", "arg": d["exit"]}),
        lambda d: d.update(entry=d["exit"], exit=d["entry"]),
        lambda d: d["risk"].update(stop_loss_pct=6),
        lambda d: d["risk"].update(take_profit_pct=10),
        lambda d: d["risk"].update(max_holding_days=None),
        lambda d: d.pop("risk"),
    ],
    ids=[
        "rsi-period",
        "sma-period",
        "indicator-type",
        "indicator-input",
        "entry-constant",
        "exit-constant",
        "comparison-op",
        "cross-op",
        "and-to-or",
        "lag",
        "price-field",
        "operands-swapped",
        "negated",
        "entry-and-exit-swapped",
        "stop-loss",
        "take-profit-added",
        "max-holding-removed",
        "risk-removed",
    ],
)
def test_hash_changes_with_the_logic(change: Callable[[Spec], None]) -> None:
    original = load(DOC)
    assert hash_of(changed(original, change)) != hash_of(original)


def test_hash_changes_with_direction_and_short_conditions() -> None:
    data = load("macd_long_short")
    long_only = changed(data, lambda d: d.update(direction="long_only"))
    del long_only["short_entry"], long_only["short_exit"]
    long_only["exit"]["left"]["ref"] = "hist"
    swapped = changed(
        data, lambda d: d.update(short_entry=d["short_exit"], short_exit=d["short_entry"])
    )
    assert len({hash_of(data), hash_of(long_only), hash_of(swapped)}) == 3


def test_hash_changes_with_indicator_output_and_macd_params() -> None:
    data = load("macd_long_short")
    base = hash_of(data)
    assert hash_of(changed(data, lambda d: d["indicators"][0].update(output="hist"))) != base
    assert hash_of(changed(data, lambda d: d["indicators"][0]["params"].update(signal=10))) != base
    bb = load("bbands_volume")
    assert hash_of(changed(bb, lambda d: d["indicators"][2]["params"].update(k=0.75))) != hash_of(
        bb
    )


# ------------------------------------------------------- T-S4 and property forms


@pytest.mark.parametrize("path", VALID, ids=lambda p: p.stem)
def test_fixture_round_trips_through_canonical_json(path: Path) -> None:
    spec = build(json.loads(path.read_text(encoding="utf-8")))
    again = spec_from_canonical(canonical_json(spec))
    assert canonical_json(again) == canonical_json(spec)
    assert spec_hash(again) == spec_hash(spec)


def test_spec_from_canonical_rejects_non_specs() -> None:
    with pytest.raises(ValueError, match="not a canonical spec"):
        spec_from_canonical('{"spec_version":1}')
    with pytest.raises(ValueError, match="must be an object"):
        spec_from_canonical("[]")


@settings(max_examples=200, deadline=None)
@given(spec_dicts())
def test_generated_specs_are_valid(data: Spec) -> None:
    assert parse_and_validate(data).reasons == []


@settings(max_examples=300, deadline=None)
@given(spec_dicts())
def test_canonical_json_round_trips(data: Spec) -> None:
    # T-S4.
    spec = build(data)
    text = canonical_json(spec)
    again = spec_from_canonical(text)
    assert canonical_json(again) == text
    assert spec_hash(again) == spec_hash(spec)


@settings(max_examples=300, deadline=None)
@given(spec_dicts(), st.randoms(use_true_random=False), st.text(min_size=1, max_size=20))
def test_hash_is_invariant_to_shuffles_and_renames(data: Spec, rng: Any, name: str) -> None:
    # T-S2 as a property: rename every id, shuffle every and/or and the indicator list.
    variant = copy.deepcopy(data)
    ids = [indicator["id"] for indicator in variant["indicators"]]
    new_ids = [f"renamed_{n}" for n in range(len(ids))]
    rng.shuffle(new_ids)
    rename_ids(variant, dict(zip(ids, new_ids, strict=True)))

    def shuffle_args(node: Any) -> None:
        if isinstance(node, dict):
            if "args" in node:
                rng.shuffle(node["args"])
            for value in node.values():
                shuffle_args(value)
        elif isinstance(node, list):
            for item in node:
                shuffle_args(item)

    shuffle_args(variant)
    rng.shuffle(variant["indicators"])
    variant["name"] = name
    assert hash_of(variant) == hash_of(data)
