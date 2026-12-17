"""Pools of strategies on disk (docs/SDD.md sections 4 and 5.2).

A pool is ``pools/<pool_id>/pool.json`` and ``strategies.parquet``, with one row per
generated item, valid or not. ``pool.json`` is written last and holds the hash of the
strategies, so a pool that has one and matches it is complete.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

from alphaillusion.config import load_env

_text, _int, _float = pa.string(), pa.int32(), pa.float64()
POOL_SCHEMA = pa.schema(
    [
        pa.field("pool_id", _text, nullable=False),
        pa.field("item_id", _text, nullable=False),
        pa.field("generator", _text, nullable=False),
        ("provider", _text),
        ("model", _text),
        ("prompt_id", _text),
        ("prompt_style", _text),
        ("temperature", _float),
        ("sample_seed", pa.int64()),
        ("call_id", _text),
        pa.field("valid", pa.bool_(), nullable=False),
        pa.field("invalid_reasons", pa.list_(_text), nullable=False),
        ("spec_json", _text),
        ("spec_hash", _text),
        ("n_params", _int),
        ("n_indicators", _int),
        ("n_conditions", _int),
        ("depth", _int),
        ("created_at", pa.timestamp("us", tz="UTC")),
    ]
)
"""``created_at`` is when an LLM answered; null for a grid pool, which would otherwise
differ from one build to the next."""

_POOL_ID = re.compile(r"[a-z0-9][a-z0-9_-]*")


class PoolError(ValueError):
    """A pool cannot be built or read."""


def pool_dir(pool_id: str, artifacts_dir: Path | None = None) -> Path:
    if not _POOL_ID.fullmatch(pool_id):
        raise PoolError(f"not a pool ID: {pool_id!r}")
    root = artifacts_dir if artifacts_dir is not None else load_env().artifacts_dir
    return root / "pools" / pool_id


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def is_complete(folder: Path) -> bool:
    """Whether the folder holds a record and exactly the strategies it was written for."""
    record, strategies = folder / "pool.json", folder / "strategies.parquet"
    if not (record.is_file() and strategies.is_file()):
        return False
    known = json.loads(record.read_text(encoding="utf-8")).get("strategies_sha256")
    return bool(known == _sha256(strategies))


def write_pool(folder: Path, rows: Sequence[Mapping[str, Any]], record: Mapping[str, Any]) -> None:
    """Write the strategies, then the record. Equal rows give equal bytes. Every row has
    every column of `POOL_SCHEMA`."""
    for row in rows:
        if set(row) != set(POOL_SCHEMA.names):
            raise PoolError(f"wrong columns: {sorted(set(row) ^ set(POOL_SCHEMA.names))}")
    table = pa.Table.from_pylist([dict(row) for row in rows], schema=POOL_SCHEMA)
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / "strategies.parquet"
    temporary = folder / "strategies.parquet.tmp"
    pq.write_table(table, temporary, compression="zstd")
    os.replace(temporary, target)
    content = {**record, "strategies_sha256": _sha256(target)}
    temporary = folder / "pool.json.tmp"
    temporary.write_text(
        json.dumps(content, indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n"
    )
    os.replace(temporary, folder / "pool.json")


def load_pool(
    pool_id: str, valid_only: bool = True, *, artifacts_dir: Path | None = None
) -> pd.DataFrame:
    """The strategies of a pool in stored order, one row per item (SDD 5.2).

    Raises `PoolError` if the pool is missing, incomplete or changed since it was built.
    """
    folder = pool_dir(pool_id, artifacts_dir)
    if not is_complete(folder):
        raise PoolError(f"pool {pool_id} is missing, incomplete or changed: {folder}")
    table = pq.read_table(folder / "strategies.parquet", partitioning=None)
    pool: pd.DataFrame = table.to_pandas()
    return pool[pool["valid"]].reset_index(drop=True) if valid_only else pool
