"""Windowed, journaled, resumable fetch (M1.5: T-D2, T-D5, and T-D12 for the whole
fetch). Kite is a function in this file; prices and secrets are made up."""

from __future__ import annotations

import hashlib
import io
import itertools
import json
import logging
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import httpx
import pandas as pd
import pytest
from hypothesis import given
from hypothesis import strategies as st
from pydantic import SecretStr
from typer.testing import CliRunner

from alphaillusion.cli import app
from alphaillusion.config.models import DataConfig, KiteConfig, UniverseConfig
from alphaillusion.data import DataSource
from alphaillusion.data.checks import run_checks
from alphaillusion.data.kite import (
    KiteClient,
    KiteResponseError,
    KiteSession,
    KiteSessionExpiredError,
    KiteUnavailableError,
)
from alphaillusion.data.kite_fetch import (
    FetchError,
    KiteDataSource,
    KiteFetcher,
    RawDataError,
    assemble,
    missing_spans,
    read_raw_bars,
    split_windows,
)
from alphaillusion.log import setup_logging

REPO = Path(__file__).resolve().parents[2]
MASTER = (REPO / "tests" / "fixtures" / "kite" / "instruments.csv").read_bytes()
API_KEY, TOKEN = "fakekey0123456789", "faketokenABCDEFGHIJ"
MORNING = datetime(2026, 12, 16, 4, 0, tzinfo=UTC)
START, FREEZE = date(2020, 1, 1), date(2020, 1, 25)
SYMBOLS = ["NIFTY 50", "AAA", "M&M", "NIFTY-FUT"]
TOKENS = {1001: "NIFTY 50", 2001: "AAA", 2002: "M&M", 3002: "NIFTY-FUT"}
DAYS = [START + timedelta(days=k) for k in range(25)]


class Crash(BaseException):
    """Stands for a kill or power cut: not an Exception, so nothing may catch it."""


class FakeKite:
    """Serves one candle per calendar day, with the price telling symbol and version."""

    def __init__(self) -> None:
        self.windows: list[tuple[str, date, date]] = []
        self.masters = 0
        self.fail_at: int | None = None
        self.failure: httpx.Response | BaseException = Crash()
        self.limit = 10_000
        self.price = 100.0
        self.listed: dict[str, date] = {}

    def __call__(self, request: httpx.Request) -> httpx.Response:
        if request.url.path == "/instruments":
            self.masters += 1
            return httpx.Response(200, content=MASTER)
        symbol = TOKENS[int(request.url.path.split("/")[-2])]
        params = request.url.params
        future = "1" if symbol == "NIFTY-FUT" else "0"
        assert (params["continuous"], params["oi"]) == (future, future)
        start, end = (date.fromisoformat(params[k][:10]) for k in ("from", "to"))
        if self.fail_at is not None and len(self.windows) >= self.fail_at:
            if isinstance(self.failure, BaseException):
                raise self.failure
            return self.failure
        if (end - start).days + 1 > self.limit:
            body = {"error_type": "InputException", "message": "interval exceeds max limit"}
            return httpx.Response(400, json=body)
        self.windows.append((symbol, start, end))
        rows = [
            [f"{day}T00:00:00+0530", *[self.price] * 4, 7, *([9] if future == "1" else [])]
            for day in (start + timedelta(days=k) for k in range((end - start).days + 1))
            if day >= self.listed.get(symbol, START)
        ]
        return httpx.Response(200, json={"status": "success", "data": {"candles": rows}})


class Setup:
    def __init__(self, folder: Path) -> None:
        self.kite = FakeKite()
        self.now = MORNING
        self.said: list[str] = []
        self.data_dir = folder / "data"
        self.raw = self.data_dir / "raw"
        body = b"Symbol,Series\nAAA,EQ\nM&M,EQ\n"
        stocks = folder / "stocks.csv"
        digest = hashlib.sha256(body).hexdigest()
        head = f"# source: made up\n# retrieved: 2026-12-16\n# sha256: {digest}\n"
        stocks.write_bytes(head.encode() + body)
        self.data = DataConfig(
            start=START,
            freeze_date=FREEZE,
            minute_start=date(2020, 1, 20),
            universe=UniverseConfig(
                indices=["NIFTY 50"], stocks_file=str(stocks), futures=["NIFTY"]
            ),
        )
        self.config = KiteConfig(max_days_per_request={"day": 10, "minute": 10}, max_attempts=2)

    def client(self) -> KiteClient:
        return KiteClient(
            self.config,
            api_key=SecretStr(API_KEY),
            session=KiteSession(
                access_token=SecretStr(TOKEN), expires_at=MORNING + timedelta(days=9)
            ),
            transport=httpx.MockTransport(self.kite),
            sleep=lambda seconds: None,
            clock=iter(range(0, 10**9, 10)).__next__,  # time always moves on: no waiting
            now=lambda: self.now,
        )

    def fetch(self, interval: str = "day", *, refetch: bool = False):  # type: ignore[no-untyped-def]
        fetcher = KiteFetcher(
            self.client(),
            self.data,
            self.config,
            self.data_dir,
            say=self.said.append,
            now=lambda: self.now,
        )
        return fetcher.run(interval, refetch=refetch)  # type: ignore[arg-type]

    def days(self, symbol: str) -> list[date]:
        bars = read_raw_bars(self.raw, symbol, "day", START, FREEZE).bars
        return list(bars["ts"].dt.date)

    def journal(self) -> list[dict[str, object]]:
        text = (self.raw / "fetch_journal.jsonl").read_text(encoding="utf-8")
        return [json.loads(line) for line in text.splitlines()]


@pytest.fixture
def setup(tmp_path: Path) -> Setup:
    return Setup(tmp_path)


# --------------------------------------------------------------------------- T-D2

some_day = st.dates(date(2010, 1, 1), date(2026, 12, 31))


@given(start=some_day, length=st.integers(1, 7000), limit=st.integers(1, 3000))
def test_td2_windows_cover_every_day_once(start: date, length: int, limit: int) -> None:
    end = start + timedelta(days=length - 1)
    windows = split_windows(start, end, limit)
    assert windows[0][0] == start
    assert windows[-1][1] == end
    for first, last in windows:
        assert 1 <= (last - first).days + 1 <= limit
    for (_, last), (first, _) in itertools.pairwise(windows):
        assert first == last + timedelta(days=1)
    assert len(windows) == -(-length // limit)  # and no more of them than needed


def test_td2_the_real_daily_range_takes_four_windows() -> None:
    # BROKER_Zerodha.md section 5: 2010 to late 2026 is about 6,200 days, so four.
    assert len(split_windows(date(2010, 1, 1), date(2026, 11, 30), 2000)) == 4


@given(
    length=st.integers(1, 40),
    covered=st.lists(st.tuples(st.integers(-10, 50), st.integers(0, 15)), max_size=6),
)
def test_missing_spans_are_exactly_the_uncovered_days(
    length: int, covered: list[tuple[int, int]]
) -> None:
    def day(k: int) -> date:
        return START + timedelta(days=k)

    spans = [(day(a), day(a + n)) for a, n in covered]
    gaps = missing_spans(START, day(length - 1), spans)
    left = [day(k) for k in range(length) if not any(a <= day(k) <= b for a, b in spans)]
    assert [a + timedelta(days=k) for a, b in gaps for k in range((b - a).days + 1)] == left


# -------------------------------------------------------------------- whole fetch


def test_complete_fetch(setup: Setup) -> None:
    report = setup.fetch()
    assert (report.instruments, report.requests_stored, report.bars) == (4, 12, 100)
    assert report.without_bars == ()
    for symbol in SYMBOLS:
        assert setup.days(symbol) == DAYS
    assert (setup.raw / "instruments_2026-12-16.csv").read_bytes() == MASTER
    # Every response is kept verbatim under its recorded hash.
    entries = setup.journal()
    assert len(entries) == 12
    for entry in entries:
        content = (setup.raw / str(entry["file"])).read_bytes()
        assert hashlib.sha256(content).hexdigest() == entry["sha256"]
        assert len(json.loads(content)["data"]["candles"]) == entry["rows"]
    assert "[2/4] AAA: 25 bars, 2020-01-01 to 2020-01-25" in setup.said


def test_no_price_file_is_written_before_the_freeze(setup: Setup) -> None:
    # The responses run into the holdout period; only the freeze may split them.
    setup.fetch()
    assert [p.name for p in setup.data_dir.iterdir()] == ["raw"]
    assert not list(setup.data_dir.rglob("*.parquet"))


def test_open_interest_is_kept_for_futures(setup: Setup) -> None:
    setup.fetch()
    bars = read_raw_bars(setup.raw, "NIFTY-FUT", "day", START, FREEZE).bars
    assert (bars["oi"] == 9).all()


def test_minute_fetch_skips_futures_and_uses_its_own_start(setup: Setup) -> None:
    report = setup.fetch("minute")
    assert report.instruments == 3
    assert {w[1] for w in setup.kite.windows} == {date(2020, 1, 20)}


def test_recently_listed_and_never_traded(setup: Setup) -> None:
    setup.kite.listed = {"AAA": date(2020, 1, 24), "M&M": date(2030, 1, 1)}
    report = setup.fetch()
    assert setup.days("AAA") == DAYS[-2:]
    assert report.without_bars == ("M&M",)
    assert "[3/4] M&M: no bars" in setup.said


# --------------------------------------------------------------------------- T-D5


@pytest.mark.parametrize("stop_after", range(12))
@pytest.mark.parametrize(
    "failure",
    [Crash(), httpx.Response(403, json={"error_type": "TokenException", "message": "x"})],
    ids=["crash", "session"],
)
def test_td5_interrupted_fetch_resumes(
    setup: Setup, stop_after: int, failure: httpx.Response | BaseException
) -> None:
    setup.kite.fail_at, setup.kite.failure = stop_after, failure
    with pytest.raises((Crash, KiteSessionExpiredError)):
        setup.fetch()
    setup.kite.fail_at = None
    setup.now += timedelta(hours=1)
    report = setup.fetch()
    assert report.requests_stored == 12 - stop_after
    assert len(setup.kite.windows) == len(set(setup.kite.windows)) == 12
    for symbol in SYMBOLS:
        assert setup.days(symbol) == DAYS
    assert setup.kite.masters == 1


def test_td5_second_run_asks_for_nothing(setup: Setup) -> None:
    setup.fetch()
    before = len(setup.kite.windows)
    assert setup.fetch().requests_stored == 0
    setup.now += timedelta(days=3)  # complete instruments stay, whatever the day
    assert setup.fetch().requests_stored == 0
    assert len(setup.kite.windows) == before


def test_td5_halved_windows_are_not_fetched_again(setup: Setup) -> None:
    setup.kite.limit = 5
    setup.kite.fail_at = 3
    with pytest.raises(Crash):
        setup.fetch()
    # The halves of one window are stored together. The first window's two halves are
    # in the journal; the third request, half of the second window, was lost.
    stored = setup.kite.windows[:2]
    assert len(setup.journal()) == 2
    setup.kite.fail_at = None
    setup.fetch()
    asked = setup.kite.windows
    assert all(asked.count(window) == 1 for window in stored)
    assert len(asked) == 21  # 4 instruments x 5 windows, and the lost one again
    assert len({(e["symbol"], e["start"]) for e in setup.journal()}) == 20
    assert len(setup.journal()) == 20
    assert all(setup.days(symbol) == DAYS for symbol in SYMBOLS)


def test_td5_crash_between_storing_and_journaling(setup: Setup) -> None:
    setup.fetch()
    path = setup.raw / "fetch_journal.jsonl"
    content = path.read_bytes()
    path.write_bytes(content[:-20])  # the last line was cut off
    assert setup.fetch().requests_stored == 1
    assert len(setup.journal()) == 12
    assert all(setup.days(symbol) == DAYS for symbol in SYMBOLS)


def test_half_done_instrument_starts_again_on_another_day(setup: Setup) -> None:
    # A split between the two days would leave old and new prices side by side.
    setup.kite.fail_at = 4  # NIFTY 50 done, AAA has one of three windows
    with pytest.raises(Crash):
        setup.fetch()
    setup.kite.fail_at, setup.kite.price = None, 50.0
    setup.now += timedelta(days=1)
    setup.fetch()
    for symbol, price in [("NIFTY 50", 100.0), ("AAA", 50.0), ("M&M", 50.0)]:
        bars = read_raw_bars(setup.raw, symbol, "day", START, FREEZE).bars
        assert list(bars["ts"].dt.date) == DAYS
        assert (bars["close"] == price).all()


def test_midnight_passing_during_an_instrument(setup: Setup) -> None:
    ticks = iter([0, 0, 0, 0, 0, *[1] * 1000])  # the day changes partway through
    fetcher = KiteFetcher(
        setup.client(),
        setup.data,
        setup.config,
        setup.data_dir,
        now=lambda: MORNING + timedelta(days=next(ticks)),
    )
    fetcher.run()
    assert setup.days("NIFTY 50") == DAYS
    for symbol in SYMBOLS:
        used = {e["batch"] for e in setup.journal() if e["symbol"] == symbol}
        assert setup.days(symbol) == DAYS
        assert len(used) == (2 if symbol == "NIFTY 50" else 1)


def test_damaged_or_missing_file_is_fetched_again(setup: Setup) -> None:
    setup.fetch()
    first, second = (setup.raw / str(e["file"]) for e in setup.journal()[:2])
    first.write_bytes(first.read_bytes() + b" ")
    second.unlink()
    with pytest.raises(RawDataError, match="NIFTY 50"):
        setup.days("NIFTY 50")
    setup.kite.price = 101.0  # other content than the journal first recorded
    assert setup.fetch().requests_stored == 2
    assert setup.days("NIFTY 50") == DAYS


def test_damaged_journal_line_is_reported_not_skipped(setup: Setup) -> None:
    setup.fetch()
    path = setup.raw / "fetch_journal.jsonl"
    path.write_bytes(b"{}\n" + path.read_bytes())
    with pytest.raises(RawDataError, match="line 1"):
        setup.fetch()


def test_failure_stops_the_run(setup: Setup) -> None:
    setup.kite.fail_at, setup.kite.failure = 2, httpx.Response(503, text="busy")
    with pytest.raises(KiteUnavailableError):
        setup.fetch()
    assert len(setup.journal()) == 2


# ------------------------------------------------------------------------ refetch


def freeze(setup: Setup, rounds: dict[str, int]) -> None:
    (setup.data_dir / "manifest.json").write_text(json.dumps({"fetch_rounds": rounds}))


def test_refetch_replaces_everything_and_keeps_the_old_files(setup: Setup) -> None:
    setup.fetch()
    old = [setup.raw / str(e["file"]) for e in setup.journal()]
    setup.kite.price = 200.0
    assert setup.fetch(refetch=True).requests_stored == 12
    for symbol in SYMBOLS:
        bars = read_raw_bars(setup.raw, symbol, "day", START, FREEZE).bars
        assert (bars["close"] == 200.0).all()
    assert all(path.is_file() for path in old)


def test_frozen_data_is_not_fetched_without_refetch(setup: Setup) -> None:
    setup.fetch()
    freeze(setup, {"day": 0})
    assert setup.fetch("minute").requests_stored > 0  # never frozen, so not a refetch
    with pytest.raises(FetchError, match="--refetch"):
        setup.fetch()
    # An interrupted refetch goes on without the option; the next freeze closes it.
    setup.kite.fail_at = len(setup.kite.windows) + 5
    with pytest.raises(Crash):
        setup.fetch(refetch=True)
    setup.kite.fail_at = None
    assert setup.fetch().requests_stored == 7
    freeze(setup, {"day": 1})
    with pytest.raises(FetchError, match="--refetch"):
        setup.fetch()


def test_refetch_of_one_interval_leaves_the_other(setup: Setup) -> None:
    setup.fetch()
    setup.fetch("minute", refetch=True)
    assert setup.fetch().requests_stored == 0


def test_refetch_with_an_expired_session_loses_nothing(setup: Setup) -> None:
    setup.fetch()
    setup.now += timedelta(days=30)
    with pytest.raises(KiteSessionExpiredError):
        setup.fetch(refetch=True)
    assert setup.days("AAA") == DAYS


# ------------------------------------------------------------------------ refusals


def test_freeze_date_must_be_over(setup: Setup) -> None:
    setup.now = datetime(2020, 1, 25, 18, 0, tzinfo=UTC)  # 23:30 in India, same day
    with pytest.raises(FetchError, match="freeze_date"):
        setup.fetch()
    assert setup.kite.masters == 0


def test_candles_outside_the_window_are_refused(setup: Setup) -> None:
    stray = [["2019-12-31T00:00:00+0530", 1.0, 1.0, 1.0, 1.0, 1]]
    body = {"status": "success", "data": {"candles": stray}}
    setup.kite.fail_at, setup.kite.failure = 0, httpx.Response(200, json=body)
    with pytest.raises(KiteResponseError, match="asked for 2020-01-01"):
        setup.fetch()
    assert not (setup.raw / "fetch_journal.jsonl").exists()


def page(*rows: tuple[str, float]) -> bytes:
    candles = [[f"{day}T00:00:00+0530", price, price, price, price, 1] for day, price in rows]
    return json.dumps({"status": "success", "data": {"candles": candles}}).encode()


def test_assembly_sorts_and_counts_exact_repeats() -> None:
    joined = assemble(
        [page(("2020-01-03", 3.0), ("2020-01-02", 2.0)), page(("2020-01-02", 2.0))], "X"
    )
    assert joined.bars["close"].tolist() == [2.0, 3.0]
    assert joined.duplicates_dropped == 1
    assert len(assemble([], "X").bars) == 0


def test_assembly_refuses_two_prices_for_one_day() -> None:
    with pytest.raises(RawDataError, match=r"X: 1 timestamps.*2020-01-02"):
        assemble([page(("2020-01-02", 2.0)), page(("2020-01-02", 2.5))], "X")


# ------------------------------------------------------------------------- source


def test_checks_read_what_the_fetch_stored(setup: Setup) -> None:
    # The made-up Kite has a candle every calendar day, so the weekends stand out.
    calendar = str(REPO / "configs" / "calendar" / "nse_holidays.csv")
    data = setup.data.model_copy(update={"calendar_file": calendar})
    with pytest.raises(RawDataError, match="was not fetched"):
        run_checks(data, setup.data_dir, date(2024, 12, 1))
    setup.fetch()
    report = run_checks(data, setup.data_dir, date(2024, 12, 1))
    assert [i.symbol for i in report.instruments] == SYMBOLS
    weekends = [date(2020, 1, d) for d in (4, 5, 11, 12, 18, 19, 25)]
    assert report.unexpected_everywhere == weekends
    for found in report.instruments:
        assert [f.check for f in found.findings] == ["unexpected_days"]
        assert (found.bars, found.first, found.last) == (25, START, FREEZE)
    only = run_checks(data, setup.data_dir, date(2024, 12, 1), ["M&M"])
    assert [i.symbol for i in only.instruments] == ["M&M"]
    with pytest.raises(ValueError, match="not in the universe: XYZ"):
        run_checks(data, setup.data_dir, date(2024, 12, 1), ["XYZ"])


def test_kite_data_source(setup: Setup) -> None:
    source = KiteDataSource(setup.client(), setup.config, date(2026, 12, 16))
    assert isinstance(source, DataSource)
    instruments = source.list_instruments(setup.data.universe)
    assert [i.symbol for i in instruments] == SYMBOLS
    bars = source.fetch_bars(instruments[1], "day", START, FREEZE)
    assert list(bars["ts"].dt.date) == DAYS
    assert len(setup.kite.windows) == 3


# -------------------------------------------------------------------------- T-D12


def test_td12_whole_fetch_leaves_no_secret_behind(
    setup: Setup, caplog: pytest.LogCaptureFixture
) -> None:
    console = io.StringIO()
    caplog.set_level(logging.DEBUG)
    setup_logging([], level=logging.DEBUG, json_path=setup.raw / "log.jsonl", console=console)
    try:
        setup.kite.fail_at = 5
        setup.kite.failure = httpx.Response(503, text=f"token {API_KEY}:{TOKEN}")
        with pytest.raises(KiteUnavailableError) as caught:
            setup.fetch()
        setup.kite.fail_at = None
        setup.fetch()
    finally:
        package = logging.getLogger("alphaillusion")
        for handler in list(package.handlers):
            package.removeHandler(handler)
            handler.close()
    files = [p for p in setup.data_dir.rglob("*") if p.is_file()]
    assert len(files) == 12 + 3  # responses, journal, instrument list, log
    texts = [p.read_text(encoding="utf-8") for p in files]
    for text in [*texts, console.getvalue(), caplog.text, str(caught.value), *setup.said]:
        assert API_KEY not in text
        assert TOKEN not in text


# ------------------------------------------------------------------------ command


def test_command_without_a_login_says_what_to_do(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)  # no .env here
    monkeypatch.setenv("KITE_API_KEY", API_KEY)
    monkeypatch.setenv("ALPHA_ARTIFACTS_DIR", str(tmp_path / "artifacts"))
    config = str(REPO / "configs" / "base.yaml")
    result = CliRunner().invoke(app, ["data", "fetch", "--config", config])
    assert result.exit_code == 1
    assert "run `alpha data login`" in result.output
    assert API_KEY not in result.output
    result = CliRunner().invoke(app, ["data", "fetch", "--interval", "hour", "--config", config])
    assert result.exit_code == 2


def test_frame_type_of_empty_assembly_matches() -> None:
    empty, full = assemble([], "X").bars, assemble([page(("2020-01-02", 2.0))], "X").bars
    pd.testing.assert_series_equal(empty.dtypes, full.dtypes)
