"""The backtester against vectorbt on the grid families (M4.7: T-B7).

vectorbt is a test dependency only (D7). See `helpers.vbt_reference` for how the same
timeline is put to it. The rules written there for each family are those of D56.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Sequence
from pathlib import Path
from types import ModuleType
from typing import Any

import numpy as np
import pytest

from alphaillusion.backtest import CostModel, run_many
from alphaillusion.backtest.engine import strategy_returns
from alphaillusion.config import load_config
from alphaillusion.config.models import Era, SegmentCosts, SideRates, expand_values
from alphaillusion.generators.grid import full_grid
from alphaillusion.spec import StrategySpec, parse_and_validate, spec_hash
from helpers.bars import random_bars

ROOT = Path(__file__).resolve().parents[2]
BARS = random_bars(1400, seed=7)
DAYS = [d.date() for d in BARS["ts"]]
ERA = Era(in_sample=(DAYS[500], DAYS[1099]), oos=(DAYS[1100], DAYS[1399]))
WINDOWS = (slice(500, 1100), slice(1100, 1400))
FEE = 0.001  # on each side; more than the dearest side of the `realistic` profile for an index
FLAT = {"buy": 0.0, "sell": 0.0}
FREE = CostModel(segment=None)
FLAT_FEE = CostModel(
    segment=SegmentCosts(
        brokerage=FEE, stt=SideRates(**FLAT), exchange_txn=0, sebi=0, stamp=SideRates(**FLAT),
        gst_rate=0, slippage_bps=0,
    )
)  # fmt: skip
BATCH = 1000


@pytest.fixture(scope="module")
def ref() -> ModuleType:
    """Imported here because vectorbt takes seconds to load."""
    from helpers import vbt_reference

    return vbt_reference


def grid(ref: ModuleType, overlays: Sequence[dict[str, Any]] | None = None) -> list[Any]:
    """Every strategy of `configs/grid.yaml`, or its base strategies with other overlays."""
    config = load_config(ROOT / "configs" / "grid.yaml").grid
    assert config is not None
    families = {
        str(family): {name: expand_values(values) for name, values in params.items()}
        for family, params in config.families.items()
    }
    if overlays is None:
        overlays = [
            {"stop_loss_pct": stop, "max_holding_days": longest}
            for stop in config.risk_overlay.stop_loss_pct
            for longest in config.risk_overlay.max_holding_days
        ]
    return list(ref.cases(families, overlays))


def sample(cases: list[Any], size: int) -> list[Any]:
    """The same number from every family, drawn with a fixed seed."""
    rng = np.random.default_rng(1)
    names = list(dict.fromkeys(case.family for case in cases))
    out = []
    for name in names:
        own = [case for case in cases if case.family == name]
        out += [own[i] for i in rng.choice(len(own), size, replace=False)]
    return out


def parsed(raw: dict[str, Any]) -> StrategySpec:
    result = parse_and_validate(raw)
    assert result.spec is not None, result.reasons
    return result.spec


def fee_tolerance(positions: Any, window: slice) -> float:
    """How far two ways of charging one fee may differ, in the log of the final value.

    We subtract the fee from the day's return, as a fraction of the notional held.
    vectorbt takes it out of the order: what is bought is worth 1/(1 + fee) of the cash,
    and what is sold pays on its value at that moment. On a day with a return of r
    between the order and the close it was valued at, the two differ by a factor of
    1 + fee x (|r| + fee) to first order; 10% is added for the higher orders.
    """
    open_ = BARS["open"].to_numpy()[window]
    close = BARS["close"].to_numpy()
    before = close[window.start - 1 : window.stop - 1]
    change = np.diff(positions.astype(int), prepend=0)
    entered, left = change > 0, change < 0
    moves = (
        np.abs(close[window] / open_ - 1)[entered].sum() + np.abs(open_ / before - 1)[left].sum()
    )
    return float(1.1 * FEE * (moves + FEE * (entered.sum() + left.sum())))


def compare(ref: ModuleType, cases: list[Any]) -> Counter[str]:
    """Check every case in both windows; returns how much there was to compare."""
    signals = ref.Signals(BARS)
    seen: Counter[str] = Counter()
    for start in range(0, len(cases), BATCH):
        batch = cases[start : start + BATCH]
        results = run_many([parsed(ref.our_spec(c)) for c in batch], BARS, ERA, FREE, "future")
        offset = 0
        for number, window in enumerate(WINDOWS):
            free = ref.simulate(batch, signals, BARS, window, fee=0.0)
            paid = None if batch[0].long_short else ref.simulate(batch, signals, BARS, window, FEE)
            length = window.stop - window.start
            for i, (case, result) in enumerate(zip(batch, results, strict=True)):
                assert result.positions is not None, case
                held = result.positions[offset : offset + length]
                stats = (result.is_stats, result.oos_stats)[number]
                assert stats is not None
                # vectorbt's row t is our day t + 1, and nothing is ever held on our first day.
                assert held[0] == 0
                np.testing.assert_array_equal(held[1:], free.side[:-1, i], err_msg=str(case))
                assert stats.trades == free.trades[i], case
                seen["windows"] += 1
                seen["trades"] += stats.trades
                seen[case.family] += stats.trades
                seen["short days"] += int((held < 0).sum())
                if paid is None:
                    continue
                growth = np.prod(1 + strategy_returns(held, BARS, window, FREE))
                assert growth - 1 == pytest.approx(free.total_return[i], rel=1e-6, abs=1e-12), case

                assert stats.trades == paid.trades[i], case
                ours = np.log(np.prod(1 + strategy_returns(held, BARS, window, FLAT_FEE)))
                theirs = np.log(1 + paid.total_return[i])
                allowed = fee_tolerance(held, window)
                assert abs(ours - theirs) <= allowed + 1e-12, case
                if stats.trades:  # the fee itself is far larger than what is allowed
                    assert np.log(growth) - ours > 10 * allowed, case
            offset += length
    return seen


def test_the_cases_are_the_generator_s_grid(ref: ModuleType) -> None:
    """The rules are written here a second time; the strategies must be the same ones."""
    config = load_config(ROOT / "configs" / "grid.yaml").grid
    assert config is not None
    ours = [spec_hash(parsed(ref.our_spec(case))) for case in grid(ref)]
    generated = [spec_hash(spec) for spec in full_grid(config) if spec is not None]
    assert ours == generated


def test_a_sample_of_every_family(ref: ModuleType) -> None:  # T-B7
    cases = sample(grid(ref), 40)
    seen = compare(ref, cases)
    assert seen["windows"] == 8 * 40 * 2
    families = {case.family for case in cases}
    assert len(families) == 8
    assert min(seen[family] for family in families) > 50


@pytest.mark.slow
def test_the_whole_grid(ref: ModuleType) -> None:  # T-B7
    cases = grid(ref)
    assert len(cases) == 13_962
    compare(ref, cases)


def test_take_profit_with_the_other_exits(ref: ModuleType) -> None:
    """Not in the grid, but an LLM strategy may have it."""
    overlays = [
        {"take_profit_pct": 8},
        {"take_profit_pct": 8, "stop_loss_pct": 4, "max_holding_days": 15},
    ]
    compare(ref, sample(grid(ref, overlays), 10))


def test_long_short(ref: ModuleType) -> None:
    """Days held and trades. Returns are not compared: our shorts are kept at full notional
    from day to day (SDD 6.1), vectorbt's are not. There are no risk exits, because after
    one vectorbt cannot open the other side at the same open, as D54 does."""
    seen = compare(ref, sample(grid(ref, [{"long_short": True}]), 10))
    assert seen["short days"] > 1000
