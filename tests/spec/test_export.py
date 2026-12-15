"""JSON Schema export (M2.4: T-S7) and the `alpha spec` commands."""

from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st
from jsonschema import Draft202012Validator
from pydantic import ValidationError
from typer.testing import CliRunner

from alphaillusion.cli import app
from alphaillusion.spec import StrategySpec, export_json_schema, json_schema, parse_and_validate
from alphaillusion.spec.export import DEFAULT_SCHEMA_PATH, json_schema_text
from alphaillusion.spec.validation import Reason
from helpers.spec_strategies import spec_dicts

REPO_ROOT = Path(__file__).resolve().parents[2]
FIXTURES = REPO_ROOT / "tests" / "fixtures" / "specs"
VALID = sorted((FIXTURES / "valid").glob("*.json"))
INVALID = sorted((FIXTURES / "invalid").glob("*.json"))
COMMITTED_SCHEMA = REPO_ROOT / DEFAULT_SCHEMA_PATH

PARSE_REASONS = {Reason.NOT_JSON, Reason.DUPLICATE_KEY}
SEMANTIC_REASONS = {
    Reason.DUPLICATE_INDICATOR_ID,
    Reason.UNKNOWN_REF,
    Reason.UNUSED_INDICATOR,
    Reason.MACD_FAST_NOT_BELOW_SLOW,
    Reason.CONST_COMPARISON,
    Reason.DEPTH_EXCEEDED,
    Reason.TOO_MANY_COMPARISONS,
    Reason.MISSING_SHORT_CONDITION,
    Reason.UNEXPECTED_SHORT_CONDITION,
}

VALIDATOR = Draft202012Validator(json_schema())
runner = CliRunner()


def schema_accepts(data: Any) -> bool:
    return VALIDATOR.is_valid(data)


def model_accepts(data: Any) -> bool:
    """The schema stage alone: does the pydantic model build?"""
    try:
        StrategySpec.model_validate(data)
    except ValidationError:
        return False
    return True


def reason_of(path: Path) -> str:
    return path.stem.split("__")[0]


# ------------------------------------------------------------------ the artefact


def test_schema_is_itself_a_valid_draft_2020_12_schema() -> None:
    Draft202012Validator.check_schema(json_schema())
    assert json_schema()["$schema"] == "https://json-schema.org/draft/2020-12/schema"


def test_committed_schema_file_is_current() -> None:
    # If this fails, run `alpha spec export-schema` and commit the result. After the
    # first LLM pool exists a change here is a change to the prompt (STRATEGY_SPEC 11).
    assert COMMITTED_SCHEMA.read_bytes() == json_schema_text().encode("utf-8")


def test_export_writes_the_same_bytes_every_time(tmp_path: Path) -> None:
    export_json_schema(tmp_path / "a" / "schema.json")
    export_json_schema(tmp_path / "b.json")
    first = (tmp_path / "a" / "schema.json").read_bytes()
    assert first == (tmp_path / "b.json").read_bytes()
    assert b"\r" not in first
    assert first.endswith(b"}\n")


def test_schema_uses_only_standard_keywords_for_ranges() -> None:
    text = json_schema_text()
    assert '"minimum"' in text
    assert '"maximum"' in text
    for stray in ('"ge":', '"le":', '"gt":', '"lt":', '"discriminator"', '"title": "Period'):
        assert stray not in text
    # Line breaks inside a description would come from source-code wrapping.
    for description in _descriptions(json_schema()):
        assert all(line.strip() for line in description.split("\n\n"))
        assert "\n" not in description.replace("\n\n", "")


def _descriptions(node: Any) -> list[str]:
    found: list[str] = []
    if isinstance(node, dict):
        for key, value in node.items():
            if key == "description" and isinstance(value, str):
                found.append(value)
            else:
                found.extend(_descriptions(value))
    elif isinstance(node, list):
        for item in node:
            found.extend(_descriptions(item))
    return found


def test_schema_states_the_documented_ranges() -> None:
    # docs/STRATEGY_SPEC.md section 3.
    defs = json_schema()["$defs"]

    def bounds(model: str, field: str) -> tuple[float, float]:
        prop = defs[model]["properties"][field]
        prop = prop["anyOf"][0] if "anyOf" in prop else prop
        return prop["minimum"], prop["maximum"]

    assert bounds("PeriodParams2To400", "period") == (2, 400)
    assert bounds("PeriodParams2To100", "period") == (2, 100)
    assert bounds("PeriodParams1To400", "period") == (1, 400)
    assert bounds("PeriodParams5To400", "period") == (5, 400)
    assert bounds("MacdParams", "fast") == (2, 100)
    assert bounds("MacdParams", "slow") == (3, 400)
    assert bounds("MacdParams", "signal") == (2, 100)
    assert bounds("BBandsParams", "k") == (0.5, 4.0)
    assert bounds("RefOperand", "lag") == (0, 20)
    assert bounds("PriceOperand", "lag") == (0, 20)
    assert bounds("Risk", "stop_loss_pct") == (0.5, 50)
    assert bounds("Risk", "take_profit_pct") == (0.5, 200)
    assert bounds("Risk", "max_holding_days") == (1, 250)
    top = json_schema()["properties"]
    assert (top["name"]["minLength"], top["name"]["maxLength"]) == (1, 80)
    assert top["description"]["anyOf"][0]["maxLength"] == 300
    assert (top["indicators"]["minItems"], top["indicators"]["maxItems"]) == (1, 8)
    args = defs["Logical"]["properties"]["args"]
    assert (args["minItems"], args["maxItems"]) == (2, 6)


# --------------------------------------------------------------------------- T-S7


@pytest.mark.parametrize("path", VALID, ids=lambda p: p.stem)
def test_schema_accepts_every_valid_fixture(path: Path) -> None:
    data = json.loads(path.read_text(encoding="utf-8"))
    errors = [e.message for e in VALIDATOR.iter_errors(data)]
    assert errors == []
    assert model_accepts(data)


JSON_INVALID = [p for p in INVALID if reason_of(p) not in PARSE_REASONS]


@pytest.mark.parametrize("path", JSON_INVALID, ids=lambda p: p.stem)
def test_schema_and_model_agree_on_every_invalid_fixture(path: Path) -> None:
    data = json.loads(path.read_text(encoding="utf-8"))
    # A fixture that breaks only a whole-spec rule passes the schema stage in both;
    # every other one is rejected by both.
    expected = reason_of(path) in SEMANTIC_REASONS
    assert model_accepts(data) is expected
    assert schema_accepts(data) is expected


def test_fixture_split_covers_every_reason() -> None:
    schema_stage = {reason_of(p) for p in JSON_INVALID} - SEMANTIC_REASONS
    assert schema_stage | SEMANTIC_REASONS | PARSE_REASONS == set(Reason)
    assert len(schema_stage) == 12


@settings(max_examples=200, deadline=None)
@given(spec_dicts())
def test_schema_accepts_generated_valid_specs(data: dict[str, Any]) -> None:
    assert parse_and_validate(data).valid
    assert schema_accepts(data)


_JUNK = st.one_of(
    st.none(),
    st.booleans(),
    st.integers(-5, 500),
    st.floats(-5, 500, allow_nan=False),
    st.sampled_from(["", "close", "volume", "sma", "and", "x" * 400, "14"]),
    st.just([]),
    st.just({}),
)


def _paths(node: Any, prefix: tuple[Any, ...] = ()) -> list[tuple[Any, ...]]:
    out = [prefix] if prefix else []
    if isinstance(node, dict):
        for key, value in node.items():
            out.extend(_paths(value, (*prefix, key)))
    elif isinstance(node, list):
        for n, value in enumerate(node):
            out.extend(_paths(value, (*prefix, n)))
    return out


@settings(max_examples=500, deadline=None)
@given(spec_dicts(), st.data())
def test_schema_and_model_agree_on_mutated_specs(data: dict[str, Any], draw: st.DataObject) -> None:
    # T-S7 beyond the fixtures: replace, delete or add one thing anywhere in a valid
    # spec, and the exported schema and the pydantic model must give the same verdict.
    mutated = copy.deepcopy(data)
    path = draw.draw(st.sampled_from(_paths(mutated)))
    parent: Any = mutated
    for key in path[:-1]:
        parent = parent[key]
    action = draw.draw(st.sampled_from(["replace", "delete", "add"]))
    if action == "replace":
        parent[path[-1]] = draw.draw(_JUNK)
    elif action == "delete":
        del parent[path[-1]]
    elif isinstance(parent, dict):
        parent["extra"] = draw.draw(_JUNK)
    else:
        parent.append(draw.draw(_JUNK))
    assert schema_accepts(mutated) is model_accepts(mutated)


# ---------------------------------------------------------------------------- CLI


def test_cli_validate_prints_hash_and_complexity() -> None:
    path = FIXTURES / "valid" / "doc_example_rsi_trend_filter.json"
    result = runner.invoke(app, ["spec", "validate", str(path)])
    assert result.exit_code == 0
    lines = [line.split() for line in result.output.splitlines()]
    assert lines[0] == ["valid"]
    values = dict(lines[1:])
    assert len(values["spec_hash"]) == 16
    # The hand counts of T-S5 for this fixture.
    assert (values["n_params"], values["n_indicators"]) == ("6", "2")
    assert (values["n_conditions"], values["depth"]) == ("3", "2")


def test_cli_validate_reports_reasons_and_exits_non_zero(tmp_path: Path) -> None:
    path = FIXTURES / "invalid" / "unknown_ref__typo.json"
    result = runner.invoke(app, ["spec", "validate", str(path)])
    assert result.exit_code == 1
    assert result.output.split() == ["invalid", "unknown_ref"]
    missing = runner.invoke(app, ["spec", "validate", str(tmp_path / "absent.json")])
    assert missing.exit_code == 1


def test_cli_export_schema_writes_the_schema(tmp_path: Path) -> None:
    out = tmp_path / "schema.json"
    result = runner.invoke(app, ["spec", "export-schema", "--out", str(out)])
    assert result.exit_code == 0
    assert out.read_bytes() == COMMITTED_SCHEMA.read_bytes()
