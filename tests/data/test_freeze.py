"""Freeze, manifest and verification (M1.7: T-D8, T-D11). All bars are made up; the
"holdout" here is a few invented days in a temporary folder."""

from __future__ import annotations

import hashlib
import json
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pyarrow.parquet as pq
import pytest
from typer.testing import CliRunner

from alphaillusion.cli import app
from alphaillusion.config import load_config
from alphaillusion.config.models import DataConfig, UniverseConfig
from alphaillusion.data.freeze import FreezeError, freeze_data
from alphaillusion.data.kite_fetch import Journal, JournalEntry, RawDataError
from alphaillusion.data.manifest import (
    Manifest,
    ManifestError,
    load_manifest,
    manifest_hash,
    verify_manifest,
)
from alphaillusion.data.store import BarStore

REPO = Path(__file__).resolve().parents[2]
START, HOLDOUT, END = date(2020, 1, 1), date(2020, 1, 20), date(2020, 1, 24)
# January 2020 up to the 24th has no NSE holiday on a weekday.
DAYS = [d for k in range(24) if (d := START + timedelta(days=k)).weekday() < 5]
DEV_DAYS = [d for d in DAYS if d < HOLDOUT]
SYMBOLS = ["NIFTY 50", "AAA", "M&M", "NIFTY-FUT"]
FETCHED = datetime(2026, 12, 16, 4, 0, tzinfo=UTC)


class Market:
    """Raw responses as the fetcher stores them."""

    def __init__(self, folder: Path) -> None:
        self.store = BarStore(folder / "artifacts", HOLDOUT)
        self.data_dir = folder / "artifacts" / "data"
        self.raw = self.data_dir / "raw"
        self.raw.mkdir(parents=True)
        (self.raw / "instruments_2026-12-16.csv").write_bytes(b"made up\n")
        self.folder = folder
        self.data = self.config("AAA", "M&M")
        for symbol in SYMBOLS:
            self.add(symbol)

    def config(self, *stocks: str) -> DataConfig:
        body = "Symbol,Series\n" + "".join(f"{s},EQ\n" for s in stocks)
        digest = hashlib.sha256(body.encode()).hexdigest()
        path = self.folder / f"stocks{len(stocks)}.csv"
        head = f"# source: made up\n# retrieved: 2026-12-16\n# sha256: {digest}\n"
        path.write_bytes((head + body).encode())
        return DataConfig(
            start=START,
            freeze_date=END,
            minute_start=HOLDOUT,
            calendar_file=str(REPO / "configs" / "calendar" / "nse_holidays.csv"),
            universe=UniverseConfig(indices=["NIFTY 50"], stocks_file=str(path), futures=["NIFTY"]),
        )

    def add(
        self,
        symbol: str,
        price: float = 100.0,
        days: list[date] = DAYS,
        batch: str = "a-r0",
        rows: list[list[object]] | None = None,
    ) -> None:
        if rows is None:
            rows = [[f"{d}T00:00:00+0530", *[price] * 4, 7] for d in days]
        body = json.dumps({"status": "success", "data": {"candles": rows}}).encode()
        file = f"kite/day/{symbol}/{batch}/{START}_{END}.json"
        path = self.raw / file
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(body)
        Journal(self.raw).add(
            JournalEntry(
                symbol=symbol,
                interval="day",
                start=START,
                end=END,
                batch=batch,
                file=file,
                sha256=hashlib.sha256(body).hexdigest(),
                rows=len(rows),
                instrument_token=1,
                fetched_at=FETCHED,
            )
        )

    def freeze(self, **options: bool) -> Manifest:
        return freeze_data(self.data, self.store, **options)[0]

    def problems(self) -> list[tuple[str, str]]:
        return [(m.path, m.problem) for m in verify_manifest(self.data_dir, HOLDOUT)]

    def stored_days(self, part: str, symbol: str) -> list[date]:
        table = pq.read_table(self.data_dir / part / "day" / f"{symbol}.parquet")
        return [ts.date() for ts in table["ts"].to_pylist()]


@pytest.fixture
def market(tmp_path: Path) -> Market:
    return Market(tmp_path)


# -------------------------------------------------------------------------- split


def test_bars_are_split_at_the_boundary_and_none_is_lost(market: Market) -> None:
    manifest = market.freeze()
    for symbol in SYMBOLS:
        assert market.stored_days("dev", symbol) == DEV_DAYS
        assert market.stored_days("holdout", symbol) == [d for d in DAYS if d >= HOLDOUT]
        assert list(market.store.load_bars(symbol)["ts"].dt.date) == DEV_DAYS
    assert [i.symbol for i in manifest.instruments] == SYMBOLS
    for entry in manifest.instruments:
        assert (entry.first, entry.last) == (DAYS[0], DAYS[-1])
        assert (entry.dev_bars, entry.holdout_bars) == (len(DEV_DAYS), 5)
    assert market.problems() == []


def test_manifest_content(market: Market) -> None:
    manifest = market.freeze()
    assert load_manifest(market.data_dir) == manifest
    paths = [f.path for f in manifest.files]
    assert paths == sorted(paths)
    assert len(paths) == 4 + 1 + 4 + 4  # responses, instrument list, dev, holdout
    assert "raw/instruments_2026-12-16.csv" in paths
    assert manifest.universe.stocks == ["AAA", "M&M"]
    assert manifest.universe.stocks_retrieved == date(2026, 12, 16)
    assert manifest.fetch_rounds == {"day": 0}
    assert manifest.fetched_from == manifest.fetched_to == FETCHED
    assert manifest.checks_passed
    stored = (market.data_dir / "manifest.json").read_bytes()
    assert manifest_hash(market.data_dir) == hashlib.sha256(stored).hexdigest()


def test_stock_listed_during_the_holdout_has_an_empty_dev_file(market: Market) -> None:
    market.add("AAA", days=DAYS[-3:], batch="b-r0")
    entry = market.freeze().instruments[1]
    assert (entry.first, entry.dev_bars, entry.holdout_bars) == (DAYS[-3], 0, 3)
    assert market.store.load_bars("AAA").empty


def test_bars_before_the_listing_are_left_out(market: Market) -> None:
    rows = [[f"{d}T00:00:00+0530", *[100.0] * 4, 7] for d in DAYS[5:]]
    market.add("AAA", batch="b-r0", rows=[[f"{DAYS[0]}T00:00:00+0530", 0, 0, 0, 0, 0], *rows])
    with pytest.raises(FreezeError):
        market.freeze()

    raw = snapshot(market.raw)
    market.data = market.data.model_copy(update={"listed_from": {"AAA": DAYS[5]}})
    manifest, report = freeze_data(market.data, market.store)
    entry = manifest.instruments[1]
    assert (entry.first, entry.before_listing_dropped) == (DAYS[5], 1)
    assert market.stored_days("dev", "AAA") == DEV_DAYS[5:]
    assert report.passed
    assert report.instruments[1].days("before_listing") == [DAYS[0]]
    assert [i.before_listing_dropped for i in manifest.instruments] == [0, 1, 0, 0]
    assert snapshot(market.raw) == raw


def test_daily_bars_are_stamped_with_their_date(market: Market) -> None:
    times = ["00:00:00", "09:15:00", "18:30:00"]
    rows = [[f"{d}T{times[n % 3]}+0530", *[100.0] * 4, 7] for n, d in enumerate(DAYS)]
    market.add("AAA", batch="b-r0", rows=rows)
    manifest, report = freeze_data(market.data, market.store)
    assert report.passed
    assert report.instruments[1].days("time_of_day") == [d for n, d in enumerate(DAYS) if n % 3]
    ts = market.store.load_bars("AAA")["ts"]
    assert list(ts.dt.date) == DEV_DAYS
    assert (ts == ts.dt.normalize()).all()
    assert manifest.instruments[1].holdout_bars == 5


def test_of_two_bars_for_one_day_the_later_is_kept(market: Market) -> None:
    rows = [[f"{d}T10:00:00+0530", *[100.0] * 4, 7] for d in DAYS]
    later = [f"{DAYS[2]}T11:54:10+0530", *[102.0] * 4, 7]
    earlier = [f"{DAYS[6]}T09:15:00+0530", *[98.0] * 4, 7]
    # The order in the response does not matter.
    market.add("AAA", batch="b-r0", rows=[later, *rows, earlier])
    with pytest.raises(FreezeError, match="--accept-failed-checks"):
        market.freeze()
    entry = market.freeze(accept_failed_checks=True).instruments[1]
    assert entry.repeated_days == [DAYS[2], DAYS[6]]
    assert entry.dev_bars + entry.holdout_bars == len(DAYS)
    bars = market.store.load_bars("AAA")
    assert list(bars["ts"].dt.date) == DEV_DAYS
    expected = [102.0 if d == DAYS[2] else 100.0 for d in DEV_DAYS]
    assert list(bars["close"]) == expected


def test_named_days_keep_the_earlier_bar(market: Market) -> None:
    rows = [[f"{d}T00:00:00+0530", *[100.0] * 4, 7] for d in DAYS]
    for n in (2, 6):
        rows.append([f"{DAYS[n]}T09:15:00+0530", *[102.0] * 4, 7])
    market.add("AAA", batch="b-r0", rows=rows)
    # A named day that has only one bar changes nothing.
    market.data = market.data.model_copy(update={"keep_first_bar": {"AAA": [DAYS[2], DAYS[4]]}})
    entry = market.freeze(accept_failed_checks=True).instruments[1]
    assert (entry.repeated_days, entry.first_kept) == ([DAYS[2], DAYS[6]], [DAYS[2]])
    bars = market.store.load_bars("AAA")
    assert list(bars["close"]) == [102.0 if d == DAYS[6] else 100.0 for d in DEV_DAYS]


# --------------------------------------------------------------------------- T-D8


@pytest.mark.parametrize("folder", ["dev", "holdout", "raw"])
@pytest.mark.parametrize("position", [0, 0.5, 1])
def test_td8_one_changed_byte_is_found(market: Market, folder: str, position: float) -> None:
    files = [f.path for f in market.freeze().files if f.path.startswith(folder)]
    assert files
    for name in files:
        path = market.data_dir / name
        content = path.read_bytes()
        at = int(position * (len(content) - 1))
        path.write_bytes(content[:at] + bytes([content[at] ^ 1]) + content[at + 1 :])
        assert market.problems() == [(name, "changed")]
        path.write_bytes(content)
    assert market.problems() == []


def test_missing_and_unlisted_files_are_found(market: Market) -> None:
    market.freeze()
    (market.data_dir / "dev" / "day" / "AAA.parquet").rename(
        market.data_dir / "dev" / "day" / "ZZZ.parquet"
    )
    assert market.problems() == [
        ("dev/day/AAA.parquet", "missing"),
        ("dev/day/ZZZ.parquet", "unlisted"),
    ]


def test_boundary_moved_after_the_freeze_is_found(market: Market) -> None:
    market.freeze()
    found = verify_manifest(market.data_dir, HOLDOUT + timedelta(days=1))
    assert [(m.path, m.problem) for m in found] == [("manifest.json", "holdout_start")]


def test_no_manifest_or_a_damaged_one(market: Market) -> None:
    for call in (lambda: market.problems(), lambda: manifest_hash(market.data_dir)):
        with pytest.raises(ManifestError, match="alpha data freeze"):
            call()
    (market.data_dir / "manifest.json").write_text("{}")
    with pytest.raises(ManifestError, match="damaged"):
        market.problems()


# -------------------------------------------------------------------------- T-D11


def snapshot(folder: Path) -> dict[str, bytes]:
    return {str(p): p.read_bytes() for p in sorted(folder.rglob("*")) if p.is_file()}


def test_td11_refused_once_the_holdout_was_used(market: Market) -> None:
    (market.store.artifacts_dir / "holdout_ledger.json").write_text("{}")
    before = snapshot(market.store.artifacts_dir)
    for options in ({}, {"accept_failed_checks": True}):
        with pytest.raises(FreezeError, match="holdout has been used"):
            market.freeze(**options)
    assert snapshot(market.store.artifacts_dir) == before


def test_td11_refreeze_is_refused_too(market: Market) -> None:
    market.freeze()
    market.add("AAA", price=50.0, batch="b-r0")
    (market.store.artifacts_dir / "holdout_ledger.json").write_text("{}")
    before = snapshot(market.store.artifacts_dir)
    with pytest.raises(FreezeError):
        market.freeze()
    assert snapshot(market.store.artifacts_dir) == before


# --------------------------------------------------------------- refusals, refreeze


def test_failed_checks_must_be_accepted(market: Market) -> None:
    market.add("AAA", days=[d for d in DAYS if d != DAYS[4]], batch="b-r0")
    with pytest.raises(FreezeError, match="--accept-failed-checks"):
        market.freeze()
    assert not (market.data_dir / "dev").exists()
    assert not (market.data_dir / "manifest.json").exists()
    assert not market.freeze(accept_failed_checks=True).checks_passed


def test_incomplete_fetch_is_refused_before_anything_is_written(market: Market) -> None:
    market.data = market.config("AAA", "M&M", "NEW")
    with pytest.raises(RawDataError, match="NEW"):
        market.freeze(accept_failed_checks=True)
    assert not (market.data_dir / "dev").exists()


def test_same_data_gives_the_same_bytes(market: Market) -> None:
    market.freeze()
    before = snapshot(market.data_dir)
    assert market.freeze().history == []
    assert snapshot(market.data_dir) == before


def test_freeze_repairs_a_damaged_bar_file(market: Market) -> None:
    market.freeze()
    (market.data_dir / "dev" / "day" / "AAA.parquet").write_bytes(b"x")
    market.freeze()
    assert market.problems() == []


def test_changed_data_is_recorded_in_the_history(market: Market) -> None:
    market.freeze()
    first = manifest_hash(market.data_dir)
    Journal(market.raw).start_refetch("day", FETCHED)
    for symbol in SYMBOLS:
        market.add(symbol, price=50.0, batch="b-r1")
    manifest = market.freeze()
    assert manifest.fetch_rounds == {"day": 1}
    assert [(h.manifest_sha256, h.fetch_rounds) for h in manifest.history] == [(first, {"day": 0})]
    assert manifest_hash(market.data_dir) != first
    assert (market.store.load_bars("AAA")["close"] == 50.0).all()
    assert market.problems() == []


def test_files_of_a_dropped_instrument_are_removed(market: Market) -> None:
    market.freeze()
    market.data = market.config("AAA")
    market.freeze()
    assert not list(market.data_dir.rglob("M&M.parquet"))
    assert market.problems() == []


# ----------------------------------------------------------------------- commands


def test_verify_command(market: Market, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ALPHA_ARTIFACTS_DIR", str(market.store.artifacts_dir))
    monkeypatch.setattr("alphaillusion.data.store.default_store", lambda: market.store)
    result = CliRunner().invoke(app, ["data", "verify"])
    assert result.exit_code == 1
    assert "alpha data freeze" in result.output

    market.freeze()
    result = CliRunner().invoke(app, ["data", "verify"])
    assert result.exit_code == 0, result.output
    assert manifest_hash(market.data_dir) in result.output

    (market.data_dir / "dev" / "day" / "AAA.parquet").write_bytes(b"x")
    result = CliRunner().invoke(app, ["data", "verify"])
    assert result.exit_code == 1
    assert "changed: dev/day/AAA.parquet" in result.output


def test_freeze_command(market: Market, monkeypatch: pytest.MonkeyPatch) -> None:
    base = load_config(REPO / "configs" / "base.yaml")
    splits = base.splits.model_copy(update={"holdout_start": HOLDOUT})
    settings = base.model_copy(update={"data": market.data, "splits": splits})
    monkeypatch.setattr("alphaillusion.config.load_config", lambda path: settings)
    monkeypatch.setattr("alphaillusion.data.store.default_store", lambda: market.store)
    result = CliRunner().invoke(app, ["data", "freeze"])
    assert result.exit_code == 0, result.output
    assert f"4 instruments, {4 * len(DEV_DAYS)} development bars, 20 holdout bars" in result.output
    assert manifest_hash(market.data_dir) in result.output
    assert (market.data_dir / "checks.json").is_file()

    market.add("AAA", days=[], batch="b-r0")
    result = CliRunner().invoke(app, ["data", "freeze"])
    assert result.exit_code == 1
    result = CliRunner().invoke(app, ["data", "freeze", "--accept-failed-checks"])
    assert result.exit_code == 0, result.output
    assert "Some data checks fail" in result.output
    assert "replaces an earlier freeze" in result.output
    assert market.problems() == []


def test_freeze_command_does_not_let_a_config_move_the_boundary(
    market: Market, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("alphaillusion.data.store.default_store", lambda: market.store)
    result = CliRunner().invoke(app, ["data", "freeze"])  # base.yaml says 2024-12-01
    assert result.exit_code == 1
    assert "holdout_start" in result.output
    assert not (market.data_dir / "manifest.json").exists()


def test_freeze_command_without_fetched_data(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("ALPHA_ARTIFACTS_DIR", str(tmp_path))
    result = CliRunner().invoke(app, ["data", "freeze"])
    assert result.exit_code == 1
    assert "was not fetched" in result.output
