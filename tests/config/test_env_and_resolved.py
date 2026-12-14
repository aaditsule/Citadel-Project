"""Secrets loading and the resolved-config writer (M0.2). All secret values are fake."""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from alphaillusion.config import Config, dump_resolved, load_config, load_env, write_resolved

CONFIGS = Path(__file__).resolve().parents[2] / "configs"
EXAMPLE_CONFIGS = sorted(CONFIGS.glob("*.yaml")) + sorted((CONFIGS / "experiments").glob("*.yaml"))

FAKE_ENV = """\
KITE_API_KEY=fake-kite-key
KITE_API_SECRET="fake kite secret"
ANTHROPIC_API_KEY=fake-anthropic-key
OPENAI_API_KEY=
"""


@pytest.fixture
def env_file(tmp_path: Path) -> Path:
    path = tmp_path / ".env"
    path.write_text(FAKE_ENV, encoding="utf-8")
    return path


# ---------------------------------------------------------------------------- env


def test_load_env_reads_the_file(env_file: Path) -> None:
    env = load_env(env_file, environ={})
    assert env.kite_api_key is not None
    assert env.kite_api_key.get_secret_value() == "fake-kite-key"
    assert env.kite_api_secret is not None
    assert env.kite_api_secret.get_secret_value() == "fake kite secret"
    assert env.openai_api_key is None  # an empty value counts as unset
    assert env.google_api_key is None  # absent
    assert env.artifacts_dir == Path("artifacts")
    assert env.secret_values() == ["fake-kite-key", "fake kite secret", "fake-anthropic-key"]


def test_process_environment_overrides_the_file(env_file: Path) -> None:
    env = load_env(
        env_file, environ={"KITE_API_KEY": "from-environ", "ALPHA_ARTIFACTS_DIR": "elsewhere"}
    )
    assert env.kite_api_key is not None
    assert env.kite_api_key.get_secret_value() == "from-environ"
    assert env.artifacts_dir == Path("elsewhere")


def test_missing_env_file_is_not_an_error(tmp_path: Path) -> None:
    env = load_env(tmp_path / "absent.env", environ={})
    assert env.secret_values() == []


def test_secrets_do_not_appear_in_repr_or_dump(env_file: Path) -> None:
    env = load_env(env_file, environ={})
    for text in (repr(env), str(env), env.model_dump_json(), str(env.model_dump())):
        for secret in env.secret_values():
            assert secret not in text


def test_load_env_does_not_touch_os_environ(
    env_file: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import os

    monkeypatch.delenv("KITE_API_KEY", raising=False)
    load_env(env_file)
    assert "KITE_API_KEY" not in os.environ


# ----------------------------------------------------------------------- resolved


@pytest.mark.parametrize("path", EXAMPLE_CONFIGS, ids=lambda p: p.name)
def test_resolved_config_round_trips(path: Path) -> None:
    cfg = load_config(path)
    text = dump_resolved(cfg)
    assert Config.model_validate(yaml.safe_load(text)).model_dump() == cfg.model_dump()


def test_resolved_config_is_explicit_and_has_no_extends() -> None:
    cfg = load_config(CONFIGS / "experiments" / "e3_grid_vs_llm.yaml")
    data = yaml.safe_load(dump_resolved(cfg))
    assert "extends" not in data
    assert data["experiment"] == "e3_grid_vs_llm"
    assert data["splits"]["eras"]["E-A"] == {
        "is": ["2010-01-01", "2015-12-31"],
        "oos": ["2016-01-01", "2017-12-31"],
    }
    assert data["metrics"]["pbo"]["blocks"] == 16  # a default, stated explicitly
    assert data["costs"]["profiles"]["low"]["inherit"] == "realistic"


def test_resolved_config_is_deterministic(tmp_path: Path) -> None:
    path = CONFIGS / "experiments" / "e3_grid_vs_llm.yaml"
    write_resolved(load_config(path), tmp_path / "a.yaml")
    write_resolved(load_config(path), tmp_path / "b.yaml")
    a = (tmp_path / "a.yaml").read_bytes()
    assert a == (tmp_path / "b.yaml").read_bytes()
    assert b"\r" not in a  # LF on every platform, so hashes agree across machines
