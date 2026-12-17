"""Holdout guard and token (M1.8: T-D10, and the guard's part of T-R7).

The "holdout" here is a few invented days in a temporary folder, and the git
repositories are made for each test."""

from __future__ import annotations

import hashlib
import json
import pickle
import subprocess
from datetime import UTC, date, datetime
from pathlib import Path

import pandas as pd
import pytest
from typer.testing import CliRunner

from alphaillusion.cli import app
from alphaillusion.data.holdout import (
    GuardState,
    HoldoutError,
    HoldoutToken,
    guard_state,
    issue_token,
    load_bars_with_holdout,
)
from alphaillusion.data.store import BarStore, HoldoutBoundaryError, write_parquet

REPO = Path(__file__).resolve().parents[2]
HOLDOUT = date(2020, 1, 20)
DEV_DAYS = [date(2020, 1, 16), date(2020, 1, 17)]
LATE_DAYS = [date(2020, 1, 20), date(2020, 1, 21)]
NOW = datetime(2027, 3, 1, 9, 30, tzinfo=UTC)
FINAL = "# Plan\n\nStatus: **FINAL** · Finalised on: 2027-03-01\n"
DRAFT = "# Plan\n\nStatus: **DRAFT — not final** · Finalised on: ______\n"


def bars(days: list[date]) -> pd.DataFrame:
    return pd.DataFrame(
        {
            "ts": pd.to_datetime(days).tz_localize("Asia/Kolkata").as_unit("us"),
            **dict.fromkeys(("open", "high", "low", "close"), 100.0),
            "volume": 1,
            "oi": pd.array([None] * len(days), dtype="Int64"),
        }
    )


class Project:
    def __init__(self, folder: Path) -> None:
        self.repo = folder / "repo"
        self.repo.mkdir()
        self.artifacts = self.repo / "artifacts"
        self.store = BarStore(self.artifacts, HOLDOUT)
        self.ledger = self.artifacts / "holdout_ledger.json"
        self.holdout_file = self.artifacts / "data" / "holdout" / "day" / "AAA.parquet"
        self.plan = self.repo / "docs" / "PREREGISTRATION.md"
        self.plan.parent.mkdir()
        (self.repo / ".gitignore").write_text("artifacts/\n")
        self.git("init", "-q")
        self.write_plan(FINAL)
        self.commit()
        self.store.write_dev_bars("AAA", "day", bars(DEV_DAYS))
        write_parquet(bars(LATE_DAYS), self.holdout_file)

    def git(self, *argv: str) -> str:
        identity = ["-c", "user.name=t", "-c", "user.email=t@example.com"]
        options = [*identity, "-c", "commit.gpgsign=false", "-c", "core.autocrlf=false"]
        command = ["git", "-C", str(self.repo), *options, *argv]
        return subprocess.run(command, check=True, capture_output=True, text=True).stdout.strip()

    def write_plan(self, text: str) -> None:
        self.plan.write_text(text, encoding="utf-8", newline="\n")

    def commit(self) -> None:
        self.git("add", "-A")
        self.git("commit", "-q", "--allow-empty", "-m", "x")

    def state(self) -> GuardState:
        return guard_state(self.repo, self.artifacts)

    def issue(self) -> HoldoutToken:
        return issue_token(self.repo, self.artifacts, "final-1", now=lambda: NOW)

    def load(self, token: object) -> pd.DataFrame:
        return load_bars_with_holdout("AAA", "day", token, store=self.store)  # type: ignore[arg-type]


@pytest.fixture
def project(tmp_path: Path) -> Project:
    return Project(tmp_path)


# -------------------------------------------------------------------------- T-D10


@pytest.mark.parametrize("token", [None, "token", True, HoldoutToken("final-1", "guess")], ids=repr)
def test_td10_no_token_no_bars(project: Project, token: object) -> None:
    with pytest.raises(HoldoutError):
        project.load(token)
    project.issue()  # a ledger exists now, but these tokens are still not its token
    with pytest.raises(HoldoutError):
        project.load(token)


def test_td10_refused_before_any_bar_file_is_looked_at(tmp_path: Path) -> None:
    empty = BarStore(tmp_path, HOLDOUT)  # reading would give FileNotFoundError
    with pytest.raises(HoldoutError):
        load_bars_with_holdout("AAA", "day", HoldoutToken("r", "s"), store=empty)


def test_td10_token_cannot_be_made_from_the_ledger(project: Project) -> None:
    project.issue()
    for value in json.loads(project.ledger.read_text(encoding="utf-8")).values():
        with pytest.raises(HoldoutError):
            project.load(HoldoutToken("final-1", value))


def test_td10_token_of_another_run_or_without_its_ledger(project: Project) -> None:
    token = project.issue()
    with pytest.raises(HoldoutError):
        project.load(HoldoutToken("final-2", token.secret))
    project.ledger.unlink()
    with pytest.raises(HoldoutError):
        project.load(token)


def test_issued_token_gives_all_bars(project: Project) -> None:
    token = project.issue()
    for usable in (token, pickle.loads(pickle.dumps(token))):  # worker processes
        assert list(project.load(usable)["ts"].dt.date) == DEV_DAYS + LATE_DAYS
    assert token.secret not in repr(token)
    assert token.secret not in project.ledger.read_text(encoding="utf-8")
    # The ordinary reader is not affected by a used holdout.
    assert list(project.store.load_bars("AAA")["ts"].dt.date) == DEV_DAYS


def test_holdout_file_must_match_the_boundary(project: Project) -> None:
    token = project.issue()
    write_parquet(bars([DEV_DAYS[-1], *LATE_DAYS]), project.holdout_file)
    with pytest.raises(HoldoutBoundaryError):
        project.load(token)
    project.holdout_file.unlink()
    with pytest.raises(FileNotFoundError, match="no holdout bars"):
        project.load(token)


# -------------------------------------------------------------------------- issue


def test_ledger_content(project: Project) -> None:
    project.issue()
    ledger = json.loads(project.ledger.read_text(encoding="utf-8"))
    assert ledger.pop("token_sha256")
    assert ledger == {
        "used_at": "2027-03-01T09:30:00Z",
        "git_commit": project.git("rev-parse", "HEAD"),
        "prereg_sha256": hashlib.sha256(FINAL.encode()).hexdigest(),
        "run_id": "final-1",
    }


def refused(project: Project, reason: str) -> None:
    with pytest.raises(HoldoutError, match=reason):
        project.issue()
    assert not project.ledger.exists()


def test_refused_while_the_plan_is_a_draft(project: Project) -> None:
    project.write_plan(DRAFT)
    project.commit()
    refused(project, "not marked FINAL")


@pytest.mark.parametrize(
    "text",
    [
        "Status: FINAL\n",
        "Status: **FINALISED SOON**\n",
        "Status: **FINAL?**\n",
        "The line will read Status: **FINAL**\n",
        FINAL + DRAFT,
        "",
    ],
)
def test_only_the_exact_status_line_counts(project: Project, text: str) -> None:
    project.write_plan(text)
    project.commit()
    assert not project.state().prereg_final


def test_the_projects_own_plan_is_still_a_draft_or_properly_final() -> None:
    lines = (REPO / "docs" / "PREREGISTRATION.md").read_text(encoding="utf-8").splitlines()
    status = [line for line in lines if line.startswith("Status:")]
    assert len(status) == 1
    assert status[0].startswith(("Status: **DRAFT", "Status: **FINAL** "))


def test_refused_when_the_plan_is_final_only_in_the_working_copy(project: Project) -> None:
    project.write_plan(DRAFT)
    project.commit()
    project.write_plan(FINAL)
    state = project.state()
    assert (state.prereg_committed, state.prereg_final) == (False, False)
    refused(project, "not committed")


def test_refused_without_a_committed_plan(project: Project) -> None:
    project.git("rm", "-q", "--cached", "docs/PREREGISTRATION.md")
    project.git("commit", "-q", "-m", "x")
    assert project.state().prereg_sha256 is None
    refused(project, "not committed")


@pytest.mark.parametrize("name", [".gitignore", "new.py"])
def test_refused_with_a_dirty_tree(project: Project, name: str) -> None:
    with (project.repo / name).open("a") as handle:
        handle.write("\n# changed\n")
    assert project.state().prereg_committed
    refused(project, "uncommitted")


def test_second_attempt_is_refused_and_leaves_the_ledger(project: Project) -> None:
    project.issue()
    before = project.ledger.read_bytes()
    with pytest.raises(HoldoutError, match="already been used"):
        project.issue()
    assert project.ledger.read_bytes() == before


def test_two_runs_started_together(project: Project, monkeypatch: pytest.MonkeyPatch) -> None:
    unused = project.state()
    project.issue()
    monkeypatch.setattr("alphaillusion.data.holdout.guard_state", lambda *_: unused)
    with pytest.raises(HoldoutError, match="already been used"):
        project.issue()


def test_ledger_cut_off_by_a_crash_counts_as_used(project: Project) -> None:
    project.ledger.write_bytes(b'{"used_at"')
    with pytest.raises(HoldoutError, match="damaged"):
        project.issue()


def test_outside_a_repository(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GIT_DIR", str(REPO / ".git"))  # must not be followed
    with pytest.raises(HoldoutError, match="git"):
        guard_state(tmp_path, tmp_path)


# --------------------------------------------------------------- who may use it


def test_no_other_code_uses_the_guarded_functions() -> None:
    """Extend the list only for the final run (M6.8)."""
    allowed = {"data/holdout.py"}
    source = REPO / "src" / "alphaillusion"
    users = {
        path.relative_to(source).as_posix()
        for path in source.rglob("*.py")
        if any(
            name in path.read_text(encoding="utf-8")
            for name in ("load_bars_with_holdout", "issue_token", "HoldoutToken")
        )
    }
    assert users == allowed


def test_status_command(project: Project, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ALPHA_ARTIFACTS_DIR", str(project.artifacts))
    monkeypatch.chdir(project.repo)
    result = CliRunner().invoke(app, ["holdout", "status"])
    assert result.exit_code == 0, result.output
    assert "not used" in result.output
    assert not project.ledger.exists()

    project.issue()
    result = CliRunner().invoke(app, ["holdout", "status"])
    assert result.exit_code == 0, result.output
    assert "final-1" in result.output
    assert "already been used" in result.output
