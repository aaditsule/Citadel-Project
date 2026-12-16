"""The stock universe: an index provider's constituent list kept in the repo (D2).

File format: ``# key: value`` lines (``source``, ``retrieved``, ``sha256``; others are
free text), then the provider's CSV unchanged. ``sha256`` is of that CSV with LF line
ends, so an accidental edit of the list is noticed.
"""

from __future__ import annotations

import csv
import hashlib
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from alphaillusion.data.bars import check_symbol

_SYMBOL_COLUMN = "Symbol"
_SERIES_COLUMN = "Series"


class StockListError(ValueError):
    """The constituent file is missing, altered or lacks its source."""


@dataclass(frozen=True)
class StockList:
    symbols: tuple[str, ...]
    """NSE symbols in the provider's order."""
    source: str
    retrieved: date
    sha256: str


def load_stock_list(path: Path) -> StockList:
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError as exc:
        raise StockListError(f"cannot read the stock list {path}: {exc.strerror}") from exc
    comments = [line for line in lines if line.startswith("#")]
    rows = [line for line in lines if not line.startswith("#")]
    header: dict[str, str] = {}
    for line in comments:
        key, _, value = line[1:].partition(":")
        header.setdefault(key.strip(), value.strip())
    for key in ("source", "retrieved", "sha256"):
        if not header.get(key):
            raise StockListError(f"{path} has no '# {key}:' line")
    try:
        retrieved = date.fromisoformat(header["retrieved"])
    except ValueError as exc:
        raise StockListError(f"{path}: 'retrieved' is not a date") from exc
    digest = hashlib.sha256("".join(f"{row}\n" for row in rows).encode()).hexdigest()
    if digest != header["sha256"]:
        raise StockListError(f"{path}: the rows do not match the recorded sha256")

    table = list(csv.DictReader(rows))
    if not table or not {_SYMBOL_COLUMN, _SERIES_COLUMN} <= set(table[0]):
        raise StockListError(f"{path}: expected columns {_SYMBOL_COLUMN} and {_SERIES_COLUMN}")
    if any(row[_SERIES_COLUMN] != "EQ" for row in table):
        raise StockListError(f"{path}: a stock is not in series EQ")
    symbols = tuple(check_symbol(row[_SYMBOL_COLUMN]) for row in table)
    if len(set(symbols)) != len(symbols):
        raise StockListError(f"{path}: a symbol appears twice")
    return StockList(symbols, header["source"], retrieved, digest)
