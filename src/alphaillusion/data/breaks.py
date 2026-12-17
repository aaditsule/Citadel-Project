"""Breaks in a price series left by demergers the source did not adjust for (D47).

The frozen files keep such prices as delivered. ``data.price_breaks`` names the days,
and two rules follow: an instrument is left out of an era that contains one of its
breaks, and indicators never use prices from before a break.
"""

from __future__ import annotations

from datetime import date, timedelta

from alphaillusion.config.models import DataConfig, Era


def break_in_era(data: DataConfig, symbol: str, era: Era) -> date | None:
    """First break of ``symbol`` from the era's first in-sample to its last
    out-of-sample day, both included. None means the instrument may enter the era."""
    for day in data.price_breaks.get(symbol, []):
        if era.in_sample[0] <= day <= era.last_day:
            return day
    return None


def history_start(data: DataConfig, symbol: str, era: Era) -> date | None:
    """First day whose bars may be used for warm-up, or None if there is no limit.

    It is the day after the last break before the era: the bar of the break day can mix
    two price scales. Raises ``ValueError`` if the era itself contains a break.
    """
    inside = break_in_era(data, symbol, era)
    if inside is not None:
        raise ValueError(f"{symbol} has a price break on {inside}, inside the era")
    earlier = [d for d in data.price_breaks.get(symbol, []) if d < era.in_sample[0]]
    return max(earlier) + timedelta(days=1) if earlier else None
