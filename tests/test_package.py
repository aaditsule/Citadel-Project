"""Scaffold smoke test: the package and every component subpackage import."""

import importlib

import pytest

import alphaillusion

SUBPACKAGES = [
    "config",
    "data",
    "synth",
    "spec",
    "backtest",
    "metrics",
    "generators",
    "runner",
    "detector",
    "figures",
    "api",
]


def test_version_is_set() -> None:
    assert alphaillusion.__version__ == "0.1.0"


@pytest.mark.parametrize("name", SUBPACKAGES)
def test_subpackage_imports(name: str) -> None:
    importlib.import_module(f"alphaillusion.{name}")
