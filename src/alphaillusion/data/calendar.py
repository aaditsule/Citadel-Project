"""NSE trading days, from a hand-kept file of exceptions (``data.calendar_file``).

The file lists every weekday on which NSE was closed and every special session held on
a weekend or holiday (Muhurat, budget Saturdays, system tests), each with its source.
A ``# covers: <first> to <last>`` line says which dates the list is complete for.
"""

from __future__ import annotations

import csv
import re
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path
from typing import Literal

DayKind = Literal["trading", "session", "closed"]
_COLUMNS = ["date", "kind", "description", "source"]
_COVERS = re.compile(r"# covers: (\d{4}-\d\d-\d\d) to (\d{4}-\d\d-\d\d)")
_SATURDAY = 5


class CalendarError(ValueError):
    """The calendar file is malformed, or was asked about a date it does not cover."""


@dataclass(frozen=True)
class TradingCalendar:
    first: date
    last: date
    closed: frozenset[date]
    """Weekdays without any trading."""
    sessions: frozenset[date]
    """Weekend days or holidays with a special session. A daily bar may or may not
    exist for them, depending on the data source."""

    def kind(self, day: date) -> DayKind:
        if not self.first <= day <= self.last:
            raise CalendarError(f"{day} is outside the calendar ({self.first} to {self.last})")
        if day in self.sessions:
            return "session"
        return "closed" if day.weekday() >= _SATURDAY or day in self.closed else "trading"

    def trading_days(self, start: date, end: date) -> list[date]:
        """Regular trading days from ``start`` to ``end``, inclusive; no special sessions."""
        days = (start + timedelta(days=k) for k in range((end - start).days + 1))
        return [day for day in days if self.kind(day) == "trading"]


def load_calendar(path: Path) -> TradingCalendar:
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError as exc:
        raise CalendarError(f"cannot read the trading calendar {path}: {exc.strerror}") from exc
    covers = [m for line in lines if (m := _COVERS.fullmatch(line))]
    if len(covers) != 1:
        raise CalendarError(f"{path} needs exactly one '# covers: <first> to <last>' line")
    first, last = (date.fromisoformat(text) for text in covers[0].groups())
    reader = csv.DictReader(line for line in lines if not line.startswith("#"))
    if reader.fieldnames != _COLUMNS:
        raise CalendarError(f"{path}: expected the columns {', '.join(_COLUMNS)}")

    days: dict[str, list[date]] = {"closed": [], "session": []}
    previous = date.min
    for row in reader:
        try:
            day = date.fromisoformat(row["date"])
        except (TypeError, ValueError) as exc:
            raise CalendarError(f"{path}: {row['date']!r} is not a date") from exc
        if day <= previous:
            raise CalendarError(f"{path}: {day} is repeated or out of order")
        if not first <= day <= last:
            raise CalendarError(f"{path}: {day} is outside the covered dates")
        if row["kind"] not in days or not row["description"] or not row["source"]:
            raise CalendarError(f"{path}: {day} needs a kind, a description and a source")
        if row["kind"] == "closed" and day.weekday() >= _SATURDAY:
            raise CalendarError(f"{path}: {day} is a weekend day and closed anyway")
        days[row["kind"]].append(day)
        previous = day
    return TradingCalendar(first, last, frozenset(days["closed"]), frozenset(days["session"]))
