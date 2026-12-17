"""CLI skeleton (M0.3): every command in docs/API.md Part 3 is registered."""

from __future__ import annotations

import pytest
import typer
from typer.main import get_command
from typer.testing import CliRunner

from alphaillusion.cli import app

runner = CliRunner()

# The command table of docs/API.md Part 3, one entry per command.
DOCUMENTED_COMMANDS = {
    ("data", "login"),
    ("data", "fetch"),
    ("data", "check"),
    ("data", "freeze"),
    ("data", "verify"),
    ("synth", "build"),
    ("spec", "validate"),
    ("spec", "export-schema"),
    ("gen", "grid"),
    ("gen", "probe"),
    ("gen", "llm"),
    ("run",),
    ("detector", "train"),
    ("detector", "eval"),
    ("holdout", "status"),
    ("holdout", "run"),
    ("figures", "build"),
    ("repro",),
    ("serve",),
}


def registered_commands() -> dict[tuple[str, ...], typer.core.TyperCommand]:
    out = {}
    root = get_command(app)
    assert isinstance(root, typer.core.TyperGroup)
    for name, cmd in root.commands.items():
        if isinstance(cmd, typer.core.TyperGroup):
            for sub_name, sub in cmd.commands.items():
                out[(name, sub_name)] = sub
        else:
            out[(name,)] = cmd
    return out  # type: ignore[return-value]


def test_registered_commands_match_the_documented_table() -> None:
    assert set(registered_commands()) == DOCUMENTED_COMMANDS


def test_top_level_help_lists_every_command_and_group() -> None:
    result = runner.invoke(app, ["--help"])
    assert result.exit_code == 0
    for name in sorted({path[0] for path in DOCUMENTED_COMMANDS}):
        assert name in result.output


@pytest.mark.parametrize("path", sorted(DOCUMENTED_COMMANDS), ids=" ".join)
def test_each_command_has_help(path: tuple[str, ...]) -> None:
    result = runner.invoke(app, [*path, "--help"])
    assert result.exit_code == 0
    assert registered_commands()[path].help


def test_documented_options_exist() -> None:
    def options(path: tuple[str, ...]) -> set[str]:
        return {opt for p in registered_commands()[path].params for opt in p.opts}

    assert {"--interval", "--refetch"} <= options(("data", "fetch"))
    assert "--dry-run" in options(("gen", "llm"))
    assert "--force" in options(("run",))


@pytest.mark.parametrize(
    "argv",
    [["detector", "train"], ["gen", "llm", "--dry-run"], ["run", "x.yaml"], ["figures", "build"]],
    ids=" ".join,
)
def test_stub_exits_non_zero_and_names_its_task(argv: list[str]) -> None:
    result = runner.invoke(app, argv)
    assert result.exit_code == 1
    assert "Not implemented yet" in result.output
