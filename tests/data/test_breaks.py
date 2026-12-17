"""T-D13: stocks whose prices are not adjusted for a demerger (D47)."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import pytest
from pydantic import ValidationError

from alphaillusion.config import load_config
from alphaillusion.config.models import DataConfig, Era
from alphaillusion.data.breaks import break_in_era, history_start
from alphaillusion.data.universe import load_stock_list

ROOT = Path(__file__).resolve().parents[2]
ERA = Era(
    in_sample=(date(2015, 1, 1), date(2016, 12, 31)), oos=(date(2017, 1, 1), date(2017, 12, 31))
)


def config(*days: date) -> DataConfig:
    return DataConfig(price_breaks={"AAA": list(days)})


@pytest.mark.parametrize(
    ("day", "inside"),
    [
        (date(2014, 12, 31), False),
        (date(2015, 1, 1), True),  # first in-sample day
        (date(2016, 5, 3), True),
        (date(2017, 12, 31), True),  # last out-of-sample day
        (date(2018, 1, 1), False),
    ],
)
def test_break_in_either_window_is_found(day: date, inside: bool) -> None:
    assert break_in_era(config(day), "AAA", ERA) == (day if inside else None)


def test_first_of_several_breaks_is_reported() -> None:
    data = config(date(2012, 1, 2), date(2015, 6, 3), date(2016, 3, 15))
    assert break_in_era(data, "AAA", ERA) == date(2015, 6, 3)


def test_other_instruments_are_unaffected() -> None:
    data = config(date(2016, 5, 3))
    assert break_in_era(data, "BBB", ERA) is None
    assert history_start(data, "BBB", ERA) is None


def test_history_starts_after_the_last_break_before_the_era() -> None:
    # The bar of the break day itself can mix two price scales, so it is left out too.
    data = config(date(2012, 1, 2), date(2013, 3, 4), date(2019, 1, 1))
    assert history_start(data, "AAA", ERA) == date(2013, 3, 5)


def test_history_is_unlimited_without_an_earlier_break() -> None:
    assert history_start(config(date(2019, 1, 1)), "AAA", ERA) is None


def test_history_of_an_era_with_a_break_is_refused() -> None:
    with pytest.raises(ValueError, match="2016-05-03"):
        history_start(config(date(2016, 5, 3)), "AAA", ERA)


@pytest.mark.parametrize(
    "days", [[], [date(2016, 1, 4), date(2015, 1, 5)], [date(2015, 1, 5), date(2015, 1, 5)]]
)
def test_break_dates_must_be_present_and_increasing(days: list[date]) -> None:
    with pytest.raises(ValidationError, match="price_breaks"):
        DataConfig(price_breaks={"AAA": days})


def test_stocks_left_out_per_era() -> None:
    # Worked out by hand from the dates in D47 and the windows in D13.
    base = load_config(ROOT / "configs" / "base.yaml")
    out = {
        name: {s for s in base.data.price_breaks if break_in_era(base.data, s, era)}
        for name, era in base.splits.eras.items()
    }
    assert out == {
        "E-A": {"CGPOWER", "ADANIENT", "GRASIM"},
        "E-B": {"CGPOWER", "ADANIENT", "GRASIM"},
        "E-C": {"ADANIENT", "GRASIM", "MOTHERSON"},
        "E-H": {"MOTHERSON", "SIEMENS", "VEDL"},
    }


def test_listed_stocks_are_in_the_universe() -> None:
    # A misspelt symbol would silently switch the rule off.
    data = load_config(ROOT / "configs" / "base.yaml").data
    assert data.universe.stocks_file is not None
    assert set(data.price_breaks) <= set(load_stock_list(ROOT / data.universe.stocks_file).symbols)
