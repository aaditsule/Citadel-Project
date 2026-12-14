"""Logging redaction, seed utilities and deterministic IDs (M0.4). Secrets are fake."""

from __future__ import annotations

import hashlib
import io
import json
import logging
from collections.abc import Iterator
from pathlib import Path

import numpy as np
import pytest

from alphaillusion.ids import canonical_json, content_hash, deterministic_id
from alphaillusion.log import REDACTED, Redactor, get_logger, setup_logging
from alphaillusion.seeds import derive_seeds, make_rng, seed_to_int, spawn

SECRETS = ["fake-kite-secret-0123", "sk-fake-llm-key", "fake-kite"]


@pytest.fixture(autouse=True)
def _restore_logging() -> Iterator[None]:
    yield
    setup_logging()  # drop handlers that point at closed streams or temp files


# ------------------------------------------------------------------------ logging


def test_redactor_replaces_every_occurrence_longest_first() -> None:
    redact = Redactor(SECRETS)
    # "fake-kite" is a prefix of the longer secret; the longer one must go whole.
    assert redact("a fake-kite-secret-0123 b fake-kite c") == f"a {REDACTED} b {REDACTED} c"
    assert Redactor(["", "x"])("axb") == f"a{REDACTED}b"  # empty secrets are ignored


def test_console_and_json_logs_contain_no_secret(tmp_path: Path) -> None:
    console = io.StringIO()
    json_path = tmp_path / "run" / "log.jsonl"
    setup_logging(SECRETS, json_path=json_path, console=console)
    log = get_logger("test")

    log.info("authorising with %s", "sk-fake-llm-key")
    log.warning("header", extra={"headers": {"Authorization": "token fake-kite-secret-0123"}})
    try:
        raise RuntimeError("request failed for key sk-fake-llm-key")
    except RuntimeError:
        log.exception("call failed")
    logging.getLogger("alphaillusion").handlers[1].flush()

    file_text = json_path.read_text(encoding="utf-8")
    for text in (console.getvalue(), file_text):
        assert text.count(REDACTED) >= 3
        for secret in SECRETS:
            assert secret not in text

    lines = [json.loads(line) for line in file_text.splitlines()]
    assert [entry["level"] for entry in lines] == ["INFO", "WARNING", "ERROR"]
    assert lines[0]["message"] == f"authorising with {REDACTED}"
    assert lines[0]["logger"] == "alphaillusion.test"
    assert lines[1]["headers"] == {"Authorization": f"token {REDACTED}"}
    assert "RuntimeError" in lines[2]["exception"]


def test_setup_logging_twice_does_not_duplicate_handlers() -> None:
    first = io.StringIO()
    second = io.StringIO()
    setup_logging(console=first)
    setup_logging(console=second)
    get_logger("test").info("once")
    assert first.getvalue() == ""
    assert second.getvalue().count("once") == 1


# -------------------------------------------------------------------------- seeds


def test_derive_seeds_is_the_documented_spawn() -> None:
    # SDD section 12: numpy.random.SeedSequence(root).spawn() in a fixed order.
    names = ["synth", "grid", "bootstrap"]
    seeds = derive_seeds(20261209, names)
    reference = np.random.SeedSequence(20261209).spawn(3)
    assert list(seeds) == names
    for name, ref in zip(names, reference, strict=True):
        assert seeds[name].spawn_key == ref.spawn_key
        assert seeds[name].entropy == ref.entropy
        assert (
            make_rng(seeds[name]).random(4).tolist()
            == np.random.default_rng(ref).random(4).tolist()
        )


def test_derive_seeds_is_repeatable_and_appending_keeps_existing_seeds() -> None:
    a = derive_seeds(7, ["x", "y"])
    b = derive_seeds(7, ["x", "y", "z"])
    assert seed_to_int(a["x"]) == seed_to_int(b["x"])
    assert seed_to_int(a["y"]) == seed_to_int(b["y"])
    assert len({seed_to_int(s) for s in b.values()}) == 3
    assert seed_to_int(derive_seeds(8, ["x"])["x"]) != seed_to_int(a["x"])


def test_derive_seeds_rejects_duplicates_and_negative_root() -> None:
    with pytest.raises(ValueError, match="unique"):
        derive_seeds(1, ["a", "a"])
    with pytest.raises(ValueError, match="non-negative"):
        derive_seeds(-1, ["a"])


def test_spawn_does_not_mutate_the_parent() -> None:
    parent = derive_seeds(7, ["x"])["x"]
    first = [seed_to_int(s) for s in spawn(parent, 3)]
    second = [seed_to_int(s) for s in spawn(parent, 3)]
    assert first == second
    assert len(set(first)) == 3
    assert parent.n_children_spawned == 0


def test_seed_to_int_is_stable_and_64_bit() -> None:
    seed = derive_seeds(7, ["x"])["x"]
    assert seed_to_int(seed) == seed_to_int(seed)
    assert 0 <= seed_to_int(seed) < 2**64


# ---------------------------------------------------------------------------- ids


def test_canonical_json_is_key_order_independent_and_compact() -> None:
    assert canonical_json({"b": 1, "a": [1, 2.5, None, True], "c": {"y": "é", "x": 0}}) == (
        '{"a":[1,2.5,null,true],"b":1,"c":{"x":0,"y":"é"}}'
    )
    assert canonical_json({"a": 1, "b": 2}) == canonical_json({"b": 2, "a": 1})


def test_canonical_json_rejects_nan_and_non_json_values() -> None:
    with pytest.raises(ValueError, match="Out of range float"):
        canonical_json({"a": float("nan")})
    with pytest.raises(TypeError):
        canonical_json({"a": Path("x")})


def test_deterministic_id_format_and_hash() -> None:
    # SDD section 4: <name>-<first 10 hex of SHA-256>. hashlib is the reference.
    payload = {"seed": 11, "config": {"b": 2, "a": 1}}
    expected = hashlib.sha256(b'{"config":{"a":1,"b":2},"seed":11}').hexdigest()
    assert content_hash(payload) == expected
    assert deterministic_id("grid-main", payload) == f"grid-main-{expected[:10]}"
    assert deterministic_id("grid-main", {"config": {"a": 1, "b": 2}, "seed": 11}) == (
        deterministic_id("grid-main", payload)
    )
    assert deterministic_id("grid-main", {**payload, "seed": 12}) != (
        deterministic_id("grid-main", payload)
    )


@pytest.mark.parametrize("name", ["", "Grid", "a b", "-x", "a/b"])
def test_deterministic_id_rejects_bad_names(name: str) -> None:
    with pytest.raises(ValueError, match="invalid id name"):
        deterministic_id(name, {})
