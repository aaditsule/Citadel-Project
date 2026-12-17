"""The brute-force grid (docs/STRATEGY_SPEC.md section 8; D23, D56).

Every combination of a family's parameters is crossed with every risk overlay. The
pool is a random draw from that full grid without replacement.
"""

from __future__ import annotations

import itertools
from collections.abc import Callable
from pathlib import Path
from typing import Any, get_args

from alphaillusion.config.models import GridConfig, GridFamily, Number, expand_values
from alphaillusion.generators.pool import PoolError, is_complete, pool_dir, write_pool
from alphaillusion.ids import deterministic_id
from alphaillusion.seeds import derive_seeds, make_rng
from alphaillusion.spec import StrategySpec, complexity, parse_and_validate, spec_hash

GRID_POOL = "grid-main"
"""The name experiments use for the grid pool (docs/CONFIG.md section 2)."""

_BUILDER_VERSION = 1
"""Part of the ID: raise it when a change to the code changes the strategies."""

Json = dict[str, Any]
Rules = tuple[list[Json], Json, Json]
"""Indicators, entry, exit."""

_CLOSE: Json = {"price": "close"}


def _ref(name: str) -> Json:
    return {"ref": name}


def _when(op: str, left: Json, right: Json | Number) -> Json:
    return {"op": op, "left": left, "right": right if isinstance(right, dict) else {"const": right}}


def _indicator(name: str, kind: str, source: str = "close", output: str | None = None,
               **params: Number) -> Json:  # fmt: skip
    own = {"id": name, "type": kind, "input": source, "params": params}
    return own if output is None else {**own, "output": output}


def _averages(kind: str, fast: Number, slow: Number) -> Rules:
    return (
        [_indicator("fast", kind, period=fast), _indicator("slow", kind, period=slow)],
        _when("cross_above", _ref("fast"), _ref("slow")),
        _when("cross_below", _ref("fast"), _ref("slow")),
    )


def _sma_cross(fast: Number, slow: Number) -> Rules:
    return _averages("sma", fast, slow)


def _ema_cross(fast: Number, slow: Number) -> Rules:
    return _averages("ema", fast, slow)


def _price_vs_ma(period: Number) -> Rules:
    return (
        [_indicator("mean", "sma", period=period)],
        _when("gt", _CLOSE, _ref("mean")),
        _when("lt", _CLOSE, _ref("mean")),
    )


def _rsi_revert(period: Number, entry: Number, exit: Number) -> Rules:
    return (
        [_indicator("rsi", "rsi", period=period)],
        _when("lt", _ref("rsi"), entry),
        _when("gt", _ref("rsi"), exit),
    )


def _bb_revert(period: Number, k: Number) -> Rules:
    return (
        [
            _indicator("lower", "bbands", output="lower", period=period, k=k),
            _indicator("middle", "bbands", output="middle", period=period, k=k),
        ],
        _when("lt", _CLOSE, _ref("lower")),
        _when("gt", _CLOSE, _ref("middle")),
    )


def _donchian(entry: Number, exit: Number) -> Rules:
    return (
        [
            _indicator("top", "highest", "high", period=entry),
            _indicator("bottom", "lowest", "low", period=exit),
        ],
        _when("gt", _CLOSE, _ref("top")),
        _when("lt", _CLOSE, _ref("bottom")),
    )


def _roc_mom(period: Number, threshold: Number) -> Rules:
    return (
        [_indicator("roc", "roc", period=period)],
        _when("gt", _ref("roc"), threshold),
        _when("lt", _ref("roc"), threshold),
    )


def _macd_cross(fast: Number, slow: Number, signal: Number) -> Rules:
    return (
        [
            _indicator(name, "macd", output=name, fast=fast, slow=slow, signal=signal)
            for name in ("line", "signal")
        ],
        _when("cross_above", _ref("line"), _ref("signal")),
        _when("cross_below", _ref("line"), _ref("signal")),
    )


FAMILIES: dict[GridFamily, tuple[tuple[str, ...], Callable[..., Rules]]] = {
    "sma_cross": (("fast", "slow"), _sma_cross),
    "ema_cross": (("fast", "slow"), _ema_cross),
    "price_vs_ma": (("period",), _price_vs_ma),
    "rsi_revert": (("period", "entry", "exit"), _rsi_revert),
    "bb_revert": (("period", "k"), _bb_revert),
    "donchian": (("entry", "exit"), _donchian),
    "roc_mom": (("period", "threshold"), _roc_mom),
    "macd_cross": (("fast", "slow", "signal"), _macd_cross),
}
"""Parameters in the order the grid varies them, and the rules they give."""
assert set(FAMILIES) == set(get_args(GridFamily))


def _expanded(cfg: GridConfig) -> dict[str, dict[str, list[Number]]]:
    """The values of each family in the fixed order of `FAMILIES`, so that neither the
    order nor the notation of the config file matters."""
    values: dict[str, dict[str, list[Number]]] = {}
    for family, (names, _) in FAMILIES.items():
        if family not in cfg.families:
            continue
        given = cfg.families[family]
        if set(given) != set(names):
            raise PoolError(
                f"grid family {family} takes {', '.join(names)}; the config has {', '.join(given)}"
            )
        values[family] = {name: expand_values(given[name]) for name in names}
    return values


def full_grid(cfg: GridConfig) -> list[StrategySpec | None]:
    """Every strategy of the grid in a fixed order; None for a combination that is not a
    valid spec (such as a MACD whose fast period is not below its slow one)."""
    grid: list[StrategySpec | None] = []
    for family, values in _expanded(cfg).items():
        _, rules = FAMILIES[family]  # type: ignore[index]
        for combination in itertools.product(*values.values()):
            params = dict(zip(values, combination, strict=True))
            indicators, entry, exit_ = rules(**params)
            for stop in cfg.risk_overlay.stop_loss_pct:
                for days in cfg.risk_overlay.max_holding_days:
                    risk = {"stop_loss_pct": stop, "max_holding_days": days}
                    risk = {name: value for name, value in risk.items() if value is not None}
                    label = [f"{name}={value}" for name, value in {**params, **risk}.items()]
                    raw: Json = {
                        "spec_version": 1,
                        "name": " ".join([family, *label]),
                        "direction": "long_only",
                        "indicators": indicators,
                        "entry": entry,
                        "exit": exit_,
                    }
                    grid.append(parse_and_validate(raw | ({"risk": risk} if risk else {})).spec)
    return grid


def _inputs(cfg: GridConfig) -> Json:
    return {
        "builder": _BUILDER_VERSION,
        "seed": cfg.seed,
        "target_size": cfg.target_size,
        "sampling": cfg.sampling,
        "families": _expanded(cfg),
        "risk_overlay": cfg.risk_overlay.model_dump(),
    }


def grid_pool_id(cfg: GridConfig) -> str:
    """The ID of the pool this config gives, whether or not it has been built."""
    return deterministic_id(GRID_POOL, _inputs(cfg))


def generate_grid_pool(cfg: GridConfig, *, artifacts_dir: Path | None = None) -> str:
    """Draw ``target_size`` strategies from the full grid, store them and return the pool's ID.

    Items are stored in grid order; ``item_id`` is the place in the full grid. A complete
    pool is left alone; a missing or damaged one is written again, with the same bytes.
    """
    pool_id = grid_pool_id(cfg)
    folder = pool_dir(pool_id, artifacts_dir)
    if is_complete(folder):
        return pool_id
    grid = full_grid(cfg)
    usable = [place for place, spec in enumerate(grid) if spec is not None]
    if cfg.target_size > len(usable):
        raise PoolError(
            f"target_size is {cfg.target_size:,} but the grid has {len(usable):,} valid "
            "strategies: widen the ranges (docs/CONFIG.md section 7)"
        )
    rng = make_rng(derive_seeds(cfg.seed, ["sampling"])["sampling"])
    drawn = sorted(rng.choice(usable, size=cfg.target_size, replace=False).tolist())
    nothing = ("provider", "model", "prompt_id", "prompt_style", "temperature", "sample_seed",
               "call_id", "created_at")  # fmt: skip
    rows = []
    families: dict[str, int] = {}
    for place in drawn:
        spec = grid[place]
        assert spec is not None
        family = spec.name.split()[0]
        families[family] = families.get(family, 0) + 1
        rows.append(
            {
                "pool_id": pool_id,
                "item_id": f"g{place:06d}",
                "generator": "grid",
                **dict.fromkeys(nothing),
                "valid": True,
                "invalid_reasons": [],
                "spec_json": spec.model_dump_json(exclude_none=True),
                "spec_hash": spec_hash(spec),
                **complexity(spec).model_dump(),
            }
        )
    record = {
        "pool_id": pool_id,
        "generator": "grid",
        "config": _inputs(cfg),
        "full_grid": len(grid),
        "invalid_combinations": len(grid) - len(usable),
        "items": len(rows),
        "valid": len(rows),
        "validity_rate": 1.0,
        "distinct_strategies": len({row["spec_hash"] for row in rows}),
        "items_per_family": families,
    }
    write_pool(folder, rows, record)
    return pool_id
