"""Conditions to signals (M4.2: T-B3, T-B4, and the rules of D51)."""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from alphaillusion.backtest.indicators import compute_indicator
from alphaillusion.backtest.signals import Signals, compute_signals, signal_warmup
from alphaillusion.spec import StrategySpec, parse_and_validate
from helpers.bars import closes, random_bars, shocked
from helpers.spec_strategies import spec_dicts

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "specs" / "valid"
BARS = random_bars(1200)
NAMES = ("entry", "exit", "short_entry", "short_exit")


def parsed(raw: dict[str, Any] | str) -> StrategySpec:
    result = parse_and_validate(raw)
    assert result.spec is not None, result.reasons
    return result.spec


def spec_of(entry: dict[str, Any], **periods: int) -> StrategySpec:
    """A spec with ``entry`` and one ``sma`` per keyword; all are used by the exit."""
    uses = [{"op": "lt", "left": {"ref": k}, "right": {"const": 0}} for k in periods]
    return parsed(
        {
            "spec_version": 1,
            "name": "test",
            "direction": "long_only",
            "indicators": [
                {"id": k, "type": "sma", "params": {"period": n}} for k, n in periods.items()
            ],
            "entry": entry,
            "exit": uses[0] if len(uses) == 1 else {"op": "and", "args": uses},
        }
    )


def cmp(op: str, left: Any, right: Any) -> dict[str, Any]:
    def side(x: Any) -> dict[str, Any]:
        if isinstance(x, dict):
            return x
        return {"const": x} if isinstance(x, int | float) else {"price": x}

    return {"op": op, "left": side(left), "right": side(right)}


def entry_on(bars: pd.DataFrame, entry: dict[str, Any], **periods: int) -> list[bool]:
    signals = compute_signals(spec_of(entry, **(periods or {"m": 2})), bars)
    return [bool(v) for v in signals.entry]


# ------------------------------------------------------------------------ reference


def ref_value(op: Any, t: int, ids: dict[str, Any], bars: pd.DataFrame) -> float | None:
    if hasattr(op, "const"):
        return float(op.const) if t >= 0 else None
    at = t - op.lag
    if at < 0:
        return None
    column = ids[op.ref] if hasattr(op, "ref") else bars[op.price].to_numpy()
    return None if math.isnan(column[at]) else float(column[at])


def ref_condition(node: Any, t: int, ids: dict[str, Any], bars: pd.DataFrame) -> bool | None:
    """One bar at a time, None for unknown."""
    if node.op == "not":
        inner = ref_condition(node.arg, t, ids, bars)
        return None if inner is None else not inner
    if node.op in ("and", "or"):
        parts = [ref_condition(arg, t, ids, bars) for arg in node.args]
        decisive = node.op == "or"
        if decisive in parts:
            return decisive
        return None if None in parts else not decisive
    a, b = ref_value(node.left, t, ids, bars), ref_value(node.right, t, ids, bars)
    if a is None or b is None:
        return None
    if node.op in ("cross_above", "cross_below"):
        c, d = ref_value(node.left, t - 1, ids, bars), ref_value(node.right, t - 1, ids, bars)
        if c is None or d is None:
            return None
        return (c <= d and a > b) if node.op == "cross_above" else (c >= d and a < b)
    return {"gt": a > b, "lt": a < b, "ge": a >= b, "le": a <= b}[node.op]


def check_against_reference(spec: StrategySpec, bars: pd.DataFrame) -> Signals:
    ids = {i.id: compute_indicator(bars, i) for i in spec.indicators}
    got = compute_signals(spec, bars)
    for name in NAMES:
        tree, values = getattr(spec, name), getattr(got, name)
        if tree is None:
            assert values is None
            continue
        assert values.dtype == np.bool_
        expected = [ref_condition(tree, t, ids, bars) is True for t in range(len(bars))]
        assert values.tolist() == expected, name
    return got


# ------------------------------------------------------------------------ properties


@settings(max_examples=60, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(raw=spec_dicts())
def test_random_specs_match_the_reference(raw: dict[str, Any]) -> None:
    check_against_reference(parsed(raw), BARS.iloc[:700])


@pytest.mark.parametrize("path", sorted(FIXTURES.glob("*.json")), ids=lambda p: p.stem)
def test_fixture_specs_match_the_reference(path: Path) -> None:
    check_against_reference(parsed(path.read_text(encoding="utf-8")), BARS)


def assert_past_equal(spec: StrategySpec, t: int) -> None:
    full, cut = compute_signals(spec, BARS), compute_signals(spec, BARS.iloc[: t + 1])
    shock = compute_signals(spec, shocked(BARS, t))
    for name in NAMES:
        values = getattr(full, name)
        if values is None:
            continue
        np.testing.assert_array_equal(getattr(cut, name), values[: t + 1])
        np.testing.assert_array_equal(getattr(shock, name)[: t + 1], values[: t + 1])


@settings(max_examples=150, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(raw=spec_dicts(), t=st.integers(0, len(BARS) - 1))
def test_no_look_ahead_for_random_specs(raw: dict[str, Any], t: int) -> None:  # T-B3, T-B4
    assert_past_equal(parsed(raw), t)


@pytest.mark.parametrize("path", sorted(FIXTURES.glob("*.json")), ids=lambda p: p.stem)
def test_no_look_ahead_for_fixture_specs(path: Path) -> None:  # T-B3, T-B4
    spec = parsed(path.read_text(encoding="utf-8"))
    for t in range(0, len(BARS), 97):
        assert_past_equal(spec, t)


@settings(max_examples=60, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(raw=spec_dicts())
def test_warmup_is_enough_for_every_operand(raw: dict[str, Any]) -> None:
    # From this bar on, no condition is unknown: each is true or its negation is.
    spec = parsed(raw)
    n = signal_warmup(spec)
    bars = BARS.iloc[: n + 30]
    got = compute_signals(spec, bars)
    for name in NAMES:
        tree = getattr(spec, name)
        if tree is None:
            continue
        negated = spec.model_dump() | {name: {"op": "not", "arg": tree.model_dump()}}
        other = compute_signals(StrategySpec.model_validate(negated), bars)
        assert (getattr(got, name)[n:] ^ getattr(other, name)[n:]).all()


def test_fixture_specs_do_trade() -> None:
    # Guards the tests above against comparing arrays that are false throughout.
    varied = 0
    for path in FIXTURES.glob("*.json"):
        entry = compute_signals(parsed(json.loads(path.read_text("utf-8"))), BARS).entry
        varied += bool(entry.any() and not entry.all())
    assert varied >= 7


# --------------------------------------------------------------------- cases by hand


def test_comparisons_and_equality() -> None:
    bars = closes(1.0, 2.0, 3.0)
    expected = {
        "gt": [False, False, True],
        "ge": [False, True, True],
        "lt": [True, False, False],
        "le": [True, True, False],
    }
    for op, values in expected.items():
        assert entry_on(bars, cmp(op, "close", 2)) == values


def test_cross_needs_the_bar_before() -> None:
    # Above 2 on the first bar is not a cross; from 2 itself to above is one.
    bars = closes(3.0, 1.0, 3.0, 4.0, 2.0, 3.0, 1.0)
    above = [False, False, True, False, False, True, False]
    below = [False, True, False, False, False, False, True]
    assert entry_on(bars, cmp("cross_above", "close", 2)) == above
    assert entry_on(bars, cmp("cross_below", "close", 2)) == below


def test_cross_of_two_moving_series() -> None:
    # The 2-bar mean is 2, 2, 3.5, 3.5, 2 from the second bar; the close 1, 3, 4, 3, 1.
    bars = closes(3.0, 1.0, 3.0, 4.0, 3.0, 1.0)
    got = entry_on(bars, cmp("cross_above", "close", {"ref": "m"}), m=2)
    assert got == [False, False, True, False, False, False]


def test_lag_reads_earlier_bars() -> None:
    bars = closes(5.0, 4.0, 6.0, 3.0, 7.0)
    got = entry_on(bars, cmp("gt", "close", {"price": "close", "lag": 2}))
    assert got == [False, False, True, False, True]
    crossed = entry_on(bars, cmp("cross_above", {"price": "close", "lag": 1}, 5))
    assert crossed == [False, False, False, True, False]


def test_unknown_is_not_false() -> None:
    # The 3-bar mean has no value on the first two bars, so `not (close < mean)` is not
    # true there; an `or` is true as soon as one argument is.
    bars = closes(5.0, 5.0, 5.0, 5.0)
    below = cmp("lt", "close", {"ref": "m"})
    anyway = cmp("gt", "close", 0)
    late = [False, False, True, True]
    assert entry_on(bars, {"op": "not", "arg": below}, m=3) == late
    assert entry_on(bars, {"op": "or", "args": [below, anyway]}, m=3) == [True] * 4
    assert entry_on(bars, {"op": "and", "args": [{"op": "not", "arg": below}, anyway]}, m=3) == late
    # An `and` with a false argument is false, and so its negation is true.
    none_of = {"op": "not", "arg": {"op": "and", "args": [below, cmp("lt", "close", 0)]}}
    assert entry_on(bars, none_of, m=3) == [True] * 4


def test_warmup_by_hand() -> None:
    # Period 10: nine bars without a value; lag 3 adds three; a cross looks one further back.
    lagged = {"ref": "m", "lag": 3}
    assert signal_warmup(spec_of(cmp("gt", "close", lagged), m=10)) == 12
    assert signal_warmup(spec_of(cmp("cross_above", "close", lagged), m=10)) == 13
    assert signal_warmup(spec_of(cmp("gt", "close", 1), m=10)) == 9  # the exit's use
    assert signal_warmup(spec_of(cmp("gt", {"price": "low", "lag": 20}, 1), m=2)) == 20
