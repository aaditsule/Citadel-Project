"""Returns and statistics (M4.5: T-B1, T-B2, T-B9, T-B12, T-B14, T-B15)."""

from __future__ import annotations

import csv
import re
from collections.abc import Callable
from fractions import Fraction
from itertools import pairwise
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from alphaillusion.backtest import BacktestResult, CostModel, run_backtest
from alphaillusion.backtest.engine import strategy_returns
from alphaillusion.backtest.market import Market
from alphaillusion.config import load_config
from alphaillusion.config.models import Era
from alphaillusion.data.store import read_parquet
from alphaillusion.spec import StrategySpec, parse_and_validate
from helpers.bars import closes, random_bars
from helpers.spec_strategies import spec_dicts

ROOT = Path(__file__).resolve().parents[2]
FIXTURES = ROOT / "tests" / "fixtures"
PROFILES = ["none", "low", "realistic", "high"]
BARS = random_bars(1400)
DAYS = [d.date() for d in BARS["ts"]]
ERA = Era(in_sample=(DAYS[600], DAYS[1099]), oos=(DAYS[1100], DAYS[1399]))


def costs(profile: str, kind: str) -> CostModel:
    loaded = load_config(ROOT / "configs" / "costs.yaml").costs
    assert loaded is not None
    return CostModel.from_config(loaded, profile, kind)


def parsed(raw: dict[str, Any]) -> StrategySpec:
    result = parse_and_validate(raw)
    assert result.spec is not None, result.reasons
    return result.spec


def two_means(up: str, down: str, fast: int, slow: int, **extra: Any) -> StrategySpec:
    def side(op: str) -> dict[str, Any]:
        return {"op": op, "left": {"ref": "fast"}, "right": {"ref": "slow"}}

    raw: dict[str, Any] = {
        "spec_version": 1,
        "name": "two means",
        "direction": "long_only",
        "indicators": [
            {"id": name, "type": "sma", "params": {"period": n}}
            for name, n in (("fast", fast), ("slow", slow))
        ],
        "entry": side(up),
        "exit": side(down),
    }
    if extra.get("direction") == "long_short":
        raw |= {"short_entry": side(down), "short_exit": side(up)}
    return parsed(raw | extra)


def always(**extra: Any) -> StrategySpec:
    """In the market from the second day of each window to its end."""
    price = {"left": {"price": "close"}, "right": {"const": 0}}
    return parsed(
        {
            "spec_version": 1,
            "name": "always",
            "direction": "long_only",
            "indicators": [{"id": "r", "type": "rsi", "params": {"period": 2}}],
            "entry": {"op": "gt", **price},
            "exit": {"op": "lt", "left": {"ref": "r"}, "right": {"const": -1}},
            **extra,
        }
    )


def joined(result: BacktestResult) -> tuple[Any, Any]:
    assert result.positions is not None
    assert result.returns is not None
    return result.positions, result.returns


# --------------------------------------------------------------------- golden cases


BY_HAND = {
    "sma_cross": (two_means("cross_above", "cross_below", 2, 4), "stock"),
    "risk_exits": (
        two_means(
            "gt", "lt", 2, 4,
            direction="long_short", risk={"stop_loss_pct": 0.5, "max_holding_days": 4},
        ),
        "index",
    ),
}  # fmt: skip
COSTS_BY_HAND = {
    "sma_cross": {"buy": Fraction("0.001687406"), "sell": Fraction("0.001537406"), "roll": 0},
    "risk_exits": {
        "buy": Fraction("387.761") / 1_500_000,
        "sell": Fraction("1107.761") / 1_500_000,
        "roll": Fraction(2, 10_000) / 21,
    },
}


def golden(name: str) -> list[dict[str, str]]:
    with (FIXTURES / "golden" / f"{name}.csv").open(encoding="utf-8", newline="") as handle:
        return [row for row in csv.DictReader(handle) if row["window"]]


def exact(formula: str, names: dict[str, Any] | None = None) -> Fraction:
    """Value of a formula from the CSV, in whole-number arithmetic."""
    assert re.fullmatch(r"[0-9a-z+*/() -]+", formula)
    text = re.sub(r"\b(\d+)\b", r"F(\1)", formula)
    return Fraction(eval(text, {"__builtins__": {}, "F": Fraction, **(names or {})}))


def tiny() -> tuple[pd.DataFrame, Era]:
    bars = read_parquet(FIXTURES / "bars_tiny.parquet")
    days = [d.date() for d in bars["ts"]]
    return bars, Era(in_sample=(days[4], days[19]), oos=(days[20], days[29]))


def run_golden(name: str, profile: str = "realistic") -> BacktestResult:
    spec, kind = BY_HAND[name]
    bars, era = tiny()
    return run_backtest(spec, bars, era, costs(profile, kind), kind)  # type: ignore[arg-type]


def test_the_golden_files_match_the_tiny_bars() -> None:
    bars, _ = tiny()
    for name in BY_HAND:
        rows = golden(name)
        assert [float(r["close"]) for r in rows] == bars["close"].tolist()[4:]
        assert [float(r["open"]) for r in rows] == bars["open"].tolist()[4:]
        assert [r["date"] for r in rows] == [str(d.date()) for d in bars["ts"]][4:]


@pytest.mark.parametrize("name", BY_HAND)
def test_golden_day_by_day(name: str) -> None:  # T-B1, T-B2
    rows = golden(name)
    net = [exact(r["gross"]) - exact(r["cost"], COSTS_BY_HAND[name]) for r in rows]
    np.testing.assert_allclose([float(r["net"]) for r in rows], [float(v) for v in net], rtol=1e-12)

    _, kind = BY_HAND[name]
    bars, _ = tiny()
    model = costs("realistic", kind)
    positions, returns = joined(run_golden(name))
    assert positions.tolist() == [int(r["position"]) for r in rows]
    np.testing.assert_allclose(returns, [float(v) for v in net], atol=1e-8)  # stored as float32
    for window in (slice(4, 20), slice(20, 30)):
        part = positions[window.start - 4 : window.stop - 4]
        got = strategy_returns(part, bars, window, model)
        want = [float(v) for v in net[window.start - 4 : window.stop - 4]]
        np.testing.assert_allclose(got, want, rtol=0, atol=1e-12)
        np.testing.assert_allclose(
            model.daily(part),
            [float(exact(r["cost"], COSTS_BY_HAND[name]))
             for r in rows[window.start - 4 : window.stop - 4]],
            rtol=0, atol=1e-15,
        )  # fmt: skip


# Exposure, Sharpe and excess Sharpe worked out from the CSV in whole-number arithmetic
# up to the final square root, outside this package.
STATISTICS = {
    ("sma_cross", "is"): (5 / 8, 3.8627785800999836, -0.6191108603616545, 2),
    ("sma_cross", "oos"): (3 / 10, 5.020285371198176, 4.20265316665134, 1),
    ("risk_exits", "is"): (1 / 4, 5.225070116002383, 3.5295653133852802, 3),
    ("risk_exits", "oos"): (0.0, -0.9216725182867126, -0.9216725182867126, 3),
}


@pytest.mark.parametrize(("name", "window"), STATISTICS)
def test_golden_statistics(name: str, window: str) -> None:  # T-B15
    result = run_golden(name)
    stats = result.is_stats if window == "is" else result.oos_stats
    assert stats is not None
    exposure, sharpe, excess, trades = STATISTICS[name, window]
    assert stats.exposure == pytest.approx(exposure, abs=1e-12)
    assert stats.sharpe == pytest.approx(sharpe, rel=1e-10)
    assert stats.excess_sharpe == pytest.approx(excess, rel=1e-10)
    assert stats.trades == trades
    assert stats.n_obs == (16 if window == "is" else 10)


# ------------------------------------------------------------------- simple identities


def test_constant_position_is_buy_and_hold_less_one_entry() -> None:  # T-B14
    model = costs("realistic", "stock")
    result = run_backtest(always(), BARS, ERA, model, "stock")
    _, returns = joined(result)
    open_, close = BARS["open"].to_numpy(), BARS["close"].to_numpy()
    for first, last in ((600, 1099), (1100, 1399)):
        part = returns[first - 600 : last - 599].astype(np.float64)
        assert part[0] == 0
        # Growth from the open of the second day to the last close, after one entry.
        gross = close[last] / open_[first + 1]
        entry_day = close[first + 1] / open_[first + 1]
        expected = gross * (entry_day - model.rate("buy")) / entry_day
        assert np.prod(1 + part) == pytest.approx(expected, rel=1e-5)


@pytest.mark.parametrize("side", [1, -1])
def test_held_days_earn_the_benchmark(side: int) -> None:  # T-B15
    window = slice(600, 1100)
    held = np.full(500, side, dtype=np.int8)
    got = strategy_returns(held, BARS, window, costs("none", "index"))
    excess = got - side * Market(BARS).benchmark(window)
    assert (excess[1:] == 0).all()  # the first day is an entry at the open


def test_flat_days_earn_nothing() -> None:
    flat = np.zeros(300, dtype=np.int8)
    for profile in PROFILES:
        assert not strategy_returns(flat, BARS, slice(0, 300), costs(profile, "index")).any()


def test_the_first_bar_of_all_has_no_benchmark_return() -> None:
    got = Market(closes(100.0, 110.0, 99.0)).benchmark(slice(0, 3))
    np.testing.assert_allclose(got, [0.0, 0.1, -0.1], rtol=1e-12)


def test_dearer_profiles_earn_less_every_day() -> None:  # T-B9
    @settings(max_examples=80, deadline=None, suppress_health_check=[HealthCheck.too_slow])
    @given(raw=spec_dicts(), kind=st.sampled_from(["index", "stock", "future"]))
    def check(raw: dict[str, Any], kind: Any) -> None:
        spec = parsed(raw)
        results = [run_backtest(spec, BARS, ERA, costs(p, kind), kind) for p in PROFILES]
        if results[0].status == "not_applicable":
            return
        for cheap, dear in pairwise(results):
            (p1, r1), (p2, r2) = joined(cheap), joined(dear)
            np.testing.assert_array_equal(p1, p2)
            assert (r1 >= r2).all()
            for a, b in ((cheap.is_stats, dear.is_stats), (cheap.oos_stats, dear.oos_stats)):
                assert a is not None
                assert b is not None
                assert a.return_ann is not None
                assert b.return_ann is not None
                assert a.return_ann >= b.return_ann

    check()


# -------------------------------------------------------------------- results and status


def test_no_trades_has_no_sharpe() -> None:  # T-B12
    never = {"op": "lt", "left": {"price": "close"}, "right": {"const": 0}}
    result = run_backtest(always(entry=never), BARS, ERA, costs("realistic", "index"), "index")
    assert result.status == "no_trades"
    for stats in (result.is_stats, result.oos_stats):
        assert stats is not None
        assert (stats.sharpe, stats.excess_sharpe, stats.skew, stats.kurt) == (None,) * 4
        assert (stats.trades, stats.exposure, stats.return_ann, stats.turnover) == (0, 0, 0, 0)
    assert not joined(result)[1].any()


def test_not_applicable_has_no_numbers() -> None:
    volume = [{"id": "r", "type": "rsi", "input": "volume", "params": {"period": 2}}]
    result = run_backtest(always(indicators=volume), BARS, ERA, costs("none", "index"), "index")
    assert result.status == "not_applicable"
    assert (result.returns, result.positions, result.is_stats, result.oos_stats) == (None,) * 4


def test_without_out_of_sample_bars() -> None:
    model = costs("realistic", "index")
    full = run_backtest(always(), BARS, ERA, model, "index")
    cut = run_backtest(always(), BARS.iloc[:1100], ERA, model, "index")
    assert cut.oos_stats is None
    assert cut.is_stats == full.is_stats
    np.testing.assert_array_equal(joined(cut)[1], joined(full)[1][:500])


def test_results_are_compact() -> None:
    positions, returns = joined(run_golden("risk_exits"))
    assert (positions.dtype, returns.dtype) == (np.int8, np.float32)
    assert len(positions) == len(returns) == 26


def test_an_impossible_price_is_an_error_and_not_a_number() -> None:
    bad = BARS.copy()
    bad.loc[700, ["open", "high", "low", "close"]] = 0.0
    result = run_backtest(always(), bad, ERA, costs("none", "index"), "index")
    assert result.status == "error"
    assert result.error is not None
    assert "not finite" in result.error
    assert result.is_stats is None


def test_statistics_use_the_unrounded_returns() -> None:
    model = costs("realistic", "index")
    spec = two_means("gt", "lt", 5, 20)
    result = run_backtest(spec, BARS, ERA, model, "index")
    positions, _ = joined(result)
    r = strategy_returns(positions[:500], BARS, slice(600, 1100), model)
    check: dict[str, Callable[[], float]] = {
        "sharpe": lambda: r.mean() / r.std(ddof=1) * 252**0.5,
        "return_ann": lambda: r.mean() * 252,
        "vol_ann": lambda: r.std(ddof=1) * 252**0.5,
        "turnover": lambda: np.abs(np.diff(positions[:500], prepend=0)).mean() * 252,
    }
    for name, value in check.items():
        assert getattr(result.is_stats, name) == pytest.approx(value(), rel=1e-12)
