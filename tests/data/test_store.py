"""Bar schema, Parquet store and the holdout boundary (M1.1: T-D9)."""

from __future__ import annotations

import hashlib
import shutil
from datetime import date, datetime, timedelta
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st
from pydantic import ValidationError

from alphaillusion.config import ConfigError
from alphaillusion.data import (
    BAR_COLUMNS,
    BarSchemaError,
    BarStore,
    DataSource,
    HoldoutBoundaryError,
    Instrument,
    load_bars,
    normalise_bars,
)

HOLDOUT = date(2024, 12, 1)
REPO = Path(__file__).resolve().parents[2]


def daily(first: date, days: int) -> pd.DataFrame:
    """One made-up bar per calendar day, so the boundary day itself always exists."""
    ts = pd.date_range(first, periods=days, freq="D", tz="Asia/Kolkata")
    close = 100.0 + np.arange(days)
    return pd.DataFrame(
        {
            "ts": ts,
            "open": close - 0.5,
            "high": close + 1.0,
            "low": close - 1.0,
            "close": close,
            "volume": np.arange(days) + 10,
        }
    )


def minutes(first: str, count: int) -> pd.DataFrame:
    frame = daily(date(2024, 1, 1), count)
    frame["ts"] = pd.date_range(first, periods=count, freq="min", tz="Asia/Kolkata")
    return frame


def plant(store: BarStore, path: Path, bars: pd.DataFrame) -> None:
    """Write a file behind the store's back, as a faulty freeze would."""
    path.parent.mkdir(parents=True, exist_ok=True)
    good = store.dev_path("SEED", "day")
    store.write_dev_bars("SEED", "day", daily(date(2020, 1, 1), 1))
    schema = pq.read_schema(good)
    pq.write_table(pa.Table.from_pandas(normalise_bars(bars), schema, preserve_index=False), path)


@pytest.fixture
def store(tmp_path: Path) -> BarStore:
    return BarStore(artifacts_dir=tmp_path / "artifacts", holdout_start=HOLDOUT)


# --------------------------------------------------------------------------- T-D9


@pytest.fixture(scope="module")
def contaminated(tmp_path_factory: pytest.TempPathFactory) -> BarStore:
    """Every file the store can read holds rows on both sides of the boundary."""
    store = BarStore(tmp_path_factory.mktemp("td9"), HOLDOUT)
    across = daily(HOLDOUT - timedelta(days=20), 40)
    plant(store, store.dev_path("NIFTY 50", "day"), across)
    plant(store, store.synth_path("shuffle-0123456789", "NIFTY 50"), across)
    plant(store, store.dev_path("NIFTY 50", "minute"), minutes("2024-11-30 23:30", 60))
    return store


near_boundary = st.none() | st.dates(HOLDOUT - timedelta(days=30), HOLDOUT + timedelta(days=30))


@given(
    start=near_boundary,
    end=near_boundary,
    source=st.sampled_from(
        [("day", "real"), ("minute", "real"), ("day", "synth:shuffle-0123456789")]
    ),
)
@settings(max_examples=200, deadline=None)
def test_td9_no_row_on_or_after_holdout_start(
    contaminated: BarStore, start: date | None, end: date | None, source: tuple[str, str]
) -> None:
    if start is not None and end is not None and start > end:
        start, end = end, start
    interval, dataset = source
    bars = contaminated.load_bars("NIFTY 50", interval, start, end, dataset)  # type: ignore[arg-type]
    days = bars["ts"].dt.date
    assert (days < HOLDOUT).all()
    # Exactly the rows asked for on the development side, not merely a safe subset.
    whole = contaminated.load_bars("NIFTY 50", interval, dataset=dataset)  # type: ignore[arg-type]
    kept = whole["ts"].dt.date
    wanted = ((start is None) | (kept >= (start or HOLDOUT))) & (
        (end is None) | (kept <= (end or HOLDOUT))
    )
    pd.testing.assert_frame_equal(bars, whole[wanted].reset_index(drop=True))


def test_td9_last_development_day_is_served(contaminated: BarStore) -> None:
    assert contaminated.load_bars("NIFTY 50")["ts"].iloc[-1] == pd.Timestamp(
        "2024-11-30", tz="Asia/Kolkata"
    )
    # Minute bars: 23:59 on 30 November is served, 00:00 on 1 December is not. In UTC
    # both fall on 30 November, so a comparison in the wrong zone would fail here.
    assert contaminated.load_bars("NIFTY 50", "minute")["ts"].iloc[-1] == pd.Timestamp(
        "2024-11-30 23:59", tz="Asia/Kolkata"
    )


def test_td9_a_start_inside_the_holdout_gives_an_empty_frame(contaminated: BarStore) -> None:
    bars = contaminated.load_bars("NIFTY 50", start=HOLDOUT)
    assert bars.empty
    assert tuple(bars.columns) == BAR_COLUMNS


def test_writer_refuses_holdout_rows_and_writes_nothing(store: BarStore) -> None:
    with pytest.raises(HoldoutBoundaryError, match="2024-12-01"):
        store.write_dev_bars("X", "day", daily(HOLDOUT - timedelta(days=2), 3))
    assert not store.dev_path("X", "day").exists()


def test_load_bars_never_opens_the_holdout_directory(store: BarStore) -> None:
    # A file that exists only there is reported as missing. The content is a marker,
    # not bars: opening it would raise a Parquet error instead.
    trap = store.artifacts_dir / "data" / "holdout" / "day" / "X.parquet"
    trap.parent.mkdir(parents=True)
    trap.write_text("not parquet")
    with pytest.raises(FileNotFoundError, match="no bars"):
        store.load_bars("X")


def test_module_function_takes_the_boundary_from_base_yaml(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)  # no .env here
    monkeypatch.setenv("ALPHA_ARTIFACTS_DIR", str(tmp_path / "elsewhere"))
    with pytest.raises(ConfigError):  # no config: refuse, do not assume a date
        load_bars("X")
    (tmp_path / "configs").mkdir()
    shutil.copy(REPO / "configs" / "base.yaml", tmp_path / "configs" / "base.yaml")
    store = BarStore(tmp_path / "elsewhere", HOLDOUT)
    plant(store, store.dev_path("X", "day"), daily(HOLDOUT - timedelta(days=3), 6))
    assert len(load_bars("X")) == 3
    assert len(load_bars("X", start=date(2024, 11, 30), end=date(2025, 1, 1))) == 1


# --------------------------------------------------------------------- round trip


def test_round_trip(store: BarStore) -> None:
    bars = daily(date(2020, 1, 1), 10)
    path = store.write_dev_bars("NIFTY 50", "day", bars)
    assert path == store.artifacts_dir / "data" / "dev" / "day" / "NIFTY 50.parquet"
    loaded = store.load_bars("NIFTY 50")
    pd.testing.assert_frame_equal(loaded, normalise_bars(bars))
    assert {c: str(t) for c, t in loaded.dtypes.items()} == {
        "ts": "datetime64[us, Asia/Kolkata]",
        "open": "float64",
        "high": "float64",
        "low": "float64",
        "close": "float64",
        "volume": "int64",
        "oi": "Int64",
    }


def test_both_ends_of_the_range_are_inclusive(store: BarStore) -> None:
    store.write_dev_bars("X", "day", daily(date(2020, 1, 1), 10))
    bars = store.load_bars("X", start=date(2020, 1, 3), end=date(2020, 1, 5))
    assert [t.day for t in bars["ts"]] == [3, 4, 5]


def test_end_day_of_minute_bars_is_included_whole(store: BarStore) -> None:
    store.write_dev_bars("X", "minute", minutes("2024-01-02 15:28", 2))
    assert len(store.load_bars("X", "minute", end=date(2024, 1, 2))) == 2


def test_same_bars_give_the_same_bytes(store: BarStore) -> None:
    bars = daily(date(2020, 1, 1), 50)
    a = store.write_dev_bars("A", "day", bars).read_bytes()
    b = store.write_dev_bars("B", "day", bars.copy()).read_bytes()
    assert hashlib.sha256(a).digest() == hashlib.sha256(b).digest()
    assert not list(store.artifacts_dir.rglob("*.tmp"))


def test_open_interest_survives_with_gaps(store: BarStore) -> None:
    bars = daily(date(2020, 1, 1), 3)
    bars["oi"] = pd.array([5, None, 7], dtype="Int64")
    store.write_dev_bars("NIFTY-FUT", "day", bars)
    loaded = store.load_bars("NIFTY-FUT")["oi"]
    assert loaded.isna().tolist() == [False, True, False]
    assert loaded.dropna().tolist() == [5, 7]


# ----------------------------------------------------------------- bad arguments


@pytest.mark.parametrize("symbol", ["../holdout/day/X", "a/b", "a\\b", "C:x", "", ".", "..", "X "])
def test_symbol_cannot_leave_its_directory(store: BarStore, symbol: str) -> None:
    with pytest.raises(ValueError, match="symbol"):
        store.load_bars(symbol)


@pytest.mark.parametrize("dataset", ["", "synth", "synth:", "synth:../x", "synth:a/b", "holdout"])
def test_unknown_dataset_is_refused(store: BarStore, dataset: str) -> None:
    with pytest.raises(ValueError, match="dataset"):
        store.load_bars("X", dataset=dataset)


def test_other_bad_arguments(store: BarStore) -> None:
    with pytest.raises(ValueError, match="interval"):
        store.load_bars("X", "../holdout/day")  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="daily"):
        store.load_bars("X", "minute", dataset="synth:s-1")
    with pytest.raises(ValueError, match="after end"):
        store.load_bars("X", start=date(2020, 1, 2), end=date(2020, 1, 1))
    with pytest.raises(TypeError, match="start"):
        store.load_bars("X", start=datetime(2020, 1, 2))


# --------------------------------------------------------------------- bar schema


def test_fixed_offset_timestamps_become_ist() -> None:
    # Kite delivers "+0530"; UTC input names the same instants.
    bars = daily(date(2020, 1, 1), 3)
    for zone in ("+05:30", "UTC"):
        other = bars.assign(ts=bars["ts"].dt.tz_convert(zone))
        pd.testing.assert_frame_equal(normalise_bars(other), normalise_bars(bars))


def test_normalise_does_not_change_its_input() -> None:
    bars = daily(date(2020, 1, 1), 3)
    before = bars.copy(deep=True)
    normalise_bars(bars)
    pd.testing.assert_frame_equal(bars, before)


def test_bars_that_fail_a_data_check_are_still_bars() -> None:
    # high < low is for the data checks (T-D6) to report, not for the schema to hide.
    bars = daily(date(2020, 1, 1), 3)
    bars.loc[1, "high"] = 1.0
    assert normalise_bars(bars)["high"].iloc[1] == 1.0


def _naive(b: pd.DataFrame) -> pd.DataFrame:
    return b.assign(ts=b["ts"].dt.tz_localize(None))


@pytest.mark.parametrize(
    ("change", "message"),
    [
        (lambda b: b.drop(columns="close"), "close"),
        (lambda b: b.assign(vwap=1.0), "vwap"),
        (_naive, "time zone"),
        (lambda b: b.assign(ts="2020-01-01"), "time zone"),
        (lambda b: b.iloc[::-1], "increasing"),
        (lambda b: pd.concat([b, b.tail(1)]), "increasing"),
        (lambda b: b.assign(ts=b["ts"].where(b.index != 1)), "missing"),
        (lambda b: b.assign(open=np.nan), "open"),
        (lambda b: b.assign(open=np.inf), "open"),
        (lambda b: b.assign(open="x"), "open"),
        (lambda b: b.assign(volume=1.5), "volume"),
        (lambda b: b.assign(volume=-1), "volume"),
        (lambda b: b.assign(volume=np.nan), "volume"),
        (lambda b: b.assign(oi=1.5), "oi"),
    ],
)
def test_malformed_bars_are_refused(change, message: str) -> None:  # type: ignore[no-untyped-def]
    with pytest.raises(BarSchemaError, match=message):
        normalise_bars(change(daily(date(2020, 1, 1), 3)))


def test_daily_bars_must_sit_at_midnight_ist(store: BarStore) -> None:
    with pytest.raises(BarSchemaError, match="00:00"):
        store.write_dev_bars("X", "day", minutes("2024-01-02 09:15", 2))


# --------------------------------------------------------- instrument and source


def test_instrument() -> None:
    nifty = Instrument(
        symbol="NIFTY 50", kind="index", exchange="NSE", source_ref={"instrument_token": 256265}
    )
    assert Instrument.model_validate_json(nifty.model_dump_json()) == nifty
    for bad in ({"kind": "option"}, {"symbol": "../x"}, {"extra": 1}):
        with pytest.raises(ValidationError):
            Instrument.model_validate(nifty.model_dump() | bad)


def test_a_plain_class_satisfies_the_protocol() -> None:
    class Fake:
        name = "fake"

        def list_instruments(self, universe):  # type: ignore[no-untyped-def]
            return []

        def fetch_bars(self, instrument, interval, start, end):  # type: ignore[no-untyped-def]
            return daily(start, 1)

    assert isinstance(Fake(), DataSource)
    assert not isinstance(object(), DataSource)
