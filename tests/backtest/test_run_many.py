"""Many strategies at once (M4.6: T-B10)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from alphaillusion.backtest import (
    BacktestResult,
    CostModel,
    compute_indicator,
    market,
    run_backtest,
    run_many,
)
from alphaillusion.backtest.engine import _split
from alphaillusion.backtest.market import Market
from alphaillusion.config import load_config
from alphaillusion.config.models import Era
from alphaillusion.spec import StrategySpec, parse_and_validate
from helpers.bars import random_bars
from helpers.spec_strategies import spec_dicts

ROOT = Path(__file__).resolve().parents[2]
VALID = sorted((ROOT / "tests" / "fixtures" / "specs" / "valid").glob("*.json"))
KINDS: list[Any] = ["index", "stock", "future"]
BARS = random_bars(900)
DAYS = [d.date() for d in BARS["ts"]]
ERA = Era(in_sample=(DAYS[300], DAYS[699]), oos=(DAYS[700], DAYS[899]))


def costs(kind: str, profile: str = "realistic") -> CostModel:
    loaded = load_config(ROOT / "configs" / "costs.yaml").costs
    assert loaded is not None
    return CostModel.from_config(loaded, profile, kind)


def parsed(raw: Any) -> StrategySpec:
    result = parse_and_validate(raw)
    assert result.spec is not None, result.reasons
    return result.spec


FIXTURE_SPECS = [parsed(path.read_text("utf-8")) for path in VALID]


def assert_same(got: list[BacktestResult], want: list[BacktestResult]) -> None:
    """Equal to the last bit, arrays included."""
    assert len(got) == len(want)
    for a, b in zip(got, want, strict=True):
        for name in ("returns", "positions"):
            x, y = getattr(a, name), getattr(b, name)
            assert (x is None) == (y is None)
            if x is not None:
                assert x.dtype == y.dtype
                np.testing.assert_array_equal(x, y)
        arrays = {"returns", "positions"}
        assert a.model_dump(exclude=arrays) == b.model_dump(exclude=arrays)


def one_by_one(specs: list[StrategySpec], kind: Any) -> list[BacktestResult]:
    return [run_backtest(spec, BARS, ERA, costs(kind), kind) for spec in specs]


@pytest.mark.parametrize("kind", KINDS)
def test_equals_one_by_one_for_the_fixture_specs(kind: Any) -> None:  # T-B10
    specs = [*FIXTURE_SPECS, *reversed(FIXTURE_SPECS)]  # everything twice: cold and cached
    assert_same(run_many(specs, BARS, ERA, costs(kind), kind), one_by_one(specs, kind))


@settings(max_examples=40, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(raws=st.lists(spec_dicts(), min_size=1, max_size=6), kind=st.sampled_from(KINDS))
def test_equals_one_by_one_for_random_specs(raws: list[Any], kind: Any) -> None:  # T-B10
    specs = [parsed(raw) for raw in raws]
    assert_same(run_many(specs, BARS, ERA, costs(kind), kind), one_by_one(specs, kind))


def test_equals_one_by_one_over_processes() -> None:  # T-B10
    specs = [*FIXTURE_SPECS, *FIXTURE_SPECS[:2]]
    got = run_many(specs, BARS, ERA, costs("index"), "index", workers=3)
    assert_same(got, one_by_one(specs, "index"))


def test_an_error_in_a_process_reaches_the_caller() -> None:
    with pytest.raises(ValueError, match="do not cover"):
        run_many(FIXTURE_SPECS[:2], BARS.iloc[:300], ERA, costs("index"), "index", workers=2)


def test_no_specs_and_bad_workers() -> None:
    assert run_many([], BARS, ERA, costs("index"), "index", workers=0) == []
    with pytest.raises(ValueError, match="negative"):
        run_many([], BARS, ERA, costs("index"), "index", workers=-1)


@pytest.mark.parametrize(("n", "parts"), [(1, 1), (7, 3), (12, 12), (10_000, 12)])
def test_split_keeps_every_item_in_order(n: int, parts: int) -> None:
    pieces = [list(range(n))[part] for part in _split(n, parts)]
    assert [i for piece in pieces for i in piece] == list(range(n))
    assert len(pieces) == parts
    assert max(map(len, pieces)) - min(map(len, pieces)) <= 1


def indicators(*defs: dict[str, Any]) -> list[Any]:
    price = {"left": {"price": "close"}, "right": {"const": 0}}
    return [
        parsed(
            {
                "spec_version": 1,
                "name": "one",
                "direction": "long_only",
                "indicators": [{"id": f"x{i}", **d}],
                "entry": {"op": "gt", "left": {"ref": f"x{i}"}, "right": {"const": 0}},
                "exit": {"op": "lt", **price},
            }
        ).indicators[0]
        for i, d in enumerate(defs)
    ]


def test_an_indicator_is_computed_once_per_definition(monkeypatch: pytest.MonkeyPatch) -> None:
    computed: list[str] = []

    def counting(bars: Any, ind: Any) -> Any:
        computed.append(json.dumps(ind.model_dump(exclude={"id"})))
        return compute_indicator(bars, ind)

    monkeypatch.setattr(market, "compute_indicator", counting)
    bands = {"type": "bbands", "params": {"period": 20, "k": 2}}
    different: list[dict[str, Any]] = [
        {"type": "sma", "params": {"period": 20}},
        {"type": "ema", "params": {"period": 20}},
        {"type": "sma", "params": {"period": 21}},
        {"type": "sma", "input": "open", "params": {"period": 20}},
        {**bands, "output": "upper"},
        {**bands, "output": "lower"},
        {**bands, "output": "upper", "params": {"period": 20, "k": 2.5}},
        {"type": "macd", "params": {"fast": 5, "slow": 20, "signal": 9}, "output": "line"},
        {"type": "macd", "params": {"fast": 5, "slow": 20, "signal": 9}, "output": "hist"},
    ]
    shared = Market(BARS)
    wanted = indicators(*different, *different)  # the second half has other ids
    for ind in wanted:
        np.testing.assert_array_equal(shared.indicator(ind), compute_indicator(BARS, ind))
    assert len(computed) == len(set(computed)) == len(different)


def test_shared_arrays_cannot_be_changed() -> None:
    shared = Market(BARS)
    (sma,) = indicators({"type": "sma", "params": {"period": 5}})
    window = shared.window(ERA.in_sample)
    for values in (shared.prices["close"], shared.indicator(sma), shared.benchmark(window)):
        with pytest.raises(ValueError, match="read-only"):
            values[0] = 1.0
