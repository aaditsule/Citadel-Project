"""The holdout guard (docs/SDD.md section 11): the conditions for the single final run,
the ledger that records it, and the only function that reads the holdout bars.

It protects against mistakes, not against someone determined to get around it.
"""

from __future__ import annotations

import hashlib
import hmac
import os
import re
import secrets
import subprocess
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

import pandas as pd
from pydantic import AwareDatetime, BaseModel, ConfigDict, ValidationError

from alphaillusion.config.models import Interval
from alphaillusion.data.bars import check_symbol, normalise_bars
from alphaillusion.data.store import (
    BarStore,
    HoldoutBoundaryError,
    default_store,
    midnight,
    read_parquet,
)

LEDGER_NAME = "holdout_ledger.json"
PREREGISTRATION = "docs/PREREGISTRATION.md"
# The template reads "Status: **DRAFT — not final**", so the word alone is not enough.
_FINAL = re.compile(r"^Status: \*\*FINAL\*\*(?=\s|$)", re.MULTILINE)
_STATUS = re.compile(r"^Status:", re.MULTILINE)


class HoldoutError(RuntimeError):
    """The holdout may not be used."""


class Ledger(BaseModel):
    """Written once, when the token is issued."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    used_at: AwareDatetime
    git_commit: str
    prereg_sha256: str
    """Of the committed file, as in ``git show <commit>:docs/PREREGISTRATION.md``."""
    run_id: str
    token_sha256: str


@dataclass(frozen=True)
class HoldoutToken:
    """Permission to read the holdout bars, from `issue_token` only. The ledger holds just
    the hash of its secret, so a token cannot be made from the ledger and ends with the
    run that got it."""

    run_id: str
    secret: str = field(repr=False)


@dataclass(frozen=True)
class GuardState:
    prereg_committed: bool
    """In the latest commit, and the working copy does not differ."""
    prereg_final: bool
    tree_clean: bool
    git_commit: str
    prereg_sha256: str | None
    ledger: Ledger | None

    @property
    def obstacles(self) -> list[str]:
        """Why the final run would be refused; empty if it would not."""
        checks = [
            (self.ledger is None, f"the holdout has already been used ({LEDGER_NAME} exists)"),
            (self.prereg_committed, f"{PREREGISTRATION} is not committed as it is"),
            (self.prereg_final, f"{PREREGISTRATION} is not marked FINAL"),
            (self.tree_clean, "the working tree has uncommitted changes"),
        ]
        return [text for passed, text in checks if not passed]


def _git(repo: Path, *argv: str) -> subprocess.CompletedProcess[bytes]:
    # Variables such as GIT_DIR, set inside a git hook, would point at another repository.
    env = {name: value for name, value in os.environ.items() if not name.startswith("GIT_")}
    try:
        return subprocess.run(["git", "-C", str(repo), *argv], capture_output=True, env=env)
    except OSError as exc:
        raise HoldoutError(f"git could not be run: {exc}") from exc


def _git_output(repo: Path, *argv: str) -> bytes:
    result = _git(repo, *argv)
    if result.returncode != 0:
        detail = result.stderr.decode("utf-8", "replace").strip()
        raise HoldoutError(f"git {argv[0]} failed: {detail}")
    return result.stdout


def _read_ledger(artifacts_dir: Path) -> Ledger | None:
    path = artifacts_dir / LEDGER_NAME
    try:
        return Ledger.model_validate_json(path.read_bytes())
    except FileNotFoundError:
        return None
    except ValidationError as exc:
        # A ledger cut off by a crash still means that a token was issued.
        raise HoldoutError(f"{path} exists but is damaged; the holdout counts as used") from exc


def guard_state(repo: Path, artifacts_dir: Path) -> GuardState:
    """The state of every condition. Reads no market data."""
    ledger = _read_ledger(artifacts_dir)
    commit = _git_output(repo, "rev-parse", "--verify", "HEAD").decode().strip()
    changes = _git_output(repo, "status", "--porcelain", "--untracked-files=normal")
    own = _git_output(repo, "status", "--porcelain", "--", PREREGISTRATION)
    committed = _git(repo, "show", f"{commit}:{PREREGISTRATION}")
    exists = committed.returncode == 0
    text = committed.stdout.decode("utf-8", "replace").replace("\r\n", "\n")
    return GuardState(
        prereg_committed=exists and not own.strip(),
        prereg_final=exists and _FINAL.search(text) is not None and len(_STATUS.findall(text)) == 1,
        tree_clean=not changes.strip(),
        git_commit=commit,
        prereg_sha256=hashlib.sha256(committed.stdout).hexdigest() if exists else None,
        ledger=ledger,
    )


def issue_token(
    repo: Path,
    artifacts_dir: Path,
    run_id: str,
    *,
    now: Callable[[], datetime] = lambda: datetime.now(UTC),
) -> HoldoutToken:
    """Check every condition, write the ledger and return the token. **This uses up the
    holdout.** For ``alpha holdout run`` only. Raises `HoldoutError`, and writes nothing,
    if a condition is not met."""
    if not run_id:
        raise ValueError("run_id is empty")
    state = guard_state(repo, artifacts_dir)
    if state.obstacles or state.prereg_sha256 is None:
        raise HoldoutError("the holdout stays locked: " + "; ".join(state.obstacles))
    token = HoldoutToken(run_id=run_id, secret=secrets.token_hex(32))
    ledger = Ledger(
        used_at=now(),
        git_commit=state.git_commit,
        prereg_sha256=state.prereg_sha256,
        run_id=run_id,
        token_sha256=_digest(token),
    )
    artifacts_dir.mkdir(parents=True, exist_ok=True)
    try:
        # "x": of two runs started together, one fails here.
        with (artifacts_dir / LEDGER_NAME).open("xb") as handle:
            handle.write(ledger.model_dump_json(indent=1).encode() + b"\n")
            handle.flush()
            os.fsync(handle.fileno())
    except FileExistsError as exc:
        raise HoldoutError(f"the holdout has already been used ({LEDGER_NAME} exists)") from exc
    return token


def _digest(token: HoldoutToken) -> str:
    return hashlib.sha256(token.secret.encode()).hexdigest()


def _check_token(token: HoldoutToken, artifacts_dir: Path) -> None:
    if not isinstance(token, HoldoutToken):
        raise HoldoutError("the holdout can be read only with the token of `alpha holdout run`")
    ledger = _read_ledger(artifacts_dir)
    if (
        ledger is None
        or ledger.run_id != token.run_id
        or not hmac.compare_digest(ledger.token_sha256, _digest(token))
    ):
        raise HoldoutError("the holdout token does not belong to the recorded holdout run")


def load_bars_with_holdout(
    symbol: str, interval: Interval, token: HoldoutToken, *, store: BarStore | None = None
) -> pd.DataFrame:
    """All bars of an instrument, development and holdout, in SDD 5.1 form. Raises
    `HoldoutError` before touching any bar file unless ``token`` is the one recorded in
    the ledger."""
    store = store if store is not None else default_store()
    _check_token(token, store.artifacts_dir)
    dev = store.load_bars(symbol, interval)
    path = store.artifacts_dir / "data" / "holdout" / interval / f"{check_symbol(symbol)}.parquet"
    if not path.is_file():
        raise FileNotFoundError(f"no holdout bars for {symbol!r} ({interval}) at {path}")
    late = read_parquet(path)
    if bool((late["ts"] < midnight(store.holdout_start)).any()):
        raise HoldoutBoundaryError(f"{path} has bars before holdout_start")
    parts = [part for part in (dev, late) if len(part)]
    return normalise_bars(pd.concat(parts, ignore_index=True)) if parts else dev
