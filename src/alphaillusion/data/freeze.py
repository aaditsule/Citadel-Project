"""The freeze: raw responses become Parquet files, split at ``splits.holdout_start``
(docs/BROKER_Zerodha.md section 6, docs/SDD.md section 11).

Everything that can fail does so before the first file is written, and the manifest is
written last. If a freeze is interrupted, `verify_manifest` reports it and running the
freeze again completes it.
"""

from __future__ import annotations

from collections.abc import Collection
from dataclasses import dataclass
from datetime import date
from pathlib import Path

import pandas as pd

from alphaillusion.config.models import DataConfig, InstrumentClass, Interval
from alphaillusion.data.bars import check_symbol, normalise_bars
from alphaillusion.data.checks import (
    CheckReport,
    read_instrument_bars,
    run_checks,
    universe_symbols,
)
from alphaillusion.data.holdout import LEDGER_NAME
from alphaillusion.data.kite_fetch import Journal, JournalEntry
from alphaillusion.data.manifest import (
    MANIFEST_NAME,
    EarlierFreeze,
    FrozenFile,
    FrozenInstrument,
    FrozenUniverse,
    Manifest,
    file_sha256,
    load_manifest,
    manifest_hash,
    stored_bar_files,
    write_manifest,
)
from alphaillusion.data.store import BarStore, midnight, write_parquet
from alphaillusion.data.universe import load_stock_list

INTERVAL: Interval = "day"
"""Minute bars are added with their fetch (M1.12)."""


class FreezeError(ValueError):
    """The data may not be frozen as it is."""


@dataclass(frozen=True)
class Repeats:
    days: list[date]
    """Days with several bars."""
    first_kept: list[date]


def freeze_data(
    data: DataConfig, store: BarStore, *, accept_failed_checks: bool = False
) -> tuple[Manifest, CheckReport]:
    """Write the development and holdout files of the whole universe and the manifest.

    Refuses once the holdout has been used, and when a data check fails unless
    ``accept_failed_checks``. Freezing unchanged data again changes nothing."""
    if (store.artifacts_dir / LEDGER_NAME).exists():
        raise FreezeError(
            f"{LEDGER_NAME} exists: the holdout has been used, so the data can no longer change"
        )
    data_dir = store.artifacts_dir / "data"
    earlier = load_manifest(data_dir) if (data_dir / MANIFEST_NAME).exists() else None
    report = run_checks(data, data_dir, store.holdout_start)
    if not report.passed and not accept_failed_checks:
        raise FreezeError(
            "data checks fail: see `alpha data check`. Once every failure has a written "
            "explanation, freeze with --accept-failed-checks"
        )

    raw_dir = data_dir / "raw"
    journal = Journal(raw_dir)
    used: list[JournalEntry] = []
    instruments: list[tuple[FrozenInstrument, pd.DataFrame, pd.DataFrame]] = []
    for symbol, kind in universe_symbols(data.universe):
        raw, early = read_instrument_bars(data, data_dir, symbol)
        bars, repeated = _one_bar_a_day(raw.bars, data.keep_first_bar.get(symbol, []))
        used += journal.entries(symbol, INTERVAL)
        instruments.append(_split(bars, check_symbol(symbol), kind, store, len(early), repeated))

    files = [FrozenFile(path=f"raw/{e.file}", sha256=e.sha256, rows=e.rows) for e in used]
    for path in raw_dir.glob("instruments_*.csv"):
        files.append(FrozenFile(path=f"raw/{path.name}", sha256=file_sha256(path)))
    for frozen, dev, holdout in instruments:
        dev_path = store.write_dev_bars(frozen.symbol, INTERVAL, dev)
        holdout_path = data_dir / "holdout" / INTERVAL / f"{frozen.symbol}.parquet"
        write_parquet(holdout, holdout_path)
        files += [
            _entry(dev_path, data_dir, len(dev)),
            _entry(holdout_path, data_dir, len(holdout)),
        ]
    files.sort(key=lambda f: f.path)
    # Left over from an earlier freeze with another universe.
    for extra in stored_bar_files(data_dir) - {f.path for f in files}:
        (data_dir / extra).unlink()

    times = [entry.fetched_at for entry in used]
    manifest = Manifest(
        source="kite",
        start=data.start,
        freeze_date=data.freeze_date,
        holdout_start=store.holdout_start,
        fetched_from=min(times),
        fetched_to=max(times),
        fetch_rounds={INTERVAL: journal.rounds.get(INTERVAL, 0)},
        checks_passed=report.passed,
        universe=_universe(data),
        instruments=[frozen for frozen, _, _ in instruments],
        files=files,
        history=earlier.history if earlier else [],
    )
    if earlier is not None and manifest != earlier:
        replaced = EarlierFreeze(
            manifest_sha256=manifest_hash(data_dir),
            holdout_start=earlier.holdout_start,
            freeze_date=earlier.freeze_date,
            fetch_rounds=earlier.fetch_rounds,
            fetched_to=earlier.fetched_to,
        )
        manifest = manifest.model_copy(update={"history": [*earlier.history, replaced]})
    write_manifest(manifest, data_dir)
    return manifest, report


def _one_bar_a_day(
    bars: pd.DataFrame, keep_first: Collection[date]
) -> tuple[pd.DataFrame, Repeats]:
    """Daily bars stamped with the session date at 00:00 IST (SDD 5.1), and the days that
    had several. Kite gives some bars the time of the session or of its own update; of
    several bars for one day the latest is kept (D44), or the earliest on the days in
    ``keep_first`` (D45). ``bars`` is in time order."""
    ts = bars["ts"].dt.normalize()
    exception = ts.dt.date.isin(list(keep_first))
    replaced = ts.duplicated(keep="last").where(~exception, ts.duplicated(keep="first"))
    days = sorted(set(ts[ts.duplicated()].dt.date))
    repeats = Repeats(days, [day for day in days if day in keep_first])
    return normalise_bars(bars.assign(ts=ts)[~replaced]), repeats


def _split(
    bars: pd.DataFrame,
    symbol: str,
    kind: InstrumentClass,
    store: BarStore,
    dropped: int,
    repeated: Repeats,
) -> tuple[FrozenInstrument, pd.DataFrame, pd.DataFrame]:
    late = bars["ts"] >= midnight(store.holdout_start)
    dev, holdout = bars[~late], bars[late]
    days = bars["ts"].dt.date
    frozen = FrozenInstrument(
        symbol=symbol,
        kind=kind,
        interval=INTERVAL,
        first=days.iloc[0] if len(days) else None,
        last=days.iloc[-1] if len(days) else None,
        dev_bars=len(dev),
        holdout_bars=len(holdout),
        before_listing_dropped=dropped,
        repeated_days=repeated.days,
        first_kept=repeated.first_kept,
    )
    return frozen, dev, holdout


def _entry(path: Path, data_dir: Path, rows: int) -> FrozenFile:
    return FrozenFile(
        path=path.relative_to(data_dir).as_posix(), sha256=file_sha256(path), rows=rows
    )


def _universe(data: DataConfig) -> FrozenUniverse:
    assert data.universe.stocks_file is not None  # filled by DataConfig
    stocks = load_stock_list(Path(data.universe.stocks_file))
    return FrozenUniverse(
        indices=list(data.universe.indices),
        stocks=list(stocks.symbols),
        futures=list(data.universe.futures),
        stocks_source=stocks.source,
        stocks_retrieved=stocks.retrieved,
        stocks_sha256=stocks.sha256,
    )
