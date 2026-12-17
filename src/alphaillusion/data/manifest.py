"""The data manifest: what was frozen, with a SHA-256 per file (FR-D2).

It holds dates, counts and hashes, never a price, so it can be published. Verification
hashes the holdout files as bytes; it does not interpret them.
"""

from __future__ import annotations

import hashlib
import json
import os
from datetime import date
from pathlib import Path, PurePosixPath
from typing import Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, ValidationError

from alphaillusion.config.models import InstrumentClass, Interval

MANIFEST_NAME = "manifest.json"
BAR_FOLDERS = ("dev", "holdout")


class ManifestError(ValueError):
    """There is no readable manifest."""


class _Frozen(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class FrozenFile(_Frozen):
    path: str
    """Relative to ``artifacts/data``, with forward slashes."""
    sha256: str
    rows: int | None = None
    """Bars in the file; None for the instrument list."""


class FrozenInstrument(_Frozen):
    symbol: str
    kind: InstrumentClass
    interval: Interval
    first: date | None
    last: date | None
    dev_bars: int
    holdout_bars: int
    before_listing_dropped: int = 0
    """Source rows from before ``data.listed_from``, left out of the bar files (D43)."""
    repeated_days: list[date] = []
    """Days for which the source had several bars; the latest one is kept (D44)."""
    first_kept: list[date] = []
    """Those of them on which the earliest is kept instead (D45)."""


class FrozenUniverse(_Frozen):
    indices: list[str]
    stocks: list[str]
    futures: list[str]
    stocks_source: str
    stocks_retrieved: date
    stocks_sha256: str


class EarlierFreeze(_Frozen):
    manifest_sha256: str
    holdout_start: date
    freeze_date: date
    fetch_rounds: dict[Interval, int]
    fetched_to: AwareDatetime


class Manifest(_Frozen):
    format: Literal[1] = 1
    source: str
    start: date
    freeze_date: date
    holdout_start: date
    fetched_from: AwareDatetime
    """Time of the first and last stored response. The time of the freeze itself is not
    recorded, so freezing the same data again gives the same manifest."""
    fetched_to: AwareDatetime
    fetch_rounds: dict[Interval, int]
    """The ``--refetch`` round frozen, per interval. An interval that is not listed is
    not part of this freeze."""
    checks_passed: bool
    universe: FrozenUniverse
    instruments: list[FrozenInstrument]
    files: list[FrozenFile]
    history: list[EarlierFreeze] = []
    """Freezes that this one replaced, oldest first."""


class ManifestMismatch(_Frozen):
    path: str
    problem: Literal["missing", "changed", "unlisted", "holdout_start"]


def file_sha256(path: Path) -> str:
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def load_manifest(data_dir: Path) -> Manifest:
    path = data_dir / MANIFEST_NAME
    try:
        return Manifest.model_validate_json(path.read_bytes())
    except FileNotFoundError as exc:
        raise ManifestError(f"no manifest at {path}: run `alpha data freeze` first") from exc
    except ValidationError as exc:
        raise ManifestError(f"{path} is damaged") from exc


def write_manifest(manifest: Manifest, data_dir: Path) -> None:
    path = data_dir / MANIFEST_NAME
    text = json.dumps(manifest.model_dump(mode="json"), indent=1, ensure_ascii=False)
    temporary = path.with_name(path.name + ".tmp")
    try:
        temporary.write_text(text + "\n", encoding="utf-8", newline="\n")
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def manifest_hash(data_dir: Path) -> str:
    """SHA-256 of ``manifest.json`` itself, as any checksum tool gives it. Runs and the
    pre-registration record this value."""
    path = data_dir / MANIFEST_NAME
    if not path.is_file():
        raise ManifestError(f"no manifest at {path}: run `alpha data freeze` first")
    return file_sha256(path)


def stored_bar_files(data_dir: Path) -> set[str]:
    return {
        path.relative_to(data_dir).as_posix()
        for folder in BAR_FOLDERS
        for path in (data_dir / folder).rglob("*")
        if path.is_file()
    }


def verify_manifest(data_dir: Path, holdout_start: date) -> list[ManifestMismatch]:
    """Recompute every hash; an empty list means verified.

    Also reported: bar files the manifest does not list, and a manifest frozen with
    another boundary than ``holdout_start``, the one `load_bars` uses. Changes to the
    manifest itself show only in `manifest_hash`."""
    manifest = load_manifest(data_dir)
    found = []
    if manifest.holdout_start != holdout_start:
        found.append(ManifestMismatch(path=MANIFEST_NAME, problem="holdout_start"))
    for entry in manifest.files:
        path = data_dir / PurePosixPath(entry.path)
        if not path.is_file():
            found.append(ManifestMismatch(path=entry.path, problem="missing"))
        elif file_sha256(path) != entry.sha256:
            found.append(ManifestMismatch(path=entry.path, problem="changed"))
    for extra in sorted(stored_bar_files(data_dir) - {entry.path for entry in manifest.files}):
        found.append(ManifestMismatch(path=extra, problem="unlisted"))
    return found
