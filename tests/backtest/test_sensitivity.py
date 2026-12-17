"""Parameter sensitivity (M4.8; docs/SDD.md section 6.4, D57)."""

from __future__ import annotations

import math
import statistics
from pathlib import Path
from typing import Any

import pytest

from alphaillusion.backtest import CostModel, compute_indicator, param_sensitivities, run_backtest
from alphaillusion.config import load_config
from alphaillusion.config.models import Era
from alphaillusion.spec import StrategySpec, parse_and_validate
from helpers.bars import random_bars, shocked

ROOT = Path(__file__).resolve().parents[2]
BARS = random_bars(900)
DAYS = [d.date() for d in BARS["ts"]]
ERA = Era(in_sample=(DAYS[300], DAYS[699]), oos=(DAYS[700], DAYS[899]))


def realistic() -> CostModel:
    loaded = load_config(ROOT / "configs" / "costs.yaml").costs
    assert loaded is not None
    return CostModel.from_config(loaded, "realistic", "index")


COSTS = realistic()


def parsed(raw: Any) -> StrategySpec:
    result = parse_and_validate(raw)
    assert result.spec is not None, result.reasons
    return result.spec


def above_mean(period: int, **extra: Any) -> StrategySpec:
    sides = {"left": {"price": "close"}, "right": {"ref": "m"}}
    return parsed(
        {
            "spec_version": 1,
            "name": "above its mean",
            "direction": "long_only",
            "indicators": [{"id": "m", "type": "sma", "params": {"period": period}}],
            "entry": {"op": "gt", **sides},
            "exit": {"op": "lt", **sides},
            **extra,
        }
    )


def rsi_below(entry: float, period: int = 14) -> StrategySpec:
    return above_mean(
        2,
        indicators=[{"id": "m", "type": "rsi", "params": {"period": period}}],
        entry={"op": "lt", "left": {"ref": "m"}, "right": {"const": entry}},
        exit={"op": "gt", "left": {"ref": "m"}, "right": {"price": "close"}},
        risk={"max_holding_days": 10},
    )


def sensitivity(spec: StrategySpec, bars: Any = BARS, era: Era = ERA) -> float | None:
    (value,) = param_sensitivities([spec], bars, era, COSTS, "index", 10)
    return value


def sharpe(spec: StrategySpec) -> float:
    result = run_backtest(spec, BARS, ERA, COSTS, "index")
    assert result.is_stats is not None
    assert result.is_stats.sharpe is not None
    return result.is_stats.sharpe


def test_fixture_spec_with_its_variants_written_out() -> None:
    """One parameter: 20 moves to 18 and 22. Of two values a and b the sample standard
    deviation is |a - b| / sqrt(2)."""
    a, b = sharpe(above_mean(18)), sharpe(above_mean(22))
    assert a != b
    assert sensitivity(above_mean(20)) == pytest.approx(abs(a - b) / math.sqrt(2), rel=1e-12)


def test_every_value_moves_on_its_own() -> None:
    """30 and a holding limit of 10 days: 27, 33, 9 and 11, with the other as it was."""
    variants = [
        above_mean(27, risk={"max_holding_days": 10}),
        above_mean(33, risk={"max_holding_days": 10}),
        above_mean(30, risk={"max_holding_days": 9}),
        above_mean(30, risk={"max_holding_days": 11}),
    ]
    expected = statistics.stdev([sharpe(v) for v in variants])
    got = sensitivity(above_mean(30, risk={"max_holding_days": 10}))
    assert got == pytest.approx(expected, rel=1e-12)


def lowest_rsi() -> float:
    """A level that the 14-day RSI goes below in sample, but not by a tenth."""
    values = compute_indicator(BARS, rsi_below(30).indicators[0])[300:700]
    return float(values.min()) * 1.05


def test_a_variant_without_trades_counts_as_zero() -> None:
    level = lowest_rsi()
    spec = rsi_below(level)
    assert run_backtest(spec, BARS, ERA, COSTS, "index").status == "ok"
    less = rsi_below(float(f"{level * 0.9:.12g}"))
    assert run_backtest(less, BARS, ERA, COSTS, "index").status == "no_trades"

    def or_zero(variant: StrategySpec) -> float:
        result = run_backtest(variant, BARS, ERA, COSTS, "index")
        return 0.0 if result.status == "no_trades" else sharpe(variant)

    def holding(days: int) -> StrategySpec:
        raw = spec.model_dump()
        return parsed(raw | {"risk": {"max_holding_days": days}})

    variants = [
        rsi_below(level, period=12),
        rsi_below(level, period=16),
        less,
        rsi_below(float(f"{level * 1.1:.12g}")),
        holding(9),
        holding(11),
    ]
    expected = statistics.stdev([or_zero(v) for v in variants])
    assert sensitivity(spec) == pytest.approx(expected, rel=1e-12)


def test_no_value_for_a_strategy_that_is_not_ok() -> None:
    never = above_mean(20, entry={"op": "lt", "left": {"price": "close"}, "right": {"const": 0}})
    volume = above_mean(
        20, indicators=[{"id": "m", "type": "sma", "input": "volume", "params": {"period": 20}}]
    )
    got = param_sensitivities([never, above_mean(20), volume], BARS, ERA, COSTS, "index", 10)
    assert got[0] is None
    assert got[1] is not None
    assert got[2] is None


def test_no_value_with_fewer_than_two_variants() -> None:
    assert sensitivity(above_mean(2)) is None  # 2 is the shortest period, so only 3 is left


def test_a_variant_that_is_not_applicable_is_left_out() -> None:
    """With 100 bars up to the end of the window, periods of 100 and 90 work and 110 does
    not. One variant is left, which has no spread."""
    bars = BARS.iloc[:120]
    era = Era(in_sample=(DAYS[0], DAYS[99]), oos=(DAYS[100], DAYS[119]))
    for period, status in ((90, "ok"), (95, "ok"), (105, "not_applicable")):
        result = run_backtest(above_mean(period), bars, era, COSTS, "index")
        if status == "not_applicable":
            assert result.status == status
        else:
            assert result.status != "not_applicable"
    assert sensitivity(above_mean(95), bars, era) is None


def test_out_of_sample_bars_are_not_used() -> None:
    spec = above_mean(20)
    assert sensitivity(spec, shocked(BARS, 699)) == sensitivity(spec)
    assert sensitivity(spec, BARS.iloc[:700]) == sensitivity(spec)


def test_many_equal_one_by_one() -> None:
    files = sorted((ROOT / "tests" / "fixtures" / "specs" / "valid").glob("*.json"))
    specs = [parsed(path.read_text("utf-8")) for path in files]
    together = param_sensitivities(specs, BARS, ERA, COSTS, "index", 10)
    assert together == [sensitivity(spec) for spec in specs]
    assert sum(value is not None for value in together) >= 5
