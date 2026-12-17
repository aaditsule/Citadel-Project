"""The grid pool (M5.1: T-G1, T-S6)."""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path
from typing import Any

import pytest
from typer.testing import CliRunner

from alphaillusion.cli import app
from alphaillusion.config import load_config
from alphaillusion.config.loader import load_raw
from alphaillusion.config.models import GridConfig
from alphaillusion.generators import PoolError, generate_grid_pool, grid_pool_id, load_pool
from alphaillusion.generators.grid import FAMILIES, full_grid
from alphaillusion.spec import StrategySpec, parse_and_validate, spec_hash

CONFIG = Path(__file__).resolve().parents[2] / "configs" / "grid.yaml"
RAW: dict[str, Any] = load_raw(CONFIG)["grid"]


def documented() -> GridConfig:
    grid = load_config(CONFIG).grid
    assert grid is not None
    return grid


def small(**changes: Any) -> GridConfig:
    """Eight families with one combination each, and two overlays: 16 strategies."""
    families = {
        "sma_cross": {"fast": [10], "slow": [50]},
        "ema_cross": {"fast": [10], "slow": [50]},
        "price_vs_ma": {"period": [200]},
        "rsi_revert": {"period": [14], "entry": [30], "exit": [55]},
        "bb_revert": {"period": [20], "k": [2.0]},
        "donchian": {"entry": [20], "exit": [10]},
        "roc_mom": {"period": [60], "threshold": [7.5]},
        "macd_cross": {"fast": [12], "slow": [26], "signal": [9]},
    }
    base = {
        "seed": 1,
        "target_size": 10,
        "sampling": "random",
        "families": families,
        "risk_overlay": {"stop_loss_pct": [None, 5], "max_holding_days": [None]},
    }
    return GridConfig.model_validate(base | changes)


@pytest.fixture(scope="module")
def whole() -> list[StrategySpec | None]:
    return full_grid(documented())


def test_the_documented_grid_is_complete(whole: list[StrategySpec | None]) -> None:  # T-G1
    assert len(whole) == 13_962
    specs = [spec for spec in whole if spec is not None]
    assert len(specs) == 13_962
    assert len({spec_hash(spec) for spec in specs}) == 13_962  # no strategy twice
    assert len({spec.name for spec in specs}) == 13_962
    assert Counter(spec.name.split()[0] for spec in specs) == {
        family: 6 * n
        for family, n in {
            "sma_cross": 250, "ema_cross": 250, "price_vs_ma": 80, "rsi_revert": 392,
            "bb_revert": 171, "donchian": 400, "roc_mom": 400, "macd_cross": 384,
        }.items()
    }  # fmt: skip


def test_every_family_validates(whole: list[StrategySpec | None]) -> None:  # T-S6
    for spec in whole[::50]:
        assert spec is not None
        again = parse_and_validate(spec.model_dump_json(exclude_none=True))
        assert again.valid
        assert again.spec == spec


def test_the_rules_are_those_of_d56() -> None:
    """Each family written out by hand from the table in STRATEGY_SPEC.md section 8."""

    def ind(id_: str, type_: str, params: dict[str, Any], **more: Any) -> dict[str, Any]:
        return {"id": id_, "type": type_, "params": params, **more}

    def rule(op: str, left: Any, right: Any) -> dict[str, Any]:
        return {"op": op, "left": left, "right": right}

    a, b, close = {"ref": "a"}, {"ref": "b"}, {"price": "close"}
    band = {"period": 20, "k": 2}
    macd = {"fast": 12, "slow": 26, "signal": 9}
    expected = {
        "sma_cross": (
            [ind("a", "sma", {"period": 10}), ind("b", "sma", {"period": 50})],
            rule("cross_above", a, b), rule("cross_below", a, b),
        ),
        "ema_cross": (
            [ind("a", "ema", {"period": 10}), ind("b", "ema", {"period": 50})],
            rule("cross_above", a, b), rule("cross_below", a, b),
        ),
        "price_vs_ma": (
            [ind("a", "sma", {"period": 200})], rule("gt", close, a), rule("lt", close, a),
        ),
        "rsi_revert": (
            [ind("a", "rsi", {"period": 14})],
            rule("lt", a, {"const": 30}), rule("gt", a, {"const": 55}),
        ),
        "bb_revert": (
            [ind("a", "bbands", band, output="lower"), ind("b", "bbands", band, output="middle")],
            rule("lt", close, a), rule("gt", close, b),
        ),
        "donchian": (
            [ind("a", "highest", {"period": 20}, input="high"),
             ind("b", "lowest", {"period": 10}, input="low")],
            rule("gt", close, a), rule("lt", close, b),
        ),
        "roc_mom": (
            [ind("a", "roc", {"period": 60})],
            rule("gt", a, {"const": 7.5}), rule("lt", a, {"const": 7.5}),
        ),
        "macd_cross": (
            [ind("a", "macd", macd, output="line"), ind("b", "macd", macd, output="signal")],
            rule("cross_above", a, b), rule("cross_below", a, b),
        ),
    }  # fmt: skip
    assert set(expected) == set(FAMILIES)
    got = full_grid(small())
    for n, (family, (indicators, entry, exit_)) in enumerate(expected.items()):
        raw = {
            "spec_version": 1, "name": "by hand", "direction": "long_only",
            "indicators": indicators, "entry": entry, "exit": exit_,
        }  # fmt: skip
        for spec, risk in ((got[2 * n], None), (got[2 * n + 1], {"stop_loss_pct": 5})):
            by_hand = parse_and_validate(raw | {"risk": risk}).spec
            assert by_hand is not None
            assert spec is not None
            assert spec.name.startswith(family)
            assert spec_hash(spec) == spec_hash(by_hand)


def test_the_pool_is_the_same_every_time(tmp_path: Path) -> None:  # T-G1
    cfg = documented()
    ids = [generate_grid_pool(cfg, artifacts_dir=tmp_path / name) for name in ("a", "b")]
    assert ids[0] == ids[1] == grid_pool_id(cfg)
    for name in ("pool.json", "strategies.parquet"):
        one, two = (tmp_path / d / "pools" / ids[0] / name for d in ("a", "b"))
        assert one.read_bytes() == two.read_bytes()

    pool = load_pool(ids[0], artifacts_dir=tmp_path / "a")
    assert len(pool) == 9000
    assert pool["valid"].all()
    assert pool["item_id"].is_unique
    assert pool["item_id"].is_monotonic_increasing
    assert pool["spec_hash"].is_unique
    assert (pool["generator"] == "grid").all()
    assert pool["created_at"].isna().all()
    for row in pool.iloc[::300].itertuples():
        spec = parse_and_validate(str(row.spec_json)).spec
        assert spec is not None
        assert spec_hash(spec) == row.spec_hash
    record = json.loads((tmp_path / "a" / "pools" / ids[0] / "pool.json").read_text("utf-8"))
    assert (record["items"], record["full_grid"], record["invalid_combinations"]) == (
        9000, 13_962, 0,
    )  # fmt: skip
    assert sum(record["items_per_family"].values()) == 9000
    # Each family keeps about its share of the grid: 9000/13962 of 480 to 2400 items.
    assert all(0.55 < n / (6 * documented().family_sizes()[f]) < 0.75  # type: ignore[index]
               for f, n in record["items_per_family"].items())  # fmt: skip


def test_the_seed_decides_the_draw_but_not_the_item_ids(tmp_path: Path) -> None:
    pools = [
        load_pool(generate_grid_pool(small(seed=s), artifacts_dir=tmp_path), artifacts_dir=tmp_path)
        for s in (1, 2)
    ]
    draws = [dict(zip(p["item_id"], p["spec_hash"], strict=True)) for p in pools]
    assert draws[0] != draws[1]
    assert all(draws[0][item] == draws[1][item] for item in set(draws[0]) & set(draws[1]))


def test_only_the_meaning_of_the_config_counts() -> None:
    families = {
        name: {p: {"range": [v[0], v[0], 1]} for p, v in reversed(params.items())}
        for name, params in reversed(small().model_dump()["families"].items())
    }
    assert grid_pool_id(small(families=families)) == grid_pool_id(small())
    assert grid_pool_id(small(target_size=9)) != grid_pool_id(small())
    assert grid_pool_id(small(seed=2)) != grid_pool_id(small())


def test_invalid_combinations_are_counted_and_not_drawn(tmp_path: Path) -> None:
    cfg = small(
        families={"macd_cross": {"fast": [10, 30], "slow": [20, 40], "signal": [9]}},
        target_size=6,
    )
    assert [spec is None for spec in full_grid(cfg)] == [False] * 4 + [True] * 2 + [False] * 2
    pool_id = generate_grid_pool(cfg, artifacts_dir=tmp_path)
    pool = load_pool(pool_id, artifacts_dir=tmp_path)
    assert pool["item_id"].tolist() == [f"g{i:06d}" for i in (0, 1, 2, 3, 6, 7)]
    record = json.loads((tmp_path / "pools" / pool_id / "pool.json").read_text("utf-8"))
    assert record["invalid_combinations"] == 2
    with pytest.raises(PoolError, match="widen the ranges"):
        generate_grid_pool(cfg.model_copy(update={"target_size": 7}), artifacts_dir=tmp_path)


def test_wrong_parameter_names_are_refused() -> None:
    with pytest.raises(PoolError, match="price_vs_ma takes period"):
        full_grid(small(families={"price_vs_ma": {"length": [5]}}))


def test_a_complete_pool_is_left_alone_and_a_damaged_one_rebuilt(tmp_path: Path) -> None:
    pool_id = generate_grid_pool(small(), artifacts_dir=tmp_path)
    file = tmp_path / "pools" / pool_id / "strategies.parquet"
    content, written = file.read_bytes(), file.stat().st_mtime_ns
    generate_grid_pool(small(), artifacts_dir=tmp_path)
    assert file.stat().st_mtime_ns == written
    file.write_bytes(content[:-1])
    with pytest.raises(PoolError, match="incomplete or changed"):
        load_pool(pool_id, artifacts_dir=tmp_path)
    generate_grid_pool(small(), artifacts_dir=tmp_path)
    assert file.read_bytes() == content


@pytest.mark.parametrize("name", ["grid-main-0000000000", "../data", ""])
def test_a_pool_that_is_not_there(tmp_path: Path, name: str) -> None:
    with pytest.raises(PoolError):
        load_pool(name, artifacts_dir=tmp_path)


def test_command(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ALPHA_ARTIFACTS_DIR", str(tmp_path))
    config = tmp_path / "grid.yaml"
    raw = RAW | {"target_size": 5, "families": {"price_vs_ma": {"period": [5, 10]}}}
    config.write_text(json.dumps({"grid": raw}), encoding="utf-8")  # JSON is YAML
    result = CliRunner().invoke(app, ["gen", "grid", "--config", str(config)])
    assert result.exit_code == 0, result.output
    assert "grid-main-" in result.output
    assert "5 strategies" in result.output
    config.write_text(json.dumps({"grid": raw | {"target_size": 13}}), encoding="utf-8")
    result = CliRunner().invoke(app, ["gen", "grid", "--config", str(config)])
    assert result.exit_code == 1
    assert "Not built" in result.output
