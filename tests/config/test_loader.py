"""Config loading, `extends` merging and validation (M0.2)."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import pytest

from alphaillusion.config import Config, ConfigError, load_config, load_raw
from alphaillusion.config.loader import deep_merge

REPO_ROOT = Path(__file__).resolve().parents[2]
CONFIGS = REPO_ROOT / "configs"
EXAMPLE_CONFIGS = sorted(CONFIGS.glob("*.yaml")) + sorted((CONFIGS / "experiments").glob("*.yaml"))


def write(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


# ------------------------------------------------------------ the committed configs


def test_example_config_set_is_complete() -> None:
    # The file list in docs/CONFIG.md section 2.
    names = {p.relative_to(CONFIGS).as_posix() for p in EXAMPLE_CONFIGS}
    assert names == {
        "base.yaml",
        "costs.yaml",
        "grid.yaml",
        "llm.yaml",
        "experiments/e1_signal_free.yaml",
        "experiments/e2_indian_data.yaml",
        "experiments/e3_grid_vs_llm.yaml",
        "experiments/e4_model_prompt_temp.yaml",
        "experiments/e5_detector.yaml",
        "experiments/robustness.yaml",
        "experiments/holdout_final.yaml",
    }


@pytest.mark.parametrize("path", EXAMPLE_CONFIGS, ids=lambda p: p.name)
def test_loads_every_example_config(path: Path) -> None:
    assert isinstance(load_config(path), Config)


def test_base_yaml_equals_model_defaults() -> None:
    # base.yaml states every default explicitly; the two must not drift apart.
    assert load_config(CONFIGS / "base.yaml").model_dump() == Config().model_dump()


def test_base_yaml_states_every_key() -> None:
    def keys(d: dict[str, object], prefix: str = "") -> set[str]:
        out: set[str] = set()
        for k, v in d.items():
            # Era names and per-interval limits are data, not config keys.
            if isinstance(v, dict) and prefix + k not in {"splits.eras"}:
                out |= keys(v, f"{prefix}{k}.")
            else:
                out.add(prefix + k)
        return out

    defaults = Config().model_dump(by_alias=True, exclude={"experiment", "seed", "pools"})
    defaults = {k: v for k, v in defaults.items() if v is not None}
    assert keys(load_raw(CONFIGS / "base.yaml")) == keys(defaults)


def test_experiment_config_merges_base_and_costs() -> None:
    cfg = load_config(CONFIGS / "experiments" / "e3_grid_vs_llm.yaml")
    assert cfg.experiment == "e3_grid_vs_llm"
    assert cfg.seed == 20261209
    assert cfg.pools == {"grid": "grid-main", "llm": "llm-pilot"}
    assert cfg.costs is not None
    assert set(cfg.costs.profiles) == {"none", "realistic", "low", "high"}
    assert cfg.splits.holdout_start == date(2024, 12, 1)
    assert not cfg.is_holdout


def test_only_the_holdout_config_is_the_holdout_experiment() -> None:
    flagged = [p.name for p in EXAMPLE_CONFIGS if load_config(p).is_holdout]
    assert flagged == ["holdout_final.yaml"]


# ------------------------------------------------------------------- unknown keys


def test_unknown_top_level_key_is_rejected(tmp_path: Path) -> None:
    path = write(tmp_path / "c.yaml", "not_a_section: 1\n")
    with pytest.raises(ConfigError, match="not_a_section"):
        load_config(path)


def test_unknown_nested_key_is_rejected(tmp_path: Path) -> None:
    path = write(tmp_path / "c.yaml", "backtest:\n  fil: next_open\n")
    with pytest.raises(ConfigError, match="fil"):
        load_config(path)


def test_duplicate_key_is_rejected(tmp_path: Path) -> None:
    path = write(tmp_path / "c.yaml", "synth:\n  seed: 1\n  seed: 2\n")
    with pytest.raises(ConfigError, match="duplicate key 'seed'"):
        load_config(path)


# ------------------------------------------------------------------ holdout rules

ERAS_OVERLAPPING = """
splits:
  holdout_start: 2024-12-01
  eras:
    E-A: { is: [2010-01-01, 2015-12-31], oos: [2016-01-01, 2017-12-31] }
    E-B: { is: [2014-01-01, 2019-12-31], oos: [2020-01-01, 2021-12-31] }
    E-C: { is: [2017-01-01, 2022-12-31], oos: [2023-01-01, 2024-12-01] }
    E-H: { is: [2019-01-01, 2024-11-30], oos: [2024-12-01, 2026-11-30] }
"""


def test_dev_era_overlapping_holdout_is_rejected(tmp_path: Path) -> None:
    # E-C's OOS window ends on holdout_start itself: one day of overlap is enough.
    path = write(tmp_path / "c.yaml", ERAS_OVERLAPPING)
    with pytest.raises(ConfigError, match=r"development era 'E-C'.*overlap the holdout"):
        load_config(path)


def test_dev_era_ending_the_day_before_holdout_is_accepted(tmp_path: Path) -> None:
    path = write(
        tmp_path / "c.yaml",
        ERAS_OVERLAPPING.replace("2023-01-01, 2024-12-01", "2023-01-01, 2024-11-30"),
    )
    assert load_config(path).splits.eras["E-C"].oos[1] == date(2024, 11, 30)


def test_moving_holdout_start_earlier_rejects_existing_dev_era(tmp_path: Path) -> None:
    path = write(tmp_path / "c.yaml", "splits:\n  holdout_start: 2024-06-01\n")
    with pytest.raises(ConfigError, match="development era 'E-C'"):
        load_config(path)


def test_holdout_era_cannot_be_a_dev_era(tmp_path: Path) -> None:
    # T-R4: development configs cannot reference era E-H.
    path = write(tmp_path / "c.yaml", "splits:\n  dev_eras: [E-A, E-B, E-C, E-H]\n")
    with pytest.raises(ConfigError, match="holdout era 'E-H' must not appear"):
        load_config(path)


def test_undefined_era_is_rejected(tmp_path: Path) -> None:
    path = write(tmp_path / "c.yaml", "splits:\n  dev_eras: [E-A, E-Z]\n")
    with pytest.raises(ConfigError, match="'E-Z' is not defined"):
        load_config(path)


def test_era_with_oos_before_is_end_is_rejected(tmp_path: Path) -> None:
    era = "{ is: [2010-01-01, 2015-12-31], oos: [2015-12-31, 2017-12-31] }"
    text = f"splits:\n  eras:\n    E-A: {era}\n"
    with pytest.raises(ConfigError, match="must start after"):
        load_config(write(tmp_path / "c.yaml", text))


# ------------------------------------------------------------------------ extends


def test_deep_merge_merges_mappings_and_replaces_lists() -> None:
    base = {"a": {"x": 1, "y": [1, 2]}, "b": 1}
    override = {"a": {"y": [3], "z": 2}, "c": 3}
    assert deep_merge(base, override) == {"a": {"x": 1, "y": [3], "z": 2}, "b": 1, "c": 3}
    assert base == {"a": {"x": 1, "y": [1, 2]}, "b": 1}


def test_extends_order_later_file_wins_and_own_keys_win_last(tmp_path: Path) -> None:
    root = tmp_path / "configs"
    write(root / "a.yaml", "synth: { seed: 1, n_paths: 3 }\nselection: { min_is_trades: 4 }\n")
    write(root / "b.yaml", "synth: { seed: 2 }\n")
    path = write(
        root / "experiments" / "x.yaml",
        "extends: [a.yaml, b.yaml]\nsynth: { methods: [shuffle] }\n",
    )
    cfg = load_config(path)
    assert cfg.synth.seed == 2  # b overrides a
    assert cfg.synth.n_paths == 3  # from a, untouched by b
    assert cfg.synth.methods == ["shuffle"]  # own key; the list is replaced whole
    assert cfg.selection.min_is_trades == 4
    assert cfg.selection.bootstrap_draws == 1000  # model default


def test_extends_may_be_nested_and_a_single_name(tmp_path: Path) -> None:
    root = tmp_path / "configs"
    write(root / "a.yaml", "synth: { seed: 1 }\n")
    write(root / "b.yaml", "extends: a.yaml\nsynth: { n_paths: 5 }\n")
    cfg = load_config(write(root / "c.yaml", "extends: [b.yaml]\n"))
    assert (cfg.synth.seed, cfg.synth.n_paths) == (1, 5)


def test_extends_cycle_is_rejected(tmp_path: Path) -> None:
    root = tmp_path / "configs"
    write(root / "a.yaml", "extends: [b.yaml]\n")
    write(root / "b.yaml", "extends: [a.yaml]\n")
    with pytest.raises(ConfigError, match="circular `extends`"):
        load_config(root / "a.yaml")


def test_missing_extended_file_is_rejected(tmp_path: Path) -> None:
    path = write(tmp_path / "configs" / "a.yaml", "extends: [nope.yaml]\n")
    with pytest.raises(ConfigError, match="cannot read config file"):
        load_config(path)


def test_missing_file_and_bad_yaml_raise_config_error(tmp_path: Path) -> None:
    with pytest.raises(ConfigError, match="cannot read"):
        load_config(tmp_path / "absent.yaml")
    with pytest.raises(ConfigError, match="invalid YAML"):
        load_config(write(tmp_path / "bad.yaml", "a: [1, 2\n"))
    with pytest.raises(ConfigError, match="top level must be a mapping"):
        load_config(write(tmp_path / "list.yaml", "- 1\n- 2\n"))


# ----------------------------------------------------------------- cross-section


def test_experiment_without_seed_is_rejected(tmp_path: Path) -> None:
    path = write(tmp_path / "c.yaml", "experiment: e1_signal_free\n")
    with pytest.raises(ConfigError, match="must set `seed`"):
        load_config(path)


def test_cost_profile_missing_from_costs_is_rejected(tmp_path: Path) -> None:
    root = tmp_path / "configs"
    write(root / "costs.yaml", (CONFIGS / "costs.yaml").read_text(encoding="utf-8"))
    path = write(
        root / "c.yaml",
        "extends: [costs.yaml]\nbacktest: { cost_profiles: [realistic, extreme] }\n",
    )
    with pytest.raises(ConfigError, match="'extreme'"):
        load_config(path)


def test_detector_split_naming_undefined_era_is_rejected(tmp_path: Path) -> None:
    path = write(tmp_path / "c.yaml", "detector: { splits: { time: { test: [E-X] } } }\n")
    with pytest.raises(ConfigError, match="undefined era 'E-X'"):
        load_config(path)


def test_stocks_file_default_follows_freeze_date(tmp_path: Path) -> None:
    path = write(tmp_path / "c.yaml", "data: { freeze_date: 2026-10-30 }\n")
    assert load_config(path).data.universe.stocks_file == "configs/universe/nifty100_2026-10-30.csv"
