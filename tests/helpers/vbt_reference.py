"""The grid families, written once as our specs and once for vectorbt (T-B7).

The vectorbt side uses nothing from `alphaillusion`: indicators come from vectorbt's
numerical functions, crosses from its cross detector, stops from its stop orders.

How our timeline is put to vectorbt: a signal at the close of *t* is an order on row *t*
at the price ``open[t + 1]``. Stops are taken on row *t* from the close alone, with the
same order price. vectorbt's position on row *t* is then ours of day *t + 1*. The last
row has no next open, so its order price is NaN, which vectorbt ignores.

vectorbt's own EMA starts at the first value and its RSI uses plain averages, which is
not our definition (D50). Both are built here from its ``ewm_mean``, started at the mean
of the first values.

Importing this module imports vectorbt, which takes some seconds: do it inside a fixture.
"""

from __future__ import annotations

import itertools
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from functools import cache
from typing import Any

import numpy as np
import pandas as pd
import vectorbt as vbt
from numba import njit
from numpy.typing import NDArray

Floats = NDArray[np.float64]
Bools = NDArray[np.bool_]
nb = vbt.generic.nb


@dataclass(frozen=True)
class Case:
    """One strategy of a grid family."""

    family: str
    params: tuple[tuple[str, Any], ...]
    stop_loss_pct: float | None = None
    take_profit_pct: float | None = None
    max_holding_days: int | None = None
    long_short: bool = False

    def __getitem__(self, name: str) -> Any:
        return dict(self.params)[name]


def cases(
    families: dict[str, dict[str, Sequence[Any]]], overlays: Sequence[dict[str, Any]]
) -> Iterator[Case]:
    for family, ranges in families.items():
        for values in itertools.product(*ranges.values()):
            for overlay in overlays:
                yield Case(family, tuple(zip(ranges, values, strict=True)), **overlay)


# --------------------------------------------------------------------------- our specs


def our_spec(case: Case) -> dict[str, Any]:
    def ind(name: str, kind: str, output: str | None = None, source: str = "close",
            **params: Any) -> dict[str, Any]:  # fmt: skip
        out = {"id": name, "type": kind, "input": source, "params": params}
        return out if output is None else out | {"output": output}

    def rule(op: str, left: str, right: str | float) -> dict[str, Any]:
        def side(x: str | float) -> dict[str, Any]:
            if not isinstance(x, str):
                return {"const": x}
            return {"price": x} if x == "close" else {"ref": x}

        return {"op": op, "left": side(left), "right": side(right)}

    match case.family:
        case "sma_cross" | "ema_cross":
            kind = case.family[:3]
            inds = [ind("f", kind, period=case["fast"]), ind("s", kind, period=case["slow"])]
            entry, exit_ = rule("cross_above", "f", "s"), rule("cross_below", "f", "s")
        case "price_vs_ma":
            inds = [ind("m", "sma", period=case["period"])]
            entry, exit_ = rule("gt", "close", "m"), rule("lt", "close", "m")
        case "rsi_revert":
            inds = [ind("r", "rsi", period=case["period"])]
            entry, exit_ = rule("lt", "r", case["entry"]), rule("gt", "r", case["exit"])
        case "bb_revert":
            both = {"period": case["period"], "k": case["k"]}
            inds = [ind("low", "bbands", "lower", **both), ind("mid", "bbands", "middle", **both)]
            entry, exit_ = rule("lt", "close", "low"), rule("gt", "close", "mid")
        case "donchian":
            inds = [
                ind("top", "highest", source="high", period=case["entry"]),
                ind("bottom", "lowest", source="low", period=case["exit"]),
            ]
            entry, exit_ = rule("gt", "close", "top"), rule("lt", "close", "bottom")
        case "roc_mom":
            inds = [ind("r", "roc", period=case["period"])]
            entry, exit_ = rule("gt", "r", case["threshold"]), rule("lt", "r", case["threshold"])
        case "macd_cross":
            params = {name: case[name] for name in ("fast", "slow", "signal")}
            inds = [ind("l", "macd", "line", **params), ind("s", "macd", "signal", **params)]
            entry, exit_ = rule("cross_above", "l", "s"), rule("cross_below", "l", "s")
        case _:
            raise ValueError(f"no such family: {case.family}")
    spec: dict[str, Any] = {
        "spec_version": 1,
        "name": case.family,
        "direction": "long_short" if case.long_short else "long_only",
        "indicators": inds,
        "entry": entry,
        "exit": exit_,
        "risk": {
            "stop_loss_pct": case.stop_loss_pct,
            "take_profit_pct": case.take_profit_pct,
            "max_holding_days": case.max_holding_days,
        },
    }
    if case.long_short:  # always in the market once started: each exit opens the other side
        spec |= {"short_entry": exit_, "short_exit": entry}
    return spec


# ---------------------------------------------------------------------------- vectorbt


class Signals:
    """Entry and exit of each case, computed with vectorbt on all bars."""

    def __init__(self, bars: pd.DataFrame) -> None:
        self.close, self.high, self.low = (
            bars[name].to_numpy(dtype=np.float64) for name in ("close", "high", "low")
        )
        self.sma = cache(lambda n: nb.rolling_mean_1d_nb(self.close, n, n))
        self.std = cache(lambda n: nb.rolling_std_1d_nb(self.close, n, n, 0))
        self.ema = cache(lambda n: _seeded_ewm(self.close, n, n))
        self.rsi = cache(self._rsi)

    def _rsi(self, n: int) -> Floats:
        change = nb.diff_1d_nb(self.close)
        # Wilder's weight 1/n is that of a span of 2n - 1.
        up = _seeded_ewm(np.maximum(change, 0), n, 2 * n - 1)
        down = _seeded_ewm(np.maximum(-change, 0), n, 2 * n - 1)
        return np.asarray(100 - 100 / (1 + up / down))

    def __call__(self, case: Case) -> tuple[Bools, Bools]:
        close = self.close
        above = nb.crossed_above_1d_nb
        match case.family:
            case "sma_cross" | "ema_cross":
                average = self.sma if case.family == "sma_cross" else self.ema
                fast, slow = average(case["fast"]), average(case["slow"])
                return above(fast, slow), above(slow, fast)
            case "price_vs_ma":
                mean = self.sma(case["period"])
                return close > mean, close < mean
            case "rsi_revert":
                rsi = self.rsi(case["period"])
                return rsi < case["entry"], rsi > case["exit"]
            case "bb_revert":
                mean = self.sma(case["period"])
                return close < mean - case["k"] * self.std(case["period"]), close > mean
            case "donchian":
                top = nb.rolling_max_1d_nb(self.high, case["entry"], case["entry"])
                bottom = nb.rolling_min_1d_nb(self.low, case["exit"], case["exit"])
                return close > nb.fshift_1d_nb(top, 1), close < nb.fshift_1d_nb(bottom, 1)
            case "roc_mom":
                growth = close / nb.fshift_1d_nb(close, case["period"])
                level = 1 + case["threshold"] / 100
                return growth > level, growth < level
            case "macd_cross":
                line = self.ema(case["fast"]) - self.ema(case["slow"])
                signal = _seeded_ewm(line, case["signal"], case["signal"])
                return above(line, signal), above(signal, line)
        raise ValueError(f"no such family: {case.family}")


def _seeded_ewm(x: Floats, n: int, span: int) -> Floats:
    first = int(np.flatnonzero(~np.isnan(x))[0]) + n - 1
    y = x.copy()
    y[:first] = np.nan
    y[first] = x[first - n + 1 : first + 1].mean()
    return np.asarray(nb.ewm_mean_1d_nb(y, span, 1, False))


# vectorbt has no limit on the holding time. Once it is reached, a stop and a target both
# at the entry price are sure to be hit, whichever side of it the close is on.
@njit  # type: ignore[untyped-decorator]
def _stop(c: Any, longest: Any) -> Any:
    due = c.position_now != 0 and c.i - c.init_i >= longest[c.col]
    return (0.0, False) if due else (c.curr_stop, c.curr_trail)


@njit  # type: ignore[untyped-decorator]
def _target(c: Any, longest: Any) -> Any:
    due = c.position_now != 0 and c.i - c.init_i >= longest[c.col]
    return 0.0 if due else c.curr_stop


@dataclass(frozen=True)
class Reference:
    """One column per case: side held after each row's order, entries, total return."""

    side: NDArray[np.int8]
    trades: NDArray[np.int64]
    total_return: Floats


def simulate(
    batch: Sequence[Case], signals: Signals, bars: pd.DataFrame, window: slice, fee: float
) -> Reference:
    """Run ``batch`` with vectorbt over one window, from flat, with all cash in each trade."""
    pairs = [signals(case) for case in batch]
    entries = np.column_stack([entry[window] for entry, _ in pairs])
    exits = np.column_stack([exit_[window] for _, exit_ in pairs])
    both_sides = batch[0].long_short
    assert all(case.long_short == both_sides for case in batch)
    close = bars["close"].to_numpy(dtype=np.float64)[window][:, None]
    open_ = bars["open"].to_numpy(dtype=np.float64)[window]
    next_open = np.append(open_[1:], np.nan)[:, None]

    def per_case(name: str, scale: float, missing: float) -> Floats:
        values = [getattr(case, name) for case in batch]
        return np.array([missing if v is None else v * scale for v in values])

    longest = per_case("max_holding_days", 1, np.inf)
    portfolio = vbt.Portfolio.from_signals(
        close,
        entries,
        exits,
        short_entries=exits if both_sides else None,
        short_exits=entries if both_sides else None,
        price=next_open,
        fees=fee,
        # One share from deep pockets if short: then no loss can limit the next order.
        size=1.0 if both_sides else np.inf,
        init_cash=1e9 if both_sides else 100.0,
        open=close,
        high=close,
        low=close,
        use_stops=True,
        sl_stop=per_case("stop_loss_pct", 0.01, np.nan)[None, :],
        tp_stop=per_case("take_profit_pct", 0.01, np.nan)[None, :],
        stop_entry_price="fillprice",
        stop_exit_price="price",
        upon_long_conflict="exit",
        upon_short_conflict="exit",
        upon_opposite_entry="reverse",
        adjust_sl_func_nb=_stop,
        adjust_sl_args=(longest,),
        adjust_tp_func_nb=_target,
        adjust_tp_args=(longest,),
    )
    return Reference(
        side=np.sign(np.asarray(portfolio.assets())).astype(np.int8).reshape(entries.shape),
        trades=np.atleast_1d(np.asarray(portfolio.trades.count())),
        total_return=np.atleast_1d(np.asarray(portfolio.total_return())),
    )
