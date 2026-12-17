"""Signal-free datasets on disk (docs/SDD.md section 4).

A dataset is a set of independent paths matched to one instrument. Its record is
``synth/<synth_id>/synth.json``; path *i* is the dataset ``synth:<synth_id>-p<i>`` for
`load_bars` and for the trial log. Only development bars are used as a source.
"""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path

import numpy as np

from alphaillusion.config.models import SynthMethod
from alphaillusion.data.store import BarStore, default_store, write_parquet
from alphaillusion.ids import content_hash, deterministic_id
from alphaillusion.seeds import derive_seeds, make_rng, spawn
from alphaillusion.synth.paths import METHODS, make_path

_BUILDER_VERSION = 2
"""Part of the ID: raise it when a change to the code changes the paths."""


class SynthError(ValueError):
    """The request for a dataset makes no sense."""


def path_dataset(synth_id: str, path: int) -> str:
    """The ``dataset`` name of one path, as `load_bars` takes it."""
    if path < 0:
        raise SynthError("path numbers start at 0")
    return f"synth:{synth_id}-p{path:02d}"


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _path_seeds(
    root: int, method: SynthMethod, symbol: str, n: int
) -> list[np.random.SeedSequence]:
    """One seed per path. The instrument enters by name and not by position, so a seed
    does not depend on which other instruments are built."""
    parent = derive_seeds(root, METHODS)[method]
    key = int(content_hash(symbol)[:8], 16)
    own = np.random.SeedSequence(parent.entropy, spawn_key=(*parent.spawn_key, key))
    return spawn(own, n)


def build_synth(
    method: SynthMethod,
    source_symbol: str,
    n_paths: int,
    seed: int,
    *,
    store: BarStore | None = None,
) -> str:
    """Build ``n_paths`` paths matched to ``source_symbol`` and return the dataset's ID.

    The ID covers the method, the source bars, ``n_paths`` and ``seed``. A complete
    dataset is left alone; a missing or damaged file makes it be written again, with the
    same bytes. Raises ``FileNotFoundError`` if the source has no development bars.
    """
    if method not in METHODS:
        raise SynthError(f"unknown method {method!r}: use one of {', '.join(METHODS)}")
    if n_paths < 1:
        raise SynthError("n_paths must be at least 1")
    store = store if store is not None else default_store()
    bars = store.load_bars(source_symbol)
    inputs = {
        "builder": _BUILDER_VERSION,
        "method": method,
        "source_symbol": source_symbol,
        "source_sha256": _sha256(store.dev_path(source_symbol, "day")),
        "n_paths": n_paths,
        "seed": seed,
    }
    synth_id = deterministic_id(method, inputs)
    files = [
        store.synth_path(path_dataset(synth_id, i).removeprefix("synth:"), source_symbol)
        for i in range(n_paths)
    ]
    root = store.artifacts_dir / "synth"
    names = [p.relative_to(root).as_posix() for p in files]
    record = root / synth_id / "synth.json"
    if record.is_file():
        known = json.loads(record.read_text(encoding="utf-8"))["files"]
        if all(
            p.is_file() and _sha256(p) == known.get(n) for p, n in zip(files, names, strict=True)
        ):
            return synth_id

    for target, path_seed in zip(
        files, _path_seeds(seed, method, source_symbol, n_paths), strict=True
    ):
        write_parquet(make_path(bars, method, make_rng(path_seed)), target)
    content = {
        "synth_id": synth_id,
        **inputs,
        "first": bars["ts"].iloc[0].date().isoformat(),
        "last": bars["ts"].iloc[-1].date().isoformat(),
        "bars": len(bars),
        "files": {name: _sha256(p) for name, p in zip(names, files, strict=True)},
    }
    record.parent.mkdir(parents=True, exist_ok=True)
    temporary = record.with_name(record.name + ".tmp")
    temporary.write_text(json.dumps(content, indent=2) + "\n", encoding="utf-8", newline="\n")
    os.replace(temporary, record)  # last, so that a record means a complete dataset
    return synth_id
