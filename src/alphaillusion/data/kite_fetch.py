"""Resumable download of raw Kite responses (docs/BROKER_Zerodha.md section 6).

Layout under ``artifacts/data/raw/``::

    instruments_<date>.csv                                     Kite's instrument list
    kite/<interval>/<symbol>/<batch>/<start>_<end>.json        one response, verbatim
    fetch_journal.jsonl                                        one line per stored response

A response is stored first and journaled second, so the journal never names a file
that is not complete. Running again fetches only what the journal does not cover.

All windows of one instrument come from one batch, meaning one calendar day in India
(and one ``--refetch`` round). Kite adjusts old prices when a stock splits, so windows
fetched on different days might not fit together; an instrument left half done
overnight is therefore started again.

The raw files include the holdout period. Only the data checks and the freeze may read
them (`read_raw_bars`); everything else goes through `alphaillusion.data.store`.
"""

from __future__ import annotations

import hashlib
import json
import os
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd
from pydantic import AwareDatetime, BaseModel, ConfigDict, ValidationError

from alphaillusion.config.models import DataConfig, Interval, KiteConfig, UniverseConfig
from alphaillusion.data.bars import IST, check_symbol, normalise_bars
from alphaillusion.data.kite import CandlePage, KiteClient, KiteError, KiteResponseError
from alphaillusion.data.kite_format import parse_candles, resolve_instruments
from alphaillusion.data.source import Instrument
from alphaillusion.data.universe import load_stock_list
from alphaillusion.log import get_logger

Span = tuple[date, date]
"""First and last day, both inclusive."""

_DAY = timedelta(days=1)
_log = get_logger("data.fetch")


class FetchError(KiteError):
    """The fetch cannot start or continue as asked."""


class RawDataError(KiteError):
    """Stored responses are incomplete, altered or contradict each other."""


# ------------------------------------------------------------------------ windows


def split_windows(start: date, end: date, max_days: int) -> list[Span]:
    """Cut ``start`` to ``end`` into consecutive spans of at most ``max_days`` days."""
    if max_days < 1:
        raise ValueError(f"max_days must be at least 1, got {max_days}")
    out = []
    while start <= end:
        last = min(end, start + timedelta(days=max_days - 1))
        out.append((start, last))
        start = last + _DAY
    return out


def missing_spans(start: date, end: date, covered: Iterable[Span]) -> list[Span]:
    """The parts of ``start`` to ``end`` that no span in ``covered`` contains."""
    out = []
    for first, last in sorted(covered):
        if first > end:
            break
        if first > start:
            out.append((start, first - _DAY))
        start = max(start, last + _DAY)
    if start <= end:
        out.append((start, end))
    return out


# ------------------------------------------------------------------------ journal


class JournalEntry(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    symbol: str
    interval: Interval
    start: date
    end: date
    batch: str
    file: str
    """Path relative to the raw directory, with forward slashes."""
    sha256: str
    rows: int
    instrument_token: int
    fetched_at: AwareDatetime


class _Refetch(BaseModel):
    """Marks the start of a ``--refetch``: the interval's entries above it no longer count."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    refetch: Interval
    started_at: AwareDatetime


class Journal:
    def __init__(self, raw_dir: Path) -> None:
        self._raw = raw_dir
        self._path = raw_dir / "fetch_journal.jsonl"
        self.rounds: dict[str, int] = {}
        """How many times ``--refetch`` was used, per interval."""
        self._entries: dict[tuple[str, str], list[JournalEntry]] = {}
        self._read()

    def _read(self) -> None:
        if not self._path.exists():
            return
        content = self._path.read_bytes()
        # A line without its newline was cut off by a crash. Its response is stored
        # but unconfirmed, so the line is dropped and the window is fetched again.
        whole = content[: content.rfind(b"\n") + 1]
        if whole != content:
            _log.warning("the last journal line is incomplete; that window is fetched again")
            with self._path.open("r+b") as handle:
                handle.truncate(len(whole))
        for number, line in enumerate(whole.decode("utf-8").splitlines(), start=1):
            try:
                if "refetch" in json.loads(line):
                    self._forget(_Refetch.model_validate_json(line).refetch)
                else:
                    self._remember(JournalEntry.model_validate_json(line))
            except (ValueError, ValidationError) as exc:
                raise RawDataError(f"{self._path}, line {number} is damaged") from exc

    def _forget(self, interval: Interval) -> None:
        self._entries = {key: v for key, v in self._entries.items() if key[1] != interval}
        self.rounds[interval] = self.rounds.get(interval, 0) + 1

    def _remember(self, entry: JournalEntry) -> None:
        self._entries.setdefault((entry.symbol, entry.interval), []).append(entry)

    def _append(self, record: BaseModel) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        with self._path.open("ab") as handle:
            handle.write(record.model_dump_json().encode() + b"\n")
            handle.flush()
            os.fsync(handle.fileno())

    def add(self, entry: JournalEntry) -> None:
        self._append(entry)
        self._remember(entry)

    def start_refetch(self, interval: Interval, now: datetime) -> None:
        self._append(_Refetch(refetch=interval, started_at=now))
        self._forget(interval)

    def entries(self, symbol: str, interval: Interval) -> list[JournalEntry]:
        """The instrument's latest batch by start date, without entries whose file is
        missing or no longer has the recorded content."""
        every = self._entries.get((symbol, interval), [])
        # By file: a window fetched again after damage replaces its earlier entry.
        latest = {e.file: e for e in every if e.batch == every[-1].batch}
        return sorted((e for e in latest.values() if self._intact(e)), key=lambda e: e.start)

    def _intact(self, entry: JournalEntry) -> bool:
        path = self._raw / entry.file
        return path.is_file() and _sha256(path.read_bytes()) == entry.sha256


def _sha256(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def _write(path: Path, content: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    try:
        temporary.write_bytes(content)
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


# ----------------------------------------------------------------------- assembly


@dataclass(frozen=True, eq=False)
class RawBars:
    bars: pd.DataFrame
    """SDD 5.1 form, sorted, one row per timestamp."""
    duplicates_dropped: int
    """Exact repeats of another row."""


def assemble(pages: Sequence[bytes], what: str) -> RawBars:
    """Join candle responses. Exact repeats are dropped and counted; two different
    candles for one timestamp raise `RawDataError`, since neither can be preferred."""
    frames = [parse_candles(body) for body in pages] or [parse_candles(_EMPTY)]
    joined = pd.concat(frames, ignore_index=True)
    unique = joined.drop_duplicates()
    clash = unique["ts"][unique["ts"].duplicated()]
    if len(clash):
        raise RawDataError(
            f"{what}: {len(clash)} timestamps have two candles, first {clash.iloc[0]}"
        )
    ordered = unique.sort_values("ts", ignore_index=True)
    return RawBars(normalise_bars(ordered), len(joined) - len(unique))


_EMPTY = b'{"data": {"candles": []}}'


def read_raw_bars(
    raw_dir: Path, symbol: str, interval: Interval, start: date, end: date
) -> RawBars:
    """Bars built from the stored responses, **holdout period included**. For the data
    checks and the freeze only. Raises `RawDataError` unless every day from ``start``
    to ``end`` was fetched and every file is unchanged."""
    return _read(Journal(raw_dir), raw_dir, symbol, interval, start, end)


def _read(
    journal: Journal, raw_dir: Path, symbol: str, interval: Interval, start: date, end: date
) -> RawBars:
    entries = journal.entries(symbol, interval)
    gaps = missing_spans(start, end, [(e.start, e.end) for e in entries])
    if gaps:
        raise RawDataError(
            f"{symbol} ({interval}): {gaps[0][0]} to {gaps[0][1]} was not fetched, "
            "or its file is missing or altered"
        )
    return assemble([(raw_dir / e.file).read_bytes() for e in entries], f"{symbol} ({interval})")


# ------------------------------------------------------------------------- source


def _request(
    client: KiteClient, instrument: Instrument, interval: Interval, span: Span
) -> list[CandlePage]:
    future = instrument.kind == "future"
    token = int(instrument.source_ref["instrument_token"])
    return client.candles(token, interval, *span, continuous=future, oi=future)


class KiteDataSource:
    """The `DataSource` for Kite. `fetch_bars` keeps nothing on disk; the one-time
    fetch uses `KiteFetcher`."""

    name = "kite"

    def __init__(self, client: KiteClient, config: KiteConfig, today: date) -> None:
        self._client = client
        self._config = config
        self._today = today

    def list_instruments(self, universe: UniverseConfig) -> list[Instrument]:
        return _resolve(self._client.instrument_master(), universe, self._today)

    def fetch_bars(
        self, instrument: Instrument, interval: Interval, start: date, end: date
    ) -> pd.DataFrame:
        pages = [
            page.body
            for span in split_windows(start, end, self._config.max_days_per_request[interval])
            for page in _request(self._client, instrument, interval, span)
        ]
        return assemble(pages, instrument.symbol).bars


def _resolve(master: bytes, universe: UniverseConfig, today: date) -> list[Instrument]:
    assert universe.stocks_file is not None  # filled by DataConfig
    stocks = load_stock_list(Path(universe.stocks_file)).symbols
    return resolve_instruments(master, universe, stocks, today)


# ------------------------------------------------------------------------ fetcher


@dataclass(frozen=True)
class FetchReport:
    instruments: int
    requests_stored: int
    """Responses stored by this run; 0 when everything was there already."""
    bars: int
    without_bars: tuple[str, ...]
    """Instruments for which Kite returned no candle at all."""


class KiteFetcher:
    def __init__(
        self,
        client: KiteClient,
        data: DataConfig,
        kite: KiteConfig,
        data_dir: Path,
        *,
        say: Callable[[str], None] = lambda text: None,
        now: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self._client = client
        self._data = data
        self._kite = kite
        self._data_dir = data_dir
        self._raw = data_dir / "raw"
        self._say = say
        self._now = now

    def run(self, interval: Interval = "day", *, refetch: bool = False) -> FetchReport:
        """Fetch whatever is still missing for the whole universe. Any failure stops the
        run; stored windows stay, and the next run continues from them."""
        today = self._today()
        if self._data.freeze_date >= today:
            raise FetchError(
                f"data.freeze_date ({self._data.freeze_date}) must be before today, "
                "so that its candle is final"
            )
        journal = Journal(self._raw)
        if not refetch and self._is_frozen(journal, interval):
            raise FetchError("the data is frozen; use --refetch to replace it")
        instruments = self._instruments(today)
        if interval == "minute":  # continuous futures exist as daily candles only
            instruments = [i for i in instruments if i.kind != "future"]
        # After the steps that can fail for a trivial reason, so that a bad login does
        # not discard what is already stored.
        if refetch:
            journal.start_refetch(interval, self._now())

        stored = bars = 0
        empty = []
        for number, instrument in enumerate(instruments, start=1):
            stored += self._fetch(journal, instrument, interval)
            start, end = self._range(interval)
            result = _read(journal, self._raw, instrument.symbol, interval, start, end)
            count = len(result.bars)
            bars += count
            line = f"[{number}/{len(instruments)}] {instrument.symbol}: "
            if count:
                ts = result.bars["ts"]
                line += f"{count:,} bars, {ts.iloc[0].date()} to {ts.iloc[-1].date()}"
            else:
                empty.append(instrument.symbol)
                line += "no bars"
            if result.duplicates_dropped:
                line += f"; {result.duplicates_dropped} repeated rows dropped"
            self._say(line)
        return FetchReport(len(instruments), stored, bars, tuple(empty))

    def _today(self) -> date:
        return self._now().astimezone(ZoneInfo(IST)).date()

    def _range(self, interval: Interval) -> Span:
        start = self._data.start if interval == "day" else self._data.minute_start
        return start, self._data.freeze_date

    def _is_frozen(self, journal: Journal, interval: Interval) -> bool:
        """Whether the freeze covers the interval's latest fetch round. After
        ``--refetch`` it does not, so an interrupted refetch continues without the
        option; nor does it for an interval that was never frozen."""
        try:
            manifest = json.loads((self._data_dir / "manifest.json").read_bytes())
        except FileNotFoundError:
            return False
        frozen = manifest["fetch_rounds"].get(interval)
        return frozen is not None and bool(journal.rounds.get(interval, 0) <= frozen)

    def _instruments(self, today: date) -> list[Instrument]:
        """The universe from the day's instrument list, downloaded once a day. It is kept
        only if the universe could be found in it."""
        path = self._raw / f"instruments_{today}.csv"
        if path.exists():
            return _resolve(path.read_bytes(), self._data.universe, today)
        master = self._client.instrument_master()
        instruments = _resolve(master, self._data.universe, today)
        _write(path, master)
        return instruments

    def _fetch(self, journal: Journal, instrument: Instrument, interval: Interval) -> int:
        """Fetch and store the missing windows of one instrument; returns how many."""
        symbol = check_symbol(instrument.symbol)
        start, end = self._range(interval)
        kept = journal.entries(symbol, interval)
        gaps = missing_spans(start, end, [(e.start, e.end) for e in kept])
        stored = 0
        while gaps:
            # Asked again for every window: a run can pass midnight.
            batch = f"{self._today()}-r{journal.rounds.get(interval, 0)}"
            if kept and kept[0].batch != batch:
                _log.info("%s was left incomplete on another day; starting it again", symbol)
                kept, gaps = [], [(start, end)]
            window = split_windows(*gaps[0], self._kite.max_days_per_request[interval])[0]
            for page in _request(self._client, instrument, interval, window):
                rows = self._check(page.body, (page.start, page.end), symbol)
                file = f"kite/{interval}/{symbol}/{batch}/{page.start}_{page.end}.json"
                _write(self._raw / file, page.body)
                entry = JournalEntry(
                    symbol=symbol,
                    interval=interval,
                    start=page.start,
                    end=page.end,
                    batch=batch,
                    file=file,
                    sha256=_sha256(page.body),
                    rows=rows,
                    instrument_token=int(instrument.source_ref["instrument_token"]),
                    fetched_at=self._now(),
                )
                journal.add(entry)
                kept.append(entry)
                stored += 1
            gaps = missing_spans(start, end, [(e.start, e.end) for e in kept])
        return stored

    @staticmethod
    def _check(body: bytes, span: Span, symbol: str) -> int:
        """Refuse a response with candles outside the days asked for, which would mean
        that Kite reads our dates differently than we think."""
        days = parse_candles(body)["ts"].dt.date
        if len(days) and not (days.min() >= span[0] and days.max() <= span[1]):
            raise KiteResponseError(
                f"{symbol}: asked for {span[0]} to {span[1]}, got {days.min()} to {days.max()}"
            )
        return len(days)
