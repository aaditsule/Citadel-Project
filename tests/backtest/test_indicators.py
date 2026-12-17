"""Indicators (M4.1: T-B5, T-B6). Reference versions below are plain loops over the
definitions of docs/STRATEGY_SPEC.md section 3 and share no code with the package."""

from __future__ import annotations

import math
from collections.abc import Callable, Sequence
from itertools import pairwise
from typing import Any

import numpy as np
import pandas as pd
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st
from pydantic import TypeAdapter

from alphaillusion.backtest.indicators import compute_indicator, warmup_bars
from alphaillusion.data import normalise_bars
from alphaillusion.spec import IndicatorSpec

NAN = math.nan
_ADAPTER: TypeAdapter[Any] = TypeAdapter(IndicatorSpec)


def ind(type_: str, *, input: str = "close", output: str | None = None, **params: float) -> Any:
    raw: dict[str, Any] = {"id": "x", "type": type_, "input": input, "params": params}
    if output is not None:
        raw["output"] = output
    return _ADAPTER.validate_python(raw)


def random_bars(n: int = 600, seed: int = 3) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    close = 1000 * np.exp(np.cumsum(0.015 * rng.standard_normal(n)))
    open_ = close * np.exp(0.01 * rng.standard_normal(n))
    return normalise_bars(
        pd.DataFrame(
            {
                "ts": pd.bdate_range("2012-01-02", periods=n, tz="Asia/Kolkata"),
                "open": open_,
                "high": np.maximum(open_, close) * np.exp(0.005 * rng.random(n)),
                "low": np.minimum(open_, close) * np.exp(-0.005 * rng.random(n)),
                "close": close,
                "volume": rng.integers(1, 10**9, n),
            }
        )
    )


def bars_of(close: Sequence[float], high: Sequence[float] = (), low: Sequence[float] = ()) -> Any:
    return normalise_bars(
        pd.DataFrame(
            {
                "ts": pd.bdate_range("2020-01-01", periods=len(close), tz="Asia/Kolkata"),
                "open": close,
                "high": high or close,
                "low": low or close,
                "close": close,
                "volume": [0] * len(close),
            }
        )
    )


# ------------------------------------------------------------------------ reference


def ref_sma(x: list[float], n: int) -> list[float]:
    return [NAN if t < n - 1 else math.fsum(x[t - n + 1 : t + 1]) / n for t in range(len(x))]


def ref_std(x: list[float], n: int, ddof: int) -> list[float]:
    out = []
    for t in range(len(x)):
        window = x[t - n + 1 : t + 1]
        if t < n - 1 or any(math.isnan(v) for v in window):
            out.append(NAN)
            continue
        m = math.fsum(window) / n
        out.append(math.sqrt(math.fsum((v - m) ** 2 for v in window) / (n - ddof)))
    return out


def ref_smooth(x: list[float], n: int, weight: float) -> list[float]:
    """Starts at the mean of the first n known values, then moves by ``weight``."""
    first = next(i for i, v in enumerate(x) if not math.isnan(v))
    out = [NAN] * len(x)
    if first + n > len(x):
        return out
    value = math.fsum(x[first : first + n]) / n
    out[first + n - 1] = value
    for t in range(first + n, len(x)):
        value = value + weight * (x[t] - value)
        out[t] = value
    return out


def ref_ema(x: list[float], n: int) -> list[float]:
    return ref_smooth(x, n, 2 / (n + 1))


def ref_rsi(x: list[float], n: int) -> list[float]:
    change = [NAN] + [b - a for a, b in pairwise(x)]
    up = ref_smooth([v if math.isnan(v) else max(v, 0.0) for v in change], n, 1 / n)
    down = ref_smooth([v if math.isnan(v) else max(-v, 0.0) for v in change], n, 1 / n)
    return [
        NAN if math.isnan(u) else 100 - 100 / (1 + u / d) for u, d in zip(up, down, strict=True)
    ]


def ref_atr(h: list[float], lo: list[float], c: list[float], n: int) -> list[float]:
    tr = [NAN] + [
        max(h[t] - lo[t], abs(h[t] - c[t - 1]), abs(lo[t] - c[t - 1])) for t in range(1, len(c))
    ]
    return ref_smooth(tr, n, 1 / n)


def sub(a: list[float], b: list[float]) -> list[float]:
    return [p - q for p, q in zip(a, b, strict=True)]


def ref_macd(x: list[float], fast: int, slow: int, signal: int, output: str) -> list[float]:
    line = sub(ref_ema(x, fast), ref_ema(x, slow))
    sig = ref_ema(line, signal)
    return {"line": line, "signal": sig, "hist": sub(line, sig)}[output]


def ref_bands(x: list[float], n: int, k: float, output: str) -> list[float]:
    side = {"upper": 1, "middle": 0, "lower": -1}[output]
    return [m + side * k * s for m, s in zip(ref_sma(x, n), ref_std(x, n, 0), strict=True)]


def ref_previous(x: list[float], n: int, pick: Callable[[list[float]], float]) -> list[float]:
    return [NAN if t < n else pick(x[t - n : t]) for t in range(len(x))]


BARS = random_bars()
C, H, L, OPEN, V = ([float(v) for v in BARS[k]] for k in ("close", "high", "low", "open", "volume"))
RETURNS = [NAN] + [100 * (b / a - 1) for a, b in pairwise(C)]

CASES: list[tuple[Any, list[float]]] = [
    (ind("sma", period=2), ref_sma(C, 2)),
    (ind("sma", period=200, input="open"), ref_sma(OPEN, 200)),
    (ind("sma", period=20, input="volume"), ref_sma(V, 20)),
    (ind("ema", period=2), ref_ema(C, 2)),
    (ind("ema", period=50, input="high"), ref_ema(H, 50)),
    (ind("rsi", period=2), ref_rsi(C, 2)),
    (ind("rsi", period=14), ref_rsi(C, 14)),
    (ind("roc", period=1), [NAN] + [100 * (b / a - 1) for a, b in pairwise(C)]),
    (ind("roc", period=30, input="low"),
     [NAN] * 30 + [100 * (b / a - 1) for a, b in zip(L, L[30:], strict=False)]),
    (ind("stddev", period=2), ref_std(RETURNS, 2, 1)),
    (ind("stddev", period=20), ref_std(RETURNS, 20, 1)),
    (ind("zscore", period=20),
     [(v - m) / s if s == s else NAN
      for v, m, s in zip(C, ref_sma(C, 20), ref_std(C, 20, 0), strict=True)]),
    (ind("atr", period=14), ref_atr(H, L, C, 14)),
    (ind("highest", period=20, input="high"), ref_previous(H, 20, max)),
    (ind("lowest", period=55, input="low"), ref_previous(L, 55, min)),
    *[(ind("macd", fast=12, slow=26, signal=9, output=o), ref_macd(C, 12, 26, 9, o))
      for o in ("line", "signal", "hist")],
    *[(ind("bbands", period=20, k=2.5, output=o), ref_bands(C, 20, 2.5, o))
      for o in ("upper", "middle", "lower")],
]  # fmt: skip
IDS = [f"{c.type}-{getattr(c, 'output', '')}-{'-'.join(map(str, c.params.model_dump().values()))}"
       for c, _ in CASES]  # fmt: skip


@pytest.mark.parametrize(("spec", "expected"), CASES, ids=IDS)
def test_matches_the_reference(spec: Any, expected: list[float]) -> None:  # T-B5
    got = compute_indicator(BARS, spec)
    assert got.dtype == np.float64
    np.testing.assert_allclose(got, expected, rtol=1e-9, atol=1e-9)


@pytest.mark.parametrize(("spec", "_"), CASES, ids=IDS)
def test_warmup_is_the_number_of_bars_without_a_value(spec: Any, _: object) -> None:
    got = compute_indicator(BARS, spec)
    n = warmup_bars(spec)
    assert np.isnan(got[:n]).all()
    assert not np.isnan(got[n:]).any()


@pytest.mark.parametrize(("spec", "_"), CASES, ids=IDS)
@settings(max_examples=15, deadline=None)
@given(t=st.integers(0, len(BARS) - 1))
def test_no_look_ahead(spec: Any, _: object, t: int) -> None:
    # Cutting off the future, or multiplying it by ten, leaves the past bit for bit equal.
    full = compute_indicator(BARS, spec)[: t + 1]
    np.testing.assert_array_equal(compute_indicator(BARS.iloc[: t + 1], spec), full)
    shocked = BARS.copy()
    for name in ("open", "high", "low", "close"):
        shocked.loc[t + 1 :, name] = shocked.loc[t + 1 :, name] * 10
    np.testing.assert_array_equal(compute_indicator(shocked, spec)[: t + 1], full)


@pytest.mark.parametrize(("spec", "_"), CASES, ids=IDS)
def test_short_history_gives_no_value(spec: Any, _: object) -> None:
    for n in (1, warmup_bars(spec)):
        got = compute_indicator(BARS.iloc[:n], spec)
        assert len(got) == n
        assert np.isnan(got).all()


def test_highest_and_lowest_exclude_the_current_bar() -> None:  # T-B6
    bars = bars_of([3.0, 5.0, 4.0, 9.0, 1.0, 2.0])
    np.testing.assert_array_equal(
        compute_indicator(bars, ind("highest", period=2)), [NAN, NAN, 5, 5, 9, 9]
    )
    np.testing.assert_array_equal(
        compute_indicator(bars, ind("lowest", period=2)), [NAN, NAN, 3, 4, 4, 1]
    )


# --------------------------------------------------------------------- cases by hand


def check(bars: pd.DataFrame, spec: Any, expected: list[float]) -> None:
    np.testing.assert_allclose(compute_indicator(bars, spec), expected, rtol=1e-12)


def test_rsi_by_hand() -> None:
    # Changes +2, -1, +3, 0. Period 2: averages start at up 1, down 0.5: 100 * 1 / 1.5.
    # Then up (1+3)/2 = 2, down 0.25: 100 * 2 / 2.25. Then up 1, down 0.125: the same.
    check(
        bars_of([10.0, 12.0, 11.0, 14.0, 14.0]),
        ind("rsi", period=2),
        [NAN, NAN, 100 / 1.5, 200 / 2.25, 200 / 2.25],
    )


def test_rsi_at_its_limits() -> None:
    up, down, flat = ([10.0, 11, 12, 13], [13.0, 12, 11, 10], [10.0, 10, 10, 10])
    for close, value in ((up, 100.0), (down, 0.0), (flat, 50.0)):
        check(bars_of(close), ind("rsi", period=2), [NAN, NAN, value, value])


def test_ema_by_hand() -> None:
    # Period 3, weight 1/2: starts at the mean 2 of 1, 2, 3; then (2+6)/2, (4+0)/2.
    check(bars_of([1.0, 2, 3, 6, 0.0]), ind("ema", period=3), [NAN, NAN, 2, 4, 2])


def test_atr_by_hand() -> None:
    # True ranges from the second bar: 3 (13-10), 5 (gap: 18-13), 1. Period 2:
    # the mean 4, then (4 + 1) / 2.
    bars = bars_of([10.0, 13, 18, 18], high=[10.0, 13, 18, 18.5], low=[9.0, 11, 17, 17.5])
    check(bars, ind("atr", period=2), [NAN, NAN, 4, 2.5])


def test_stddev_is_in_percent() -> None:
    # Returns +10% and -10%: mean 0, sample variance 200, in percent.
    check(bars_of([100.0, 110, 99]), ind("stddev", period=2), [NAN, NAN, math.sqrt(200)])


def test_a_window_without_movement() -> None:
    # 0.1 is not exact in binary, so a plain standard deviation would not be exactly zero.
    bars = bars_of([0.1] * 8)
    assert np.isnan(compute_indicator(bars, ind("zscore", period=6))).all()
    for output in ("upper", "middle", "lower"):
        got = compute_indicator(bars, ind("bbands", period=6, k=2, output=output))
        np.testing.assert_array_equal(got[5:], [0.1] * 3)
    np.testing.assert_array_equal(compute_indicator(bars, ind("stddev", period=6))[6:], [0.0] * 2)


def test_change_from_zero_volume_has_no_value() -> None:
    bars = bars_of([1.0, 1, 1, 1]).assign(volume=[5, 0, 10, 20])
    check(bars, ind("roc", period=1, input="volume"), [NAN, -100, NAN, 100])


def test_atr_ignores_its_input() -> None:
    a, b = (compute_indicator(BARS, ind("atr", period=5, input=i)) for i in ("close", "volume"))
    np.testing.assert_array_equal(a, b)


def test_bars_are_not_modified() -> None:
    before = BARS.copy()
    for spec, _ in CASES:
        compute_indicator(BARS, spec)
    pd.testing.assert_frame_equal(BARS, before)
