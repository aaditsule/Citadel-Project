"""Trading calendar and data checks (M1.6: T-D6, T-D7). All bars are made up."""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

import pandas as pd
import pytest
from typer.testing import CliRunner

from alphaillusion.cli import app
from alphaillusion.config import load_config
from alphaillusion.data.calendar import CalendarError, TradingCalendar, load_calendar
from alphaillusion.data.checks import (
    InstrumentChecks,
    check_bars,
    describe,
    summarise,
    universe_symbols,
    write_report,
)

REPO = Path(__file__).resolve().parents[2]
NSE = load_calendar(REPO / "configs" / "calendar" / "nse_holidays.csv")

# A small calendar: Wednesday 8 January is a holiday, Saturday 11 January a session.
CALENDAR = TradingCalendar(
    date(2020, 1, 1),
    date(2020, 12, 31),
    closed=frozenset({date(2020, 1, 8)}),
    sessions=frozenset({date(2020, 1, 11)}),
)
END = date(2020, 1, 14)
GOOD_DAYS = [date(2020, 1, d) for d in (6, 7, 9, 10, 13, 14)]


def bars(days: list[date] = GOOD_DAYS) -> pd.DataFrame:
    return pd.DataFrame(
        {
            "ts": pd.to_datetime(days).tz_localize("Asia/Kolkata"),
            "open": 100.0,
            "high": 101.0,
            "low": 99.0,
            "close": 100.0,
            "volume": 10,
        }
    )


def run(frame: pd.DataFrame, kind: str = "stocks", **options: object) -> InstrumentChecks:
    settings: dict[str, object] = {"end": END, "holdout_start": date(2020, 6, 1)} | options
    return check_bars(frame, "X", kind, CALENDAR, **settings)  # type: ignore[arg-type]


def names(result: InstrumentChecks) -> list[str]:
    return [f.check for f in result.findings]


# --------------------------------------------------------------------------- T-D6


def test_td6_clean_bars_have_no_findings() -> None:
    result = run(bars())
    assert result.findings == []
    assert (result.bars, result.first, result.last) == (6, date(2020, 1, 6), END)
    assert summarise([result]).passed


def test_td6_missing_day() -> None:
    result = run(bars([d for d in GOOD_DAYS if d.day != 9]))
    assert names(result) == ["missing_days"]
    assert result.days("missing_days") == [date(2020, 1, 9)]
    assert not summarise([result]).passed


def test_td6_bars_that_stop_early_are_missing_days() -> None:
    assert run(bars(GOOD_DAYS[:-2])).days("missing_days") == GOOD_DAYS[-2:]


def test_days_before_the_first_bar_are_not_missing() -> None:
    assert run(bars(GOOD_DAYS[3:])).findings == []


def test_missing_days_up_to_the_allowance_pass() -> None:
    frame = bars([d for d in GOOD_DAYS if d.day != 9])
    assert run(frame, max_missing_days=1).findings == []


def test_td6_duplicate_bar() -> None:
    result = run(bars([*GOOD_DAYS[:3], GOOD_DAYS[2], *GOOD_DAYS[3:]]))
    assert names(result) == ["duplicates"]
    assert result.days("duplicates") == [date(2020, 1, 9)]


def test_td6_two_bars_of_one_day_with_different_times() -> None:
    frame = bars([*GOOD_DAYS[:3], GOOD_DAYS[2], *GOOD_DAYS[3:]])
    frame.loc[3, "ts"] += pd.Timedelta(hours=9, minutes=15)
    result = run(frame)
    frame.loc[3, "close"] = 100.5
    result = run(frame)
    assert names(result) == ["duplicates", "time_of_day"]
    assert result.days("duplicates") == [date(2020, 1, 9)]
    first, second = result.findings[0].details
    assert first.startswith("2020-01-09 00:00:00: close +0.000% from the day before;")
    assert second.startswith("2020-01-09 09:15:00: close +0.500% from the day before;")
    assert "low +0.000% close +0.500%" in second
    # In the holdout: the day only.
    late = run(frame, holdout_start=date(2020, 1, 9))
    assert late.days("duplicates") == [date(2020, 1, 9)]
    assert late.findings[0].details == []


def test_daily_bar_not_stamped_midnight() -> None:
    frame = bars()
    frame.loc[2, "ts"] += pd.Timedelta(hours=9, minutes=15)
    result = run(frame)
    assert names(result) == ["time_of_day"]
    assert result.findings[0].details == ["2020-01-09 09:15:00"]
    assert summarise([result]).passed  # the freeze stamps it 00:00


def test_td6_repeats_dropped_earlier_are_still_reported() -> None:
    result = run(bars(), repeats_dropped=2)
    assert names(result) == ["duplicates"]
    assert "2 exact repeats" in result.findings[0].details[0]
    assert not summarise([result]).passed


def test_td6_zero_volume() -> None:
    frame = bars()
    frame.loc[1, "volume"] = 0
    for kind in ("stocks", "futures"):
        result = run(frame, kind)
        assert names(result) == ["zero_volume"]
        assert result.days("zero_volume") == [date(2020, 1, 7)]


@pytest.mark.parametrize(
    "change",
    [
        {"high": 98.0},  # high < low
        {"close": 101.5},  # close > high
        {"close": 98.5},
        {"open": 101.5},
        {"open": 98.5},
        {"low": 0.0},
        {"low": -1.0},
    ],
    ids=str,
)
def test_td6_inconsistent_prices(change: dict[str, float]) -> None:
    frame = bars()
    for column, value in change.items():
        frame.loc[2, column] = value
    result = run(frame)
    assert names(result) == ["ohlc"]
    assert result.days("ohlc") == [date(2020, 1, 9)]


def test_td6_bar_on_a_closed_day() -> None:
    days = sorted([*GOOD_DAYS, date(2020, 1, 8), date(2020, 1, 12)])
    result = run(bars(days))
    assert names(result) == ["unexpected_days"]
    assert result.days("unexpected_days") == [date(2020, 1, 8), date(2020, 1, 12)]


def test_special_session_is_noted_and_never_missing() -> None:
    result = run(bars(sorted([*GOOD_DAYS, date(2020, 1, 11)])))
    assert names(result) == ["special_sessions"]
    assert summarise([result]).passed
    assert run(bars()).findings == []


# --------------------------------------------------------------------------- T-D7


def test_td7_indices_may_have_zero_volume() -> None:
    frame = bars().assign(volume=0)
    assert run(frame, "indices").findings == []
    assert names(run(frame, "indices", allow_zero_volume=[])) == ["zero_volume"]


# -------------------------------------------------------------------------- jumps


def test_jump_is_for_review_and_not_a_failure() -> None:
    # 100 to 50 is -50%; back to 60 is +20% exactly, which is not above the limit.
    frame = bars()
    prices = [100.0, 50.0, 60.0, 60.0, 60.0, 60.0]
    for column in ("open", "high", "low", "close"):
        frame[column] = prices
    result = run(frame)
    assert names(result) == ["jumps"]
    assert result.findings[0].details == ["2020-01-07 -50.0%"]
    assert summarise([result]).passed


def test_no_jump_from_a_zero_price() -> None:
    frame = bars()
    for column in ("open", "high", "low", "close"):
        frame.loc[0, column] = 0.0
    assert names(run(frame)) == ["ohlc"]


def test_report_shows_no_size_from_the_holdout_period() -> None:
    frame = bars()
    for column in ("open", "high", "low", "close"):
        frame[column] = [100.0, 50.0, 50.0, 50.0, 150.0, 150.0]
    result = run(frame, holdout_start=date(2020, 1, 13))
    assert result.days("jumps") == [date(2020, 1, 7), date(2020, 1, 13)]
    assert result.findings[0].details == ["2020-01-07 -50.0%"]
    assert "200" not in result.model_dump_json().replace("2020", "")


def test_no_bars_at_all_is_a_failure() -> None:
    result = run(bars([]))
    assert names(result) == ["no_bars"]
    assert not summarise([result]).passed


# ------------------------------------------------------------------------ summary


def named(name: str, kind: str, days: list[date]) -> InstrumentChecks:
    return run(bars(days), kind).model_copy(update={"symbol": name})


def test_days_wrong_everywhere_point_at_the_calendar() -> None:
    sunday, gap = date(2020, 1, 12), date(2020, 1, 9)
    common = sorted([*(d for d in GOOD_DAYS if d != gap), sunday])
    young = [date(2020, 1, 10), sunday, date(2020, 1, 13), date(2020, 1, 14)]
    report = summarise(
        [named("I", "indices", common), named("S", "stocks", common), named("N", "stocks", young)]
    )
    assert report.missing_everywhere == [gap]  # N had not been listed yet
    assert report.unexpected_everywhere == [sunday]
    text = "\n".join(describe(report))
    assert "Missing in every instrument: 2020-01-09" in text
    assert "Not in the calendar, but traded: 2020-01-12" in text

    other = summarise([named("I", "indices", common), named("S", "stocks", GOOD_DAYS)])
    assert other.missing_everywhere == []  # S traded that day: the index bar is missing


def test_report_file(tmp_path: Path) -> None:
    report = summarise([run(bars())])
    path = write_report(report, tmp_path / "data")
    assert path.name == "checks.json"
    assert type(report).model_validate(json.loads(path.read_text(encoding="utf-8"))) == report


# ----------------------------------------------------------------------- calendar


def test_stored_calendar_covers_the_study() -> None:
    data = load_config(REPO / "configs" / "base.yaml").data
    assert NSE.first <= data.start
    assert NSE.last >= data.freeze_date


def test_stored_calendar_against_the_circulars() -> None:
    # Weekday holidays per NSE's yearly circulars, counted when their tables were read.
    planned = {2010: 11, 2011: 14, 2012: 15, 2013: 13, 2014: 17, 2015: 15, 2016: 15, 2017: 13}
    planned |= {2018: 16, 2019: 15, 2020: 12, 2021: 14, 2022: 13, 2023: 15, 2024: 14, 2025: 14}
    planned |= {2026: 15}
    later = {2014: 2, 2019: 2, 2024: 3, 2026: 1}  # elections and 22 January 2024
    for year, count in planned.items():
        closed = [d for d in NSE.closed if d.year == year]
        muhurat = [d for d in NSE.sessions if d.year == year and d.month >= 10 and d.weekday() < 5]
        assert len(closed) + len(muhurat) == count + later.get(year, 0), year


@pytest.mark.parametrize(
    ("day", "kind"),
    [
        (date(2013, 11, 14), "trading"),  # Moharram was moved to the 15th
        (date(2013, 11, 15), "closed"),
        (date(2012, 4, 28), "session"),  # system test on a Saturday
        (date(2014, 4, 24), "closed"),  # election in Mumbai
        (date(2023, 6, 28), "trading"),  # Bakri Id was moved to the 29th
        (date(2023, 6, 29), "closed"),
        (date(2024, 11, 1), "session"),  # Muhurat on a Friday
        (date(2020, 2, 1), "session"),  # budget on a Saturday
        (date(2020, 2, 2), "closed"),
        (date(2020, 2, 3), "trading"),
    ],
)
def test_stored_calendar_days(day: date, kind: str) -> None:
    assert NSE.kind(day) == kind


def test_date_outside_the_calendar_is_refused() -> None:
    with pytest.raises(CalendarError, match="outside"):
        NSE.trading_days(date(2026, 12, 1), date(2027, 1, 4))


HEAD = "# covers: 2020-01-01 to 2020-12-31\ndate,kind,description,source\n"


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("date,kind,description,source\n", "covers"),
        ("# covers: 2020-01-01 to 2020-12-31\nday\n", "columns"),
        (HEAD + "2020-01-08,closed,Holiday,\n", "source"),
        (HEAD + "2020-01-08,shut,Holiday,S\n", "kind"),
        (HEAD + "8 January,closed,Holiday,S\n", "not a date"),
        (HEAD + "2020-01-11,closed,Holiday,S\n", "weekend"),
        (HEAD + "2021-01-08,closed,Holiday,S\n", "outside"),
        (HEAD + "2020-01-08,closed,A,S\n2020-01-08,closed,B,S\n", "repeated"),
    ],
)
def test_malformed_calendar_is_refused(tmp_path: Path, text: str, message: str) -> None:
    path = tmp_path / "calendar.csv"
    path.write_text(text, encoding="utf-8")
    with pytest.raises(CalendarError, match=message):
        load_calendar(path)


def test_universe_symbols() -> None:
    data = load_config(REPO / "configs" / "base.yaml").data
    universe = data.universe.model_copy(
        update={"stocks_file": str(REPO / "configs/universe/nifty100_2026-11-30.csv")}
    )
    found = universe_symbols(universe)
    assert len(found) == 104
    assert found[0] == ("NIFTY 50", "indices")
    assert found[-1] == ("BANKNIFTY-FUT", "futures")


# ------------------------------------------------------------------------ command


def test_command_writes_the_report_and_fails_with_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("ALPHA_ARTIFACTS_DIR", str(tmp_path))
    gap = summarise([run(bars([d for d in GOOD_DAYS if d.day != 9]))])
    for report, code in ((gap, 1), (summarise([run(bars())]), 0)):
        monkeypatch.setattr("alphaillusion.data.checks.run_checks", lambda *_, r=report: r)
        result = CliRunner().invoke(app, ["data", "check"])
        assert result.exit_code == code, result.output
        stored = json.loads((tmp_path / "data" / "checks.json").read_text(encoding="utf-8"))
        assert stored["passed"] is (code == 0)


def test_command_without_fetched_data(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ALPHA_ARTIFACTS_DIR", str(tmp_path))
    result = CliRunner().invoke(app, ["data", "check"])
    assert result.exit_code == 1
    assert "was not fetched" in result.output
    assert not (tmp_path / "data" / "checks.json").exists()
