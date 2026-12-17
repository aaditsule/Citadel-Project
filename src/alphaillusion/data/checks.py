"""Data checks run after a fetch and before the freeze (docs/BROKER_Zerodha.md
section 9).

The checks look at all bars, the holdout period included, because bad holdout data
could not be repaired after the freeze. What they report about that period is limited
to dates and counts: no price, return or size from it appears in the report.
"""

from __future__ import annotations

import json
from collections.abc import Iterable, Sequence
from datetime import date
from pathlib import Path
from typing import Literal

import pandas as pd
from pydantic import BaseModel, ConfigDict

from alphaillusion.config.models import DataConfig, InstrumentClass, UniverseConfig
from alphaillusion.data.calendar import TradingCalendar, load_calendar
from alphaillusion.data.kite_fetch import RawBars, read_raw_bars
from alphaillusion.data.kite_format import FUTURE_SUFFIX
from alphaillusion.data.universe import load_stock_list

JUMP_THRESHOLD = 0.20
"""Absolute daily return above which a bar is reviewed against corporate actions."""

CheckName = Literal[
    "no_bars",
    "missing_days",
    "unexpected_days",
    "duplicates",
    "time_of_day",
    "zero_volume",
    "ohlc",
    "jumps",
    "special_sessions",
    "before_listing",
]
Outcome = Literal["fail", "review", "note"]
"""``fail`` needs a repair or a written explanation, ``review`` a look by a person,
``note`` nothing."""
_OUTCOME: dict[CheckName, Outcome] = {
    "no_bars": "fail",
    "missing_days": "fail",
    "unexpected_days": "fail",
    "duplicates": "fail",
    "time_of_day": "note",
    "zero_volume": "fail",
    "ohlc": "fail",
    "jumps": "review",
    "special_sessions": "note",
    "before_listing": "note",
}


class _Frozen(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Finding(_Frozen):
    check: CheckName
    outcome: Outcome
    days: list[date]
    """The days concerned, in order."""
    details: list[str] = []
    """For jumps before the holdout: the return of each day, as ``<date> <return>``. For
    ``time_of_day``: the full timestamps. For repeats before the holdout: how the bars
    of the day differ."""


class InstrumentChecks(_Frozen):
    symbol: str
    kind: InstrumentClass
    bars: int
    first: date | None
    last: date | None
    findings: list[Finding]

    def days(self, check: CheckName) -> list[date]:
        return [day for f in self.findings if f.check == check for day in f.days]


class CheckReport(_Frozen):
    passed: bool
    """No finding with outcome ``fail``."""
    instruments: list[InstrumentChecks]
    missing_everywhere: list[date]
    """Days that no instrument has although at least one index should: more likely an
    error in the calendar than in the data."""
    unexpected_everywhere: list[date]
    """Unexpected days that every index has: likewise."""


def check_bars(
    bars: pd.DataFrame,
    symbol: str,
    kind: InstrumentClass,
    calendar: TradingCalendar,
    *,
    end: date,
    holdout_start: date,
    max_missing_days: int = 0,
    allow_zero_volume: Iterable[InstrumentClass] = ("indices",),
    repeats_dropped: int = 0,
    before_listing: Sequence[date] = (),
) -> InstrumentChecks:
    """Check the daily bars of one instrument. ``bars`` has the columns of SDD 5.1 in
    time order; repeated timestamps are allowed and reported. Days are expected from
    the first bar to ``end``. ``repeats_dropped`` counts exact repeats, and
    ``before_listing`` gives the days of pre-listing bars, that were removed before."""
    if bars.empty:
        finding = Finding(check="no_bars", outcome="fail", days=[])
        return InstrumentChecks(
            symbol=symbol, kind=kind, bars=0, first=None, last=None, findings=[finding]
        )
    day = bars["ts"].dt.date
    present = set(day)
    first, last = min(present), max(present)
    findings: list[Finding] = []

    def found(check: CheckName, days: Iterable[date], details: Sequence[str] = ()) -> None:
        listed = sorted(days)
        if listed:
            findings.append(
                Finding(check=check, outcome=_OUTCOME[check], days=listed, details=list(details))
            )

    missing = [d for d in calendar.trading_days(first, end) if d not in present]
    if len(missing) > max_missing_days:
        found("missing_days", missing)
    found("unexpected_days", (d for d in present if calendar.kind(d) == "closed"))
    found("special_sessions", (d for d in present if calendar.kind(d) == "session"))
    found("before_listing", before_listing)
    # By day, not by timestamp: two bars of one day may carry different times.
    repeated = list(day[day.duplicated()])
    if repeated or repeats_dropped:
        dropped = [f"{repeats_dropped} exact repeats were dropped"] if repeats_dropped else []
        dropped += _compare_repeats(bars, day, holdout_start)
        findings.append(
            Finding(check="duplicates", outcome="fail", days=sorted(repeated), details=dropped)
        )
    odd = bars["ts"] != bars["ts"].dt.normalize()
    found("time_of_day", day[odd], [f"{ts:%Y-%m-%d %H:%M:%S}" for ts in bars["ts"][odd]])
    if kind not in set(allow_zero_volume):
        found("zero_volume", day[bars["volume"] == 0])
    low, high = bars["low"], bars["high"]
    consistent = (
        (low > 0)
        & (low <= bars["open"])
        & (bars["open"] <= high)
        & (low <= bars["close"])
        & (bars["close"] <= high)
    )
    found("ohlc", day[~consistent])
    change = bars["close"] / bars["close"].shift(1) - 1
    # A return from a zero price means nothing; the price itself is an ohlc failure.
    jump = (change.abs() > JUMP_THRESHOLD) & (bars["close"].shift(1) > 0)
    sizes = [
        f"{d} {size:+.1%}"
        for d, size in zip(day[jump], change[jump], strict=True)
        if d < holdout_start
    ]
    found("jumps", day[jump], sizes)
    return InstrumentChecks(
        symbol=symbol, kind=kind, bars=len(bars), first=first, last=last, findings=findings
    )


def _compare_repeats(bars: pd.DataFrame, day: pd.Series, holdout_start: date) -> list[str]:
    """For each day with several bars: how every later bar differs from the first, and
    the return of every bar's close from the day before, to tell which one fits. Days in
    the holdout are left out."""
    lines = []
    for repeated in sorted(set(day[day.duplicated() & (day < holdout_start)])):
        same = bars[day == repeated]
        first = same.iloc[0]
        before = bars["close"][day < repeated]
        for _, bar in same.iterrows():
            text = f"{repeated} {bar['ts']:%H:%M:%S}:"
            if len(before):
                text += f" close {bar['close'] / before.iloc[-1] - 1:+.3%} from the day before;"
            for name in ("open", "high", "low", "close", "volume"):
                ratio = f"{bar[name] / first[name] - 1:+.3%}" if first[name] else "n/a"
                text += f" {name} {ratio}"
            lines.append(text + " vs the first bar")
    return lines


def summarise(instruments: Sequence[InstrumentChecks]) -> CheckReport:
    indices = [i for i in instruments if i.kind == "indices"]
    missing: set[date] = set()
    unexpected: set[date] = set()
    if indices:
        missing = set.union(*(set(i.days("missing_days")) for i in indices))
        for other in instruments:
            # An instrument that did not exist yet says nothing about the day.
            absent = set(other.days("missing_days"))
            missing = {d for d in missing if other.first is None or d < other.first or d in absent}
        unexpected = set.intersection(*(set(i.days("unexpected_days")) for i in indices))
    return CheckReport(
        passed=all(f.outcome != "fail" for i in instruments for f in i.findings),
        instruments=list(instruments),
        missing_everywhere=sorted(missing),
        unexpected_everywhere=sorted(unexpected),
    )


def universe_symbols(universe: UniverseConfig) -> list[tuple[str, InstrumentClass]]:
    """Every instrument of the universe by project name, without asking Kite."""
    assert universe.stocks_file is not None  # filled by DataConfig
    stocks = load_stock_list(Path(universe.stocks_file)).symbols
    return [
        *((symbol, "indices") for symbol in universe.indices),
        *((symbol, "stocks") for symbol in stocks),
        *((name + FUTURE_SUFFIX, "futures") for name in universe.futures),
    ]


def read_instrument_bars(
    data: DataConfig, data_dir: Path, symbol: str
) -> tuple[RawBars, list[date]]:
    """The daily bars to check and freeze, and the days of the bars left out because they
    lie before ``data.listed_from`` (D43). Holdout period included, as in
    `read_raw_bars`; the raw responses are not changed."""
    raw = read_raw_bars(data_dir / "raw", symbol, "day", data.start, data.freeze_date)
    listed = data.listed_from.get(symbol)
    if listed is None:
        return raw, []
    early = raw.bars["ts"].dt.date < listed
    kept = RawBars(raw.bars[~early].reset_index(drop=True), raw.duplicates_dropped)
    return kept, list(raw.bars["ts"].dt.date[early])


def run_checks(
    data: DataConfig, data_dir: Path, holdout_start: date, symbols: Sequence[str] | None = None
) -> CheckReport:
    """Check the fetched daily bars of the whole universe, or of ``symbols`` only.

    Raises `RawDataError` if an instrument was not fetched completely."""
    calendar = load_calendar(Path(data.calendar_file))
    universe = universe_symbols(data.universe)
    if symbols is not None:
        unknown = sorted(set(symbols) - {symbol for symbol, _ in universe})
        if unknown:
            raise ValueError(f"not in the universe: {', '.join(unknown)}")
        universe = [(symbol, kind) for symbol, kind in universe if symbol in set(symbols)]
    results = []
    for symbol, kind in universe:
        raw, early = read_instrument_bars(data, data_dir, symbol)
        results.append(
            check_bars(
                raw.bars,
                symbol,
                kind,
                calendar,
                end=data.freeze_date,
                holdout_start=holdout_start,
                max_missing_days=data.checks.max_missing_days,
                allow_zero_volume=data.checks.allow_zero_volume,
                repeats_dropped=raw.duplicates_dropped,
                before_listing=early,
            )
        )
    return summarise(results)


def write_report(report: CheckReport, data_dir: Path) -> Path:
    path = data_dir / "checks.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(report.model_dump(mode="json"), indent=1, ensure_ascii=False)
    path.write_text(text + "\n", encoding="utf-8", newline="\n")
    return path


def _days(days: Sequence[date], limit: int = 12) -> str:
    shown = ", ".join(map(str, days[:limit]))
    return shown + (f" and {len(days) - limit} more" if len(days) > limit else "")


def describe(report: CheckReport) -> list[str]:
    """Lines for the terminal: counts per check, then what points at the calendar."""
    lines = []
    for check, outcome in _OUTCOME.items():
        hit = [(i, f) for i in report.instruments for f in i.findings if f.check == check]
        if hit:
            days = sum(len(f.days) for _, f in hit)
            names = ", ".join(i.symbol for i, _ in hit[:6]) + (", ..." if len(hit) > 6 else "")
            lines.append(f"{outcome:<6} {check:<16} {len(hit)} instruments, {days} days: {names}")
    if report.missing_everywhere:
        lines.append(f"Missing in every instrument: {_days(report.missing_everywhere)}")
    if report.unexpected_everywhere:
        lines.append(f"Not in the calendar, but traded: {_days(report.unexpected_everywhere)}")
    for i in report.instruments:
        if i.kind != "stocks":
            lines.append(f"{i.symbol}: {i.bars:,} bars, {i.first} to {i.last}")
    verdict = "All checks passed." if report.passed else "Some checks failed."
    return [*lines, verdict]
