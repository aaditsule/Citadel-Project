"""Validation rules of the costs, grid and llm sections (M0.2)."""

from __future__ import annotations

import copy
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from alphaillusion.config import ConfigError, load_config, load_raw
from alphaillusion.config.models import CostsConfig, GridConfig, LLMConfig, RangeSpec

CONFIGS = Path(__file__).resolve().parents[2] / "configs"


@pytest.fixture
def llm_raw() -> dict[str, Any]:
    raw: dict[str, Any] = copy.deepcopy(load_raw(CONFIGS / "llm.yaml")["llm"])
    return raw


@pytest.fixture
def costs_raw() -> dict[str, Any]:
    raw: dict[str, Any] = copy.deepcopy(load_raw(CONFIGS / "costs.yaml")["costs"])
    return raw


# --------------------------------------------------------------------------- grid


def test_range_values_integer() -> None:
    # range: [first, last, step], both ends included (CONFIG.md section 7).
    values = RangeSpec(range=(5, 50, 5)).values()
    assert values == [5, 10, 15, 20, 25, 30, 35, 40, 45, 50]
    assert all(isinstance(v, int) for v in values)


def test_range_values_fractional_step_has_no_float_drift() -> None:
    assert RangeSpec(range=(1.0, 3.0, 0.25)).values() == [
        1.0, 1.25, 1.5, 1.75, 2.0, 2.25, 2.5, 2.75, 3.0,
    ]  # fmt: skip
    assert RangeSpec(range=(0.1, 0.5, 0.1)).values() == [0.1, 0.2, 0.3, 0.4, 0.5]


def test_range_single_value() -> None:
    assert RangeSpec(range=(7, 7, 1)).values() == [7]


@pytest.mark.parametrize("bad", [(5, 52, 5), (5, 50, 0), (5, 50, -5), (50, 5, 5)])
def test_range_rejects_inconsistent_bounds(bad: tuple[int, int, int]) -> None:
    with pytest.raises(ValidationError):
        RangeSpec(range=bad)


def test_documented_grid_sizes() -> None:
    # Expected counts are the ones stated in docs/CONFIG.md section 7 and D23.
    grid = load_config(CONFIGS / "grid.yaml").grid
    assert grid is not None
    assert grid.family_sizes() == {
        "sma_cross": 250,
        "ema_cross": 250,
        "price_vs_ma": 80,
        "rsi_revert": 392,
        "bb_revert": 171,
        "donchian": 400,
        "roc_mom": 400,
        "macd_cross": 384,
    }
    assert grid.n_base_combinations() == 2327
    assert grid.risk_overlay.n_combinations() == 6
    assert grid.full_size() == 13962
    assert grid.target_size == 9000


def test_grid_rejects_unknown_family_and_duplicate_values() -> None:
    raw = load_raw(CONFIGS / "grid.yaml")["grid"]
    with pytest.raises(ValidationError, match="made_up"):
        GridConfig.model_validate({**raw, "families": {"made_up": {"p": [1, 2]}}})
    with pytest.raises(ValidationError, match="duplicates"):
        GridConfig.model_validate({**raw, "families": {"price_vs_ma": {"period": [5, 5]}}})


# ---------------------------------------------------------------------------- llm


def test_committed_llm_config_is_unpinned_and_generation_refuses_it() -> None:
    llm = load_config(CONFIGS / "llm.yaml").llm
    assert llm is not None
    assert len(llm.unpinned_reasons()) == 6  # model and training_cutoff for three providers
    with pytest.raises(ConfigError, match="not pinned"):
        llm.require_pinned()


def test_pinned_llm_config_passes(llm_raw: dict[str, Any]) -> None:
    for m in llm_raw["models"]:
        m["model"] = "example-model-20260101"
        m["training_cutoff"] = "2025-06"
    LLMConfig.model_validate(llm_raw).require_pinned()


def test_placeholder_training_cutoff_is_rejected(llm_raw: dict[str, Any]) -> None:
    # T-G12 (D32).
    for m in llm_raw["models"]:
        m["model"] = "example-model-20260101"
        m["training_cutoff"] = "2025-06"
    llm_raw["models"][1]["training_cutoff"] = "<enter at pilot>"
    with pytest.raises(ConfigError, match=r"openai: `training_cutoff` is a placeholder"):
        LLMConfig.model_validate(llm_raw).require_pinned()


def test_model_alias_is_rejected(llm_raw: dict[str, Any]) -> None:
    for m in llm_raw["models"]:
        m["model"] = "example-model-latest"
        m["training_cutoff"] = "2025-06"
    with pytest.raises(ConfigError, match="is an alias"):
        LLMConfig.model_validate(llm_raw).require_pinned()


def test_mixed_structured_output_is_rejected(llm_raw: dict[str, Any]) -> None:
    # T-G12 (D31).
    llm_raw["models"][0]["structured_output"] = True
    with pytest.raises(ValidationError, match="structured_output"):
        LLMConfig.model_validate(llm_raw)


def test_leakage_check_must_match_a_named_cell(llm_raw: dict[str, Any]) -> None:
    llm_raw["leakage_check"]["temperature"] = 0.5
    with pytest.raises(ValidationError, match=r"leakage_check\.temperature"):
        LLMConfig.model_validate(llm_raw)


# -------------------------------------------------------------------------- costs


def test_cost_profiles_parse(costs_raw: dict[str, Any]) -> None:
    costs = CostsConfig.model_validate(costs_raw)
    assert not costs.profiles["none"].enabled
    realistic = costs.profiles["realistic"]
    assert realistic.equity_delivery is not None
    assert realistic.index_futures is not None
    assert realistic.equity_delivery.brokerage == 0.0
    assert realistic.equity_delivery.roll_cost_bps_per_month == 0.0
    assert realistic.index_futures.roll_cost_bps_per_month == 2
    assert (costs.profiles["low"].inherit, costs.profiles["low"].slippage_multiplier) == (
        "realistic",
        0.5,
    )
    assert costs.profiles["high"].slippage_multiplier == 3.0


def test_cost_profile_inheriting_unknown_profile_is_rejected(costs_raw: dict[str, Any]) -> None:
    costs_raw["profiles"]["low"]["inherit"] = "missing"
    with pytest.raises(ValidationError, match="inherits unknown profile 'missing'"):
        CostsConfig.model_validate(costs_raw)


def test_cost_profile_cannot_inherit_a_profile_without_rates(costs_raw: dict[str, Any]) -> None:
    costs_raw["profiles"]["low"]["inherit"] = "none"
    with pytest.raises(ValidationError, match="must inherit a profile that defines segment rates"):
        CostsConfig.model_validate(costs_raw)


def test_enabled_cost_profile_needs_both_segments(costs_raw: dict[str, Any]) -> None:
    del costs_raw["profiles"]["realistic"]["index_futures"]
    with pytest.raises(ValidationError, match="needs `inherit`"):
        CostsConfig.model_validate(costs_raw)


def test_unknown_cost_component_is_rejected(costs_raw: dict[str, Any]) -> None:
    costs_raw["profiles"]["realistic"]["equity_delivery"]["dp_charge"] = 0.0
    with pytest.raises(ValidationError, match="dp_charge"):
        CostsConfig.model_validate(costs_raw)
