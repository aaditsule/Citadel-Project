"""Transaction costs (M4.4: T-B8, and T-B9 as far as it concerns the costs themselves).

The rupee amounts are worked out by hand from the rates of docs/CONFIG.md section 6.
"""

from __future__ import annotations

from itertools import pairwise
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from hypothesis import given
from hypothesis import strategies as st

from alphaillusion.backtest.costs import CostModel
from alphaillusion.config import load_config
from alphaillusion.config.models import CostsConfig

CONFIGS = Path(__file__).resolve().parents[2] / "configs"
PROFILES = ["none", "low", "realistic", "high"]  # from cheap to dear


def costs() -> CostsConfig:
    loaded = load_config(CONFIGS / "costs.yaml").costs
    assert loaded is not None
    return loaded


def model(profile: str, kind: Any) -> CostModel:
    return CostModel.from_config(costs(), profile, kind)


# Delivery, Rs 100,000. Buy: STT 100, exchange 3.07, SEBI 0.10, GST 18% of 3.17 = 0.5706,
# stamp 15: 118.7406. Sell: the same without stamp: 103.7406. Slippage 5 bps = 50.
# Futures, Rs 1,500,000. Brokerage 0.03% = 450, capped at 20; exchange 27.45; SEBI 1.50;
# GST 18% of 48.95 = 8.811: 57.761. Buy adds stamp 30: 87.761. Sell adds STT 750: 807.761.
# Slippage 2 bps = 300. `low` has half the slippage, `high` three times.
BY_HAND = [
    ("stock", 100_000, "low", 118.7406 + 25, 103.7406 + 25),
    ("stock", 100_000, "realistic", 118.7406 + 50, 103.7406 + 50),
    ("stock", 100_000, "high", 118.7406 + 150, 103.7406 + 150),
    ("index", 1_500_000, "low", 87.761 + 150, 807.761 + 150),
    ("index", 1_500_000, "realistic", 87.761 + 300, 807.761 + 300),
    ("index", 1_500_000, "high", 87.761 + 900, 807.761 + 900),
]


@pytest.mark.parametrize(("kind", "notional", "profile", "buy", "sell"), BY_HAND)
def test_rupee_costs_by_hand(
    kind: str, notional: float, profile: str, buy: float, sell: float
) -> None:  # T-B8
    costs_of = model(profile, kind)
    assert costs_of.cost("buy", notional) == pytest.approx(buy, rel=1e-12)
    assert costs_of.cost("sell", notional) == pytest.approx(sell, rel=1e-12)
    # For these two amounts the rate used in returns is the same thing per rupee.
    assert costs_of.rate("buy") == pytest.approx(buy / notional, rel=1e-12)
    assert costs_of.rate("sell") == pytest.approx(sell / notional, rel=1e-12)


@pytest.mark.parametrize("kind", ["stock", "index", "future"])
def test_profile_none_is_exactly_zero(kind: str) -> None:  # T-B8
    free = model("none", kind)
    assert free.cost("buy", 1e6) == free.cost("sell", 1e6) == 0.0
    assert free.holding_rate == 0.0
    assert not free.daily(np.array([0, 1, 1, -1, 0])).any()


def test_brokerage_below_its_cap() -> None:
    # Rs 10,000 of futures: 0.03% is Rs 3, under the cap of 20. GST 18% of (3 + 0.183 + 0.01).
    expected = 3 + 0.183 + 0.01 + 0.18 * 3.193 + 0.2 + 2
    assert model("realistic", "index").cost("buy", 10_000) == pytest.approx(expected, rel=1e-12)


def test_futures_rate_uses_the_assumed_notional() -> None:
    costs_of = model("realistic", "index")
    assert costs_of.rate("sell") == pytest.approx(1107.761 / 1_500_000, rel=1e-12)
    assert costs_of.rate("sell") < costs_of.cost("sell", 10_000) / 10_000


def test_indices_and_futures_share_the_futures_rates() -> None:  # D11
    for side in ("buy", "sell"):
        assert model("realistic", "index").rate(side) == model("realistic", "future").rate(side)  # type: ignore[arg-type]


def test_daily_costs_by_hand() -> None:
    # Buy, hold, flip (sells twice the notional), hold, buy back. 2 bps a month of 21
    # trading days is charged on every day with a position.
    costs_of = model("realistic", "index")
    b, s, roll = costs_of.rate("buy"), costs_of.rate("sell"), 0.0002 / 21
    got = costs_of.daily(np.array([0, 1, 1, -1, -1, 0, 0], dtype=np.int8))
    np.testing.assert_allclose(got, [0, b + roll, roll, 2 * s + roll, roll, b, 0], rtol=1e-12)


def test_a_window_that_starts_in_a_position_pays_for_it() -> None:
    costs_of = model("realistic", "stock")
    np.testing.assert_allclose(
        costs_of.daily(np.array([1, 1, 0])), [costs_of.rate("buy"), 0, costs_of.rate("sell")]
    )


def test_a_position_open_at_the_end_is_not_charged_an_exit() -> None:  # D53
    costs_of = model("realistic", "stock")
    assert costs_of.daily(np.array([0, 1, 1])).sum() == costs_of.rate("buy")


@given(
    positions=st.lists(st.sampled_from([-1, 0, 1]), min_size=1, max_size=60),
    kind=st.sampled_from(["index", "stock"]),
)
def test_dearer_profiles_cost_more_every_day(positions: list[int], kind: str) -> None:  # T-B9
    held = np.array(positions if kind == "index" else [abs(p) for p in positions], dtype=np.int8)
    by_profile = [model(name, kind).daily(held) for name in PROFILES]
    for cheap, dear in pairwise(by_profile):
        assert (cheap <= dear).all()
    traded = np.diff(held, prepend=0) != 0
    for cheap, dear in pairwise(by_profile):
        assert (cheap[traded] < dear[traded]).all()


def test_bad_requests_are_refused() -> None:
    with pytest.raises(ValueError, match="missing"):
        model("missing", "stock")
    with pytest.raises(ValueError, match="option"):
        model("realistic", "option")
    with pytest.raises(ValueError, match="notional"):
        model("realistic", "stock").cost("buy", -1)
