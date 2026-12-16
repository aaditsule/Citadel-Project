"""Kite formats and the stock list (M1.4: T-D1). Fixtures are hand-written in the
layout of docs/BROKER_Zerodha.md section 4; tokens and prices are made up."""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

import pandas as pd
import pytest

from alphaillusion.config import load_config
from alphaillusion.config.models import UniverseConfig
from alphaillusion.data import Instrument, normalise_bars
from alphaillusion.data.kite import KiteResponseError
from alphaillusion.data.kite_format import (
    InstrumentResolutionError,
    parse_candles,
    resolve_instruments,
)
from alphaillusion.data.universe import StockListError, load_stock_list

REPO = Path(__file__).resolve().parents[2]
KITE = REPO / "tests" / "fixtures" / "kite"
MASTER = (KITE / "instruments.csv").read_bytes()
TODAY = date(2026, 12, 16)


def ist(text: str) -> pd.Timestamp:
    return pd.Timestamp(text, tz="Asia/Kolkata")


# --------------------------------------------------------------------------- T-D1


def test_td1_candles_become_bars_with_ist_timestamps() -> None:
    bars = parse_candles((KITE / "candles_day.json").read_bytes())
    expected = pd.DataFrame(
        {
            "ts": [ist("2020-01-01"), ist("2020-01-02")],
            "open": [100.0, 105.0],
            "high": [110.5, 108.0],
            "low": [95.25, 101.0],
            "close": [105.0, 102.75],
            "volume": [0, 1234567890123],
        }
    )
    pd.testing.assert_frame_equal(normalise_bars(bars), normalise_bars(expected))
    assert bars["oi"].isna().all()
    assert str(bars["ts"].dt.tz) == "Asia/Kolkata"


def test_td1_open_interest_is_the_seventh_value() -> None:
    bars = parse_candles((KITE / "candles_day_oi.json").read_bytes())
    assert bars["oi"].tolist() == [5000, 0]


def test_td1_minute_timestamps_keep_their_time() -> None:
    row = ["2017-12-15T09:15:00+0530", 1.0, 1.0, 1.0, 1.0, 5]
    assert parse_candles(candles([row]))["ts"].tolist() == [ist("2017-12-15 09:15")]


def test_empty_page_gives_an_empty_frame_of_the_same_types() -> None:
    empty = parse_candles(candles([]))
    full = parse_candles((KITE / "candles_day.json").read_bytes())
    assert len(empty) == 0
    assert empty.dtypes.to_dict() == full.dtypes.to_dict()


def test_duplicates_and_disorder_are_left_for_the_caller() -> None:
    # Dropping or reordering rows here would hide them from whoever must report them.
    day1 = ["2020-01-01T00:00:00+0530", 1.0, 1.0, 1.0, 1.0, 5]
    day2 = ["2020-01-02T00:00:00+0530", 1.0, 1.0, 1.0, 1.0, 5]
    assert len(parse_candles(candles([day2, day1, day1]))) == 3


def candles(rows: list[list[object]]) -> bytes:
    return json.dumps({"status": "success", "data": {"candles": rows}}).encode()


GOOD = ["2020-01-01T00:00:00+0530", 1.0, 1.0, 1.0, 1.0, 5]


@pytest.mark.parametrize(
    "rows",
    [
        [GOOD[:5]],
        [[*GOOD, 1, 2]],
        [GOOD, [*GOOD, 1]],
        [["2020-01-01T00:00:00", *GOOD[1:]]],  # no offset: the zone would be a guess
        [["yesterday", *GOOD[1:]]],
        [[20200101, *GOOD[1:]]],
        [[GOOD[0], "1.0", *GOOD[2:]]],
        [[GOOD[0], None, *GOOD[2:]]],
        [[*GOOD[:5], 5.5]],
        [[*GOOD[:5], True]],
        ["row"],
    ],
)
def test_unexpected_candle_rows_are_refused(rows: list[list[object]]) -> None:
    with pytest.raises(KiteResponseError):
        parse_candles(candles(rows))


# -------------------------------------------------------------------- instruments

UNIVERSE = UniverseConfig()


def test_universe_resolves_to_tokens() -> None:
    found = resolve_instruments(MASTER, UNIVERSE, ["AAA", "M&M"], TODAY)
    assert [(i.symbol, i.kind, i.exchange, i.source_ref["instrument_token"]) for i in found] == [
        ("NIFTY 50", "index", "NSE", 1001),
        ("NIFTY BANK", "index", "NSE", 1002),
        ("AAA", "stock", "NSE", 2001),  # not the BSE listing, not the BE series
        ("M&M", "stock", "NSE", 2002),
        ("NIFTY-FUT", "future", "NFO", 3002),  # nearest live contract; November has expired
        ("BANKNIFTY-FUT", "future", "NFO", 3004),
    ]
    future = found[4]
    assert future.source_ref == {
        "instrument_token": 3002,
        "tradingsymbol": "NIFTY26DECFUT",
        "continuous": True,
        "expiry": "2026-12-29",
    }
    assert Instrument.model_validate_json(future.model_dump_json()) == future


@pytest.mark.parametrize(
    ("today", "token"),
    [(date(2026, 12, 29), 3002), (date(2026, 12, 30), 3003), (date(2026, 11, 1), 3001)],
)
def test_a_contract_is_live_through_its_expiry_day(today: date, token: int) -> None:
    universe = UniverseConfig(futures=["NIFTY"])
    assert (
        resolve_instruments(MASTER, universe, [], today)[-1].source_ref["instrument_token"] == token
    )


def test_everything_missing_is_named_at_once() -> None:
    universe = UniverseConfig(indices=["NIFTY 51"], futures=["FINNIFTY"])
    # IDX exists on NSE with type EQ, but as an index, so it is no stock.
    with pytest.raises(InstrumentResolutionError) as caught:
        resolve_instruments(MASTER, universe, ["AAA", "GONE", "IDX"], TODAY)
    for name in ("NIFTY 51", "GONE", "IDX", "FINNIFTY"):
        assert name in str(caught.value)
    assert "AAA" not in str(caught.value)


def test_ambiguous_symbol_is_refused() -> None:
    again = MASTER + b'2999,29,AAA,"OTHER",0,,0,0.05,1,EQ,NSE,NSE\n'
    with pytest.raises(InstrumentResolutionError, match=r"AAA.*2 matches"):
        resolve_instruments(again, UNIVERSE, ["AAA"], TODAY)


@pytest.mark.parametrize("master", [b"", b"<html>", b"instrument_token,tradingsymbol\n1,X\n"])
def test_a_master_without_the_documented_columns_is_refused(master: bytes) -> None:
    with pytest.raises(KiteResponseError, match="instrument master"):
        resolve_instruments(master, UNIVERSE, [], TODAY)


# --------------------------------------------------------------------- stock list


def test_stored_nifty_100_list() -> None:
    data = load_config(REPO / "configs" / "base.yaml").data
    assert data.universe.stocks_file is not None
    stocks = load_stock_list(REPO / data.universe.stocks_file)
    assert len(stocks.symbols) == 100
    assert stocks.source.startswith("https://archives.nseindia.com/")
    assert stocks.retrieved == date(2026, 12, 16)
    # The review of 10 August 2026, in force from 30 September 2026, is reflected
    # (NSE Indices press release ind_prs10082026.pdf).
    assert {"BSE", "POWERINDIA", "POLYCAB"} <= set(stocks.symbols)
    assert not {"INDHOTEL", "LODHA", "RECLTD", "SHREECEM", "UNITDSPR"} & set(stocks.symbols)


def stock_file(tmp_path: Path, old: str = "", new: str = "") -> Path:
    text = (REPO / "configs/universe/nifty100_2026-11-30.csv").read_text(encoding="utf-8")
    assert old in text
    path = tmp_path / "list.csv"
    path.write_bytes(text.replace(old, new, 1).encode())
    return path


def test_line_endings_do_not_matter(tmp_path: Path) -> None:
    path = stock_file(tmp_path)
    plain = load_stock_list(path)
    path.write_bytes(path.read_bytes().replace(b"\n", b"\r\n"))
    assert load_stock_list(path) == plain


@pytest.mark.parametrize(
    ("old", "new", "message"),
    [
        (",WIPRO,", ",WIPR0,", "sha256"),
        ("# source: ", "# sauce: ", "source"),
        ("# retrieved: 2026-12-16", "# retrieved: lately", "retrieved"),
    ],
)
def test_edited_or_unsourced_list_is_refused(
    tmp_path: Path, old: str, new: str, message: str
) -> None:
    with pytest.raises(StockListError, match=message):
        load_stock_list(stock_file(tmp_path, old, new))


def test_missing_list_says_so(tmp_path: Path) -> None:
    with pytest.raises(StockListError, match="cannot read"):
        load_stock_list(tmp_path / "none.csv")
