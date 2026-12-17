"""Positions, risk exits, eras and warm-up (M4.3: T-B4, T-B11, T-B12, T-B13; D52, D53)."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from alphaillusion.backtest.positions import EraPositions, era_positions, hold
from alphaillusion.backtest.signals import Signals, signal_warmup
from alphaillusion.config.models import Era
from alphaillusion.spec import StrategySpec, parse_and_validate
from alphaillusion.spec.schema import Risk
from helpers.bars import closes, random_bars, shocked
from helpers.spec_strategies import spec_dicts

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "specs" / "valid"
BARS = random_bars(1400)
DAYS = [d.date() for d in BARS["ts"]]
ERA = Era(in_sample=(DAYS[600], DAYS[1099]), oos=(DAYS[1100], DAYS[1399]))


def flags(text: str) -> np.ndarray[Any, np.dtype[np.bool_]]:
    return np.array([c == "x" for c in text])


def held(
    entry: str,
    exit: str,
    *,
    short_entry: str | None = None,
    short_exit: str | None = None,
    close: Sequence[float] | None = None,
    open: Sequence[float] | None = None,
    **risk: float,
) -> list[int]:
    """Positions from signals written as strings, one character per bar."""
    n = len(entry)
    c = np.array(close if close is not None else [100.0] * n, dtype=np.float64)
    o = np.array(open, dtype=np.float64) if open is not None else c
    signals = Signals(
        entry=flags(entry),
        exit=flags(exit),
        short_entry=None if short_entry is None else flags(short_entry),
        short_exit=None if short_exit is None else flags(short_exit),
    )
    return hold(signals, o, c, Risk.model_validate(risk)).tolist()


# ------------------------------------------------------------- state machine by hand


def test_a_signal_is_filled_on_the_next_bar() -> None:
    assert held("x.....", "...x..") == [0, 1, 1, 1, 0, 0]


def test_a_signal_on_the_last_bar_is_never_filled() -> None:
    assert held(".....x", "......") == [0] * 6


def test_exit_wins_over_entry() -> None:
    assert held("x.....", "x.....") == [0] * 6  # flat: no entry
    assert held("xxxxxx", "..x...") == [0, 1, 1, 0, 1, 1]  # long: out, and back a bar later


def test_a_flip_happens_at_one_open() -> None:  # D54
    longs = {"entry": "x.....", "exit": "..x..."}
    assert held(**longs, short_entry="..x...", short_exit="......") == [0, 1, 1, -1, -1, -1]
    assert held(**longs, short_entry="...x..", short_exit="......") == [0, 1, 1, 0, -1, -1]
    # A short entry alone does not end a long position, and its own exit blocks it.
    assert held("x.....", "......", short_entry="..x...", short_exit="......") == [0] + [1] * 5
    assert held(**longs, short_entry="..x...", short_exit="..x...") == [0, 1, 1, 0, 0, 0]
    # The other way round.
    shorts = {"short_entry": "x.....", "short_exit": "..x..."}
    assert held("..x...", "......", **shorts) == [0, -1, -1, 1, 1, 1]


def test_a_flip_after_a_risk_exit() -> None:
    path = [100.0, 100, 94, 94, 100, 100]
    sides = {"entry": "x.....", "exit": "......", "short_exit": "......"}
    # Out at 94; the short is filled at 94, so 100 is 6.4% against it.
    flipped = held(**sides, short_entry="..x...", close=path, stop_loss_pct=5)
    assert flipped == [0, 1, 1, -1, -1, 0]
    # Both sides want to enter on the bar of the exit: neither does.
    both = held("x.x...", "......", short_entry="..x...", short_exit="......", close=path,
                stop_loss_pct=5)  # fmt: skip
    assert both == [0, 1, 1, 0, 0, 0]


def test_the_count_of_days_starts_again_after_a_flip() -> None:
    assert held(
        "x......", "..x....", short_entry="..x....", short_exit=".......", max_holding_days=3
    ) == [0, 1, 1, -1, -1, -1, 0]


def test_short_side_mirrors_the_long_side() -> None:
    assert held("....x.", "......", short_entry="x.....", short_exit="..x...") == [
        0, -1, -1, 0, 0, 1,
    ]  # fmt: skip
    assert held("......", "......", short_entry="x.....", short_exit="x.....") == [0] * 6


def test_both_entries_at_once_cancel() -> None:
    assert held("x.x...", "......", short_entry="x.....", short_exit="......") == [0, 0, 0, 1, 1, 1]


def test_exit_does_not_block_a_short_entry() -> None:
    assert held("......", "xxxxxx", short_entry="x.....", short_exit="...x..") == [
        0, -1, -1, -1, 0, 0,
    ]  # fmt: skip


def test_stop_loss_counts_from_the_fill() -> None:
    # Signal at close 90, filled at the open of 100. The stop of 5% is at 95: 95.5 holds,
    # 95 goes; the exit is filled on the next bar.
    path = [90.0, 101, 95.5, 95, 94, 94]
    opens = [90.0, 100, 101, 96, 95, 94]
    assert held("x.....", "......", close=path, open=opens, stop_loss_pct=5) == [0, 1, 1, 1, 0, 0]


def test_stop_loss_on_the_day_of_entry() -> None:
    assert held(
        "x....", ".....", close=[100.0, 90, 90, 90, 90], open=[100.0] * 5, stop_loss_pct=10
    ) == [0, 1, 0, 0, 0]


def test_take_profit() -> None:
    path = [100.0, 100, 109.9, 110, 120, 120]
    assert held("x.....", "......", close=path, take_profit_pct=10) == [0, 1, 1, 1, 0, 0]


def test_risk_exits_of_a_short_position() -> None:
    up, down = [100.0, 100, 104, 105, 100], [100.0, 100, 91, 90, 100]
    shorts = {"short_entry": "x....", "short_exit": "....."}
    assert held(".....", ".....", **shorts, close=up, stop_loss_pct=5) == [0, -1, -1, -1, 0]
    assert held(".....", ".....", **shorts, close=down, take_profit_pct=10) == [0, -1, -1, -1, 0]


def test_max_holding_days_is_the_number_of_days_held() -> None:
    assert held("x......", ".......", max_holding_days=1) == [0, 1, 0, 0, 0, 0, 0]
    assert held("x......", ".......", max_holding_days=3) == [0, 1, 1, 1, 0, 0, 0]
    # The count starts again with a new position.
    assert held("xxxxxxx", ".......", max_holding_days=2) == [0, 1, 1, 0, 1, 1, 0]


# ------------------------------------------------------------------------ reference


def ref_hold(s: Signals, o: list[float], c: list[float], risk: Risk) -> list[int]:
    """Trade by trade: find an entry, then the first bar that ends it."""
    n, out, t = len(c), [0] * len(c), 0

    def on(x: Any, i: int) -> bool:
        return x is not None and bool(x[i])

    while t < n - 1:
        wants = {
            +1: on(s.entry, t) and not on(s.exit, t),
            -1: on(s.short_entry, t) and not on(s.short_exit, t),
        }
        if wants[1] == wants[-1]:
            t += 1
            continue
        side = 1 if wants[1] else -1
        fill, leave = o[t + 1], s.exit if side == 1 else s.short_exit
        stop = (risk.stop_loss_pct or 1e9) / 100
        gain = (risk.take_profit_pct or 1e9) / 100
        ends = [
            i
            for i in range(t + 1, n)
            if on(leave, i)
            or (c[i] <= fill * (1 - stop) if side == 1 else c[i] >= fill * (1 + stop))
            or (c[i] >= fill * (1 + gain) if side == 1 else c[i] <= fill * (1 - gain))
            or i - t >= (risk.max_holding_days or n)
        ]
        last = ends[0] if ends else n - 1
        for i in range(t + 1, last + 1):
            out[i] = side
        # The bar of the exit may open the other side, never the same one again.
        long_again = on(s.entry, last) and not on(s.exit, last)
        short_again = on(s.short_entry, last) and not on(s.short_exit, last)
        flips = short_again and not long_again if side == 1 else long_again and not short_again
        t = last if flips else last + 1
    return out


signal_lists = st.lists(st.sampled_from([False, False, False, True]), min_size=80, max_size=80)


@settings(max_examples=200, deadline=None)
@given(
    lists=st.tuples(signal_lists, signal_lists, signal_lists, signal_lists),
    stop=st.none() | st.sampled_from([0.5, 2, 5]),
    gain=st.none() | st.sampled_from([0.5, 3, 8]),
    days=st.none() | st.integers(1, 12),
    start=st.integers(0, 1000),
    both=st.booleans(),
)
def test_random_signals_match_the_reference(
    lists: Any, stop: Any, gain: Any, days: Any, start: int, both: bool
) -> None:
    a, b, c, d = (np.array(x) for x in lists)
    signals = Signals(a, b, c if both else None, d if both else None)
    risk = Risk(stop_loss_pct=stop, take_profit_pct=gain, max_holding_days=days)
    piece = BARS.iloc[start : start + 80]
    o, k = piece["open"].to_numpy(dtype=np.float64), piece["close"].to_numpy(dtype=np.float64)
    assert hold(signals, o, k, risk).tolist() == ref_hold(signals, o.tolist(), k.tolist(), risk)


# ----------------------------------------------------------------------------- eras


def parsed(raw: dict[str, Any] | str) -> StrategySpec:
    result = parse_and_validate(raw)
    assert result.spec is not None, result.reasons
    return result.spec


def above_mean(period: int = 3, **extra: Any) -> StrategySpec:
    def side(op: str) -> dict[str, Any]:
        return {"op": op, "left": {"price": "close"}, "right": {"ref": "m"}}

    return parsed(
        {
            "spec_version": 1,
            "name": "price above its mean",
            "direction": "long_only",
            "indicators": [{"id": "m", "type": "sma", "params": {"period": period}}],
            "entry": side("gt"),
            "exit": side("lt"),
            **extra,
        }
    )


def long_short(period: int = 3) -> StrategySpec:
    plain = above_mean(period).model_dump()
    return parsed(
        plain | {"direction": "long_short", "short_entry": plain["exit"],
                 "short_exit": plain["entry"]}
    )  # fmt: skip


def both_windows(result: EraPositions) -> tuple[Any, Any]:
    assert result.in_sample is not None
    assert result.oos is not None
    return result.in_sample, result.oos


def test_windows_have_the_length_of_the_era() -> None:
    is_, oos = both_windows(era_positions(above_mean(), BARS, ERA, "index"))
    assert (len(is_), len(oos)) == (500, 300)


@pytest.mark.parametrize("path", sorted(FIXTURES.glob("*.json")), ids=lambda p: p.stem)
def test_both_windows_start_flat(path: Path) -> None:  # T-B11
    for kind in ("future", "stock"):
        result = era_positions(parsed(path.read_text("utf-8")), BARS, ERA, kind)  # type: ignore[arg-type]
        for window in both_windows(result):
            assert window[0] == 0
            assert set(np.unique(window)) <= ({0, 1} if kind == "stock" else {-1, 0, 1})


def test_a_position_is_not_carried_into_the_next_window() -> None:  # T-B11
    # Rising prices: long from the second day of each window to its last.
    bars = closes(*range(1, 31))
    days = [d.date() for d in bars["ts"]]
    era = Era(in_sample=(days[10], days[19]), oos=(days[20], days[29]))
    is_, oos = both_windows(era_positions(above_mean(), bars, era, "index"))
    assert is_.tolist() == [0] + [1] * 9
    assert oos.tolist() == [0] + [1] * 9


def test_the_out_of_sample_window_does_not_reach_back() -> None:
    cut = BARS.iloc[:1100]  # development data for the holdout era end like this
    full = era_positions(long_short(), BARS, ERA, "index")
    short = era_positions(long_short(), cut, ERA, "index")
    assert short.oos is None
    assert short.oos_trades is None
    assert full.in_sample is not None
    np.testing.assert_array_equal(short.in_sample, full.in_sample)
    assert (short.status, short.is_trades) == (full.status, full.is_trades)


def test_stocks_ignore_short_conditions() -> None:  # T-B11, D14
    index = era_positions(long_short(), BARS, ERA, "index")
    stock = era_positions(long_short(), BARS, ERA, "stock")
    assert (index.direction_applied, stock.direction_applied) == ("long_short", "long_only")
    assert -1 in both_windows(index)[0]
    plain = era_positions(above_mean(), BARS, ERA, "stock")
    for a, b in zip(both_windows(stock), both_windows(plain), strict=True):
        np.testing.assert_array_equal(a, b)


def test_trades_are_entries() -> None:
    result = era_positions(long_short(), BARS, ERA, "index")
    for window, trades in zip(
        both_windows(result), (result.is_trades, result.oos_trades), strict=True
    ):
        runs = sum(1 for i in range(1, len(window)) if window[i] not in (0, window[i - 1]))
        assert trades == runs
        assert trades > 10


def test_a_crossover_strategy_trades_both_sides() -> None:  # D54
    def cross(op: str) -> dict[str, Any]:
        return {"op": op, "left": {"price": "close"}, "right": {"ref": "m"}}

    up, down = cross("cross_above"), cross("cross_below")
    raw = long_short(20).model_dump()
    raw |= {"entry": up, "exit": down, "short_entry": down, "short_exit": up}
    is_, _ = both_windows(era_positions(parsed(raw), BARS, ERA, "index"))
    first = int(np.flatnonzero(is_)[0])
    assert {-1, 1} == set(np.unique(is_[first:]))  # never flat again


def test_no_trades() -> None:  # T-B12, the part about the status
    never = {"op": "lt", "left": {"price": "close"}, "right": {"const": 0}}
    result = era_positions(above_mean(entry=never), BARS, ERA, "index")
    assert (result.status, result.is_trades, result.oos_trades) == ("no_trades", 0, 0)
    assert not both_windows(result)[0].any()


def test_status_depends_on_the_in_sample_window_only() -> None:
    # The price first passes 95 in the second window.
    bars = closes(*[90.0, 91.0] * 10, *[100.0, 101.0] * 5)
    days = [d.date() for d in bars["ts"]]
    era = Era(in_sample=(days[5], days[19]), oos=(days[20], days[29]))
    late = above_mean(entry={"op": "gt", "left": {"price": "close"}, "right": {"const": 95}})
    result = era_positions(late, bars, era, "index")
    assert result.status == "no_trades"
    assert result.oos_trades is not None
    assert result.oos_trades > 0


# -------------------------------------------------------------------------- warm-up


def test_warmup_comes_from_before_the_era() -> None:
    assert signal_warmup(above_mean(400)) == 399  # fewer than the 600 bars before the era
    bars = closes(*range(1, 1401)).assign(ts=BARS["ts"])
    is_, _ = both_windows(era_positions(above_mean(400), bars, ERA, "index"))
    assert is_.tolist() == [0] + [1] * 499


def test_without_history_a_strategy_waits_for_its_indicators() -> None:  # D52
    bars = closes(*range(1, 31))
    days = [d.date() for d in bars["ts"]]
    era = Era(in_sample=(date(2019, 12, 30), days[19]), oos=(days[20], days[29]))
    result = era_positions(above_mean(10), bars, era, "index")
    # The mean has its first value on the tenth bar; the fill is on the eleventh.
    assert both_windows(result)[0].tolist() == [0] * 10 + [1] * 10
    assert result.status == "ok"


def test_waiting_covers_every_operand() -> None:
    # The entry is true from the first bar on through its other argument.
    bars = closes(*range(1, 31))
    days = [d.date() for d in bars["ts"]]
    era = Era(in_sample=(days[0], days[19]), oos=(days[20], days[29]))
    above = {"op": "gt", "left": {"price": "close"}, "right": {"ref": "m"}}
    rich = {"op": "gt", "left": {"price": "close"}, "right": {"const": 0}}
    spec = above_mean(10, entry={"op": "or", "args": [above, rich]})
    assert both_windows(era_positions(spec, bars, era, "index"))[0].tolist() == [0] * 10 + [1] * 10


def test_lookback_longer_than_the_history_is_not_applicable() -> None:  # T-B13
    bars = closes(*range(1, 31))
    days = [d.date() for d in bars["ts"]]
    era = Era(in_sample=(days[0], days[19]), oos=(days[20], days[29]))
    assert era_positions(above_mean(20), bars, era, "index").status != "not_applicable"
    result = era_positions(above_mean(21), bars, era, "index")
    assert result.status == "not_applicable"
    assert (result.in_sample, result.oos, result.is_trades) == (None, None, None)


def test_volume_is_not_applicable_to_an_index() -> None:
    def spec(kind: str) -> StrategySpec:
        return above_mean(
            indicators=[{"id": "m", "type": kind, "input": "volume", "params": {"period": 3}}]
        )

    assert era_positions(spec("sma"), BARS, ERA, "index").status == "not_applicable"
    assert era_positions(spec("sma"), BARS, ERA, "stock").status != "not_applicable"
    assert era_positions(spec("atr"), BARS, ERA, "index").status != "not_applicable"  # ignored


def test_bars_must_reach_the_in_sample_window() -> None:
    with pytest.raises(ValueError, match="in-sample"):
        era_positions(above_mean(), BARS.iloc[:600], ERA, "index")


# -------------------------------------------------------------------- no look-ahead


@settings(max_examples=150, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(raw=spec_dicts(), t=st.integers(600, 1399))
def test_the_future_does_not_change_positions(raw: dict[str, Any], t: int) -> None:  # T-B4
    # Prices after day t are ten times higher; positions up to t + 1 are the same.
    spec = parsed(raw)
    before = era_positions(spec, BARS, ERA, "future")
    after = era_positions(spec, shocked(BARS, t), ERA, "future")
    joined = [np.concatenate(both_windows(r)) for r in (before, after)]
    np.testing.assert_array_equal(joined[0][: t + 2 - 600], joined[1][: t + 2 - 600])


def test_the_shock_does_change_later_positions() -> None:
    # Guards the test above: it would also pass if positions ignored prices.
    a, b = (
        np.concatenate(both_windows(era_positions(above_mean(), x, ERA, "future")))
        for x in (BARS, pd.DataFrame(shocked(BARS, 900)))
    )
    assert not np.array_equal(a, b)
