"""Transaction costs from component rates (docs/CONFIG.md section 6, docs/SDD.md 6.5).

Every side pays brokerage, exchange charge and SEBI fee, GST on those three, securities
transaction tax, stamp duty and slippage. Rates are fractions of traded notional.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

import numpy as np
from numpy.typing import NDArray

from alphaillusion.config.models import CappedBrokerage, CostsConfig, SegmentCosts
from alphaillusion.metrics import TRADING_DAYS

Side = Literal["buy", "sell"]
_SEGMENTS = {"stock": "equity_delivery", "index": "index_futures", "future": "index_futures"}


@dataclass(frozen=True)
class CostModel:
    """Costs of one profile for one market segment. ``segment`` None means no costs."""

    segment: SegmentCosts | None
    slippage_multiplier: float = 1.0

    @classmethod
    def from_config(cls, costs: CostsConfig, profile: str, kind: str) -> CostModel:
        """The model for an instrument: delivery rates for a stock, futures rates for an
        index or a future (D11)."""
        if kind not in _SEGMENTS:
            raise ValueError(f"unknown instrument kind {kind!r}: use {', '.join(_SEGMENTS)}")
        if profile not in costs.profiles:
            raise ValueError(f"unknown cost profile {profile!r}: use {', '.join(costs.profiles)}")
        chosen = costs.profiles[profile]
        if not chosen.enabled:
            return cls(segment=None)
        rates = chosen if chosen.inherit is None else costs.profiles[chosen.inherit]
        segment = rates.equity_delivery if kind == "stock" else rates.index_futures
        return cls(segment=segment, slippage_multiplier=chosen.slippage_multiplier)

    def cost(self, side: Side, notional: float) -> float:
        """Rupees paid on one order of ``notional`` rupees."""
        if notional < 0:
            raise ValueError("notional must not be negative")
        if self.segment is None:
            return 0.0
        s = self.segment
        if isinstance(s.brokerage, CappedBrokerage):
            brokerage = min(s.brokerage.rate * notional, s.brokerage.cap_inr)
        else:
            brokerage = s.brokerage * notional
        taxed = brokerage + (s.exchange_txn + s.sebi) * notional
        slippage = s.slippage_bps * self.slippage_multiplier / 10_000
        by_side = getattr(s.stt, side) + getattr(s.stamp, side) + slippage
        return float(taxed * (1 + s.gst_rate) + by_side * notional)

    def rate(self, side: Side) -> float:
        """Cost per rupee traded. A cap in rupees needs an order size; it is
        ``assumed_notional_inr`` of the config, whatever the price level."""
        if self.segment is None:
            return 0.0
        brokerage = self.segment.brokerage
        size = brokerage.assumed_notional_inr if isinstance(brokerage, CappedBrokerage) else 1.0
        return self.cost(side, size) / size

    @property
    def holding_rate(self) -> float:
        """Cost of rolling futures, per rupee held and trading day: the monthly rate
        spread evenly over 252 / 12 = 21 days."""
        if self.segment is None:
            return 0.0
        return self.segment.roll_cost_bps_per_month / 10_000 * 12 / TRADING_DAYS

    def daily(self, positions: NDArray[np.integer]) -> NDArray[np.float64]:
        """Cost of each day as a fraction of notional, for a window that starts flat.

        A change of position is charged at that day's open on the notional traded, so a
        flip pays for two. Every day with a position pays `holding_rate`. A position
        still open at the end is not charged an exit (D53).
        """
        held = np.asarray(positions, dtype=np.float64)
        traded = np.diff(held, prepend=0.0)
        return np.asarray(
            np.maximum(traded, 0.0) * self.rate("buy")
            + np.maximum(-traded, 0.0) * self.rate("sell")
            + np.abs(held) * self.holding_rate
        )
