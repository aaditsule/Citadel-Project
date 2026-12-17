"""Signals to positions (docs/SDD.md sections 6.1 to 6.3; D14, D52 to D54).

The position of a day is the one held after that day's open and through its close: -1,
0 or +1 times full notional. A signal at the close of *t* changes the position of *t+1*.
Pure functions.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Literal

import numpy as np
import pandas as pd
from numpy.typing import NDArray

from alphaillusion.backtest.signals import Signals, compute_signals, signal_warmup
from alphaillusion.config.models import Era
from alphaillusion.data.bars import IST
from alphaillusion.spec.schema import AtrIndicator, Direction, Risk, StrategySpec

Floats = NDArray[np.float64]
Positions = NDArray[np.int8]
InstrumentKind = Literal["index", "stock", "future"]


def hold(signals: Signals, open_: Floats, close: Floats, risk: Risk | None) -> Positions:
    """Positions over one window, which starts flat and knows nothing from before it.

    Flat: a long entry opens a long position unless the long exit is true on the same
    bar, and likewise for shorts; if both sides want to enter, neither does. In a
    position: its own exit or any risk exit closes it. If the other side wants to enter
    on that same bar, it does, at the same open (D54); the same side cannot come back
    before the next bar. Risk exits compare the close
    with the open at which the position was filled; ``max_holding_days`` is the number of
    days held. A position open on the last bar simply ends with the window.
    """
    n = len(close)
    nothing = [False] * n
    wants_long = (signals.entry & ~signals.exit).tolist()
    exit_long = signals.exit.tolist()
    wants_short = exit_short = nothing
    if signals.short_entry is not None and signals.short_exit is not None:
        wants_short = (signals.short_entry & ~signals.short_exit).tolist()
        exit_short = signals.short_exit.tolist()
    opens, prices = open_.tolist(), close.tolist()
    stop = None if risk is None else risk.stop_loss_pct
    gain = None if risk is None else risk.take_profit_pct
    longest = None if risk is None else risk.max_holding_days

    out = [0] * n
    side = 0
    entered = 0
    floor, ceiling = -np.inf, np.inf
    for t in range(n - 1):  # a signal on the last bar has no bar to be filled on
        if side and (
            (exit_long[t] if side == 1 else exit_short[t])
            or prices[t] <= floor
            or prices[t] >= ceiling
            or (longest is not None and t - entered + 1 >= longest)
        ):
            closed, side = side, 0
        else:
            closed = 0
        if side == 0 and wants_long[t] != wants_short[t]:
            wanted = 1 if wants_long[t] else -1
            if wanted != closed:
                side = wanted
                entered = t + 1
                fill = opens[entered]
                # In this order 10% on 100 is exactly 110, not a rounding error above it.
                against = -np.inf if stop is None else fill * (100 - side * stop) / 100
                favour = np.inf if gain is None else fill * (100 + side * gain) / 100
                if side == 1:
                    floor, ceiling = against, favour
                else:
                    floor = -np.inf if gain is None else favour
                    ceiling = np.inf if stop is None else against
        out[t + 1] = side
    return np.array(out, dtype=np.int8)


@dataclass(frozen=True)
class EraPositions:
    """Positions in the two windows of an era, one per trading day.

    ``status`` is decided by the in-sample window alone, so that it does not change when
    out-of-sample bars are added. ``oos`` is None if the bars end before that window;
    everything is None if the strategy is not applicable.
    """

    status: Literal["ok", "no_trades", "not_applicable"]
    direction_applied: Direction
    in_sample: Positions | None = None
    oos: Positions | None = None
    is_trades: int | None = None
    oos_trades: int | None = None


def _window(bars: pd.DataFrame, days: tuple[date, date]) -> slice:
    ts = bars["ts"]
    first = pd.Timestamp(days[0], tz=IST)
    after = pd.Timestamp(days[1], tz=IST) + pd.Timedelta(days=1)
    return slice(int(ts.searchsorted(first)), int(ts.searchsorted(after)))


def era_windows(bars: pd.DataFrame, era: Era) -> tuple[slice, slice]:
    """Rows of ``bars`` in the in-sample and the out-of-sample window."""
    return _window(bars, era.in_sample), _window(bars, era.oos)


def count_trades(positions: Positions) -> int:
    """Number of entries; every window starts flat, and a flip is an entry."""
    return int(np.count_nonzero((positions[1:] != 0) & (positions[1:] != positions[:-1])))


def era_positions(
    spec: StrategySpec, bars: pd.DataFrame, era: Era, kind: InstrumentKind
) -> EraPositions:
    """Run ``spec`` over the in-sample and out-of-sample windows of ``era``.

    ``bars`` should include the history before the era, for warm-up. Where that is too
    short, the strategy stays flat until every operand has a value (D52); it is not
    applicable if none has one by the end of the in-sample window, or if it reads the
    volume of an index. Stocks ignore short conditions (D14).
    """
    direction: Direction = "long_only" if kind == "stock" else spec.direction
    in_sample, oos = era_windows(bars, era)
    if in_sample.start == in_sample.stop:
        raise ValueError("the bars do not cover the in-sample window")
    reads_volume = any(
        ind.input == "volume" and not isinstance(ind, AtrIndicator) for ind in spec.indicators
    )
    ready = signal_warmup(spec)
    if (kind == "index" and reads_volume) or ready >= in_sample.stop:
        return EraPositions(status="not_applicable", direction_applied=direction)

    signals = compute_signals(spec, bars)
    open_ = bars["open"].to_numpy(dtype=np.float64)
    close = bars["close"].to_numpy(dtype=np.float64)
    active = np.arange(len(bars)) >= ready

    def run(window: slice) -> Positions:
        def cut(values: NDArray[np.bool_] | None) -> NDArray[np.bool_] | None:
            if values is None or direction == "long_only":
                return None
            return (values & active)[window]

        inside = Signals(
            entry=(signals.entry & active)[window],
            exit=(signals.exit & active)[window],
            short_entry=cut(signals.short_entry),
            short_exit=cut(signals.short_exit),
        )
        return hold(inside, open_[window], close[window], spec.risk)

    is_positions = run(in_sample)
    is_trades = count_trades(is_positions)
    oos_positions = run(oos) if oos.start < oos.stop else None
    return EraPositions(
        status="ok" if is_trades else "no_trades",
        direction_applied=direction,
        in_sample=is_positions,
        oos=oos_positions,
        is_trades=is_trades,
        oos_trades=None if oos_positions is None else count_trades(oos_positions),
    )
