"""Signal-free data (M1.11: T-Y1 to T-Y7). The source series here are made up."""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from numpy.typing import NDArray
from typer.testing import CliRunner

from alphaillusion.cli import app
from alphaillusion.data import BAR_COLUMNS, BarStore, normalise_bars
from alphaillusion.synth import METHODS, build_synth, make_path, path_dataset
from alphaillusion.synth.build import SynthError

Floats = NDArray[np.float64]
HOLDOUT = date(2024, 12, 1)


def source(n: int = 2000, seed: int = 11, *, volume: bool = True) -> pd.DataFrame:
    """Bars with what the methods must remove: drift, momentum and volatility clusters."""
    rng = np.random.default_rng(seed)
    vol = np.where(np.arange(n) // 100 % 2 == 0, 0.005, 0.02)
    gap = 0.0005 + 0.4 * vol * rng.standard_normal(n)
    body = 0.0005 + vol * rng.standard_normal(n)
    body[1:] += 0.3 * body[:-1]
    close = np.log(5000.0) + np.cumsum(gap + body)
    open_ = close - body
    high = np.maximum(open_, close) + np.abs(vol * rng.standard_normal(n))
    low = np.minimum(open_, close) - np.abs(vol * rng.standard_normal(n))
    return normalise_bars(
        pd.DataFrame(
            {
                "ts": pd.bdate_range("2010-01-04", periods=n, tz="Asia/Kolkata"),
                "open": np.exp(open_),
                "high": np.exp(high),
                "low": np.exp(low),
                "close": np.exp(close),
                "volume": rng.integers(1, 10**6, n) if volume else np.zeros(n, dtype=np.int64),
            }
        )
    )


def log_returns(bars: pd.DataFrame) -> Floats:
    return np.diff(np.log(bars["close"].to_numpy(dtype=np.float64)))


def demeaned(bars: pd.DataFrame) -> Floats:
    r = log_returns(bars)
    return np.asarray(r - r.mean())


def lag1(x: Floats) -> float:
    return float(np.corrcoef(x[1:], x[:-1])[0, 1])


def paths(bars: pd.DataFrame, method: str, n: int) -> list[pd.DataFrame]:
    return [make_path(bars, method, np.random.default_rng(s)) for s in range(n)]  # type: ignore[arg-type]


BARS = source()


def test_shuffle_draws_days_of_the_source_without_drift() -> None:  # T-Y1
    known = np.sort(demeaned(BARS))
    all_paths = [log_returns(p) for p in paths(BARS, "shuffle", 100)]
    for r in all_paths[:20]:
        right = np.clip(np.searchsorted(known, r), 1, len(known) - 1)
        nearest = np.minimum(np.abs(known[right] - r), np.abs(known[right - 1] - r))
        assert nearest.max() < 1e-12
        # With replacement, about 1 - 1/e = 63.2% of the days appear.
        assert len(np.unique(r.round(10))) / len(r) == pytest.approx(0.632, abs=0.04)
    means = np.array([r.mean() for r in all_paths])
    assert abs(means.mean()) < 4 * means.std(ddof=1) / np.sqrt(len(means))


def test_shuffle_does_not_tie_one_window_to_the_next() -> None:  # D49
    # A permutation would give a correlation of -1 between the means of the two halves.
    halves = np.array(
        [[h.mean() for h in np.array_split(log_returns(p), 2)] for p in paths(BARS, "shuffle", 200)]
    )
    assert abs(np.corrcoef(halves.T)[0, 1]) < 4 / np.sqrt(len(halves))


def test_shuffle_moves_whole_days() -> None:
    # Bar shape relative to the open, with the day's volume, is one unit.
    path = make_path(BARS, "shuffle", np.random.default_rng(1))

    def shapes(bars: pd.DataFrame) -> set[tuple[float, ...]]:
        p = bars[["high", "low", "close"]].div(bars["open"], axis=0).iloc[1:].round(9)
        return set(zip(bars["volume"].iloc[1:], *(p[c] for c in p), strict=True))

    assert shapes(path) < shapes(BARS)


@pytest.mark.parametrize("method", METHODS)
def test_every_bar_is_consistent(method: str) -> None:  # T-Y2
    for bars in paths(BARS, method, 5):
        top = bars[["open", "close"]].max(axis=1)
        bottom = bars[["open", "close"]].min(axis=1)
        assert (bars["high"] >= top).all()
        assert (bars["low"] <= bottom).all()
        assert (bars["low"] > 0).all()


@pytest.mark.parametrize("method", METHODS)
def test_same_seed_same_path(method: str) -> None:  # T-Y3
    first, again, other = (
        make_path(BARS, method, np.random.default_rng(s))  # type: ignore[arg-type]
        for s in (5, 5, 6)
    )
    pd.testing.assert_frame_equal(first, again)
    assert not np.allclose(first["close"], other["close"])


@pytest.mark.parametrize("method", METHODS)
def test_no_serial_correlation(method: str) -> None:  # T-Y4, T-Y7
    assert lag1(log_returns(BARS)) > 0.1  # the source has some
    values = np.array([lag1(log_returns(p)) for p in paths(BARS, method, 100)])
    error = values.std(ddof=1) / np.sqrt(len(values))
    assert abs(values.mean()) < 4 * error + 1 / len(BARS)  # a finite sample is off by -1/n


@pytest.mark.parametrize("method", METHODS)
def test_dates_and_columns_match_the_source(method: str) -> None:  # T-Y5
    path = make_path(BARS, method, np.random.default_rng(2))  # type: ignore[arg-type]
    assert tuple(path.columns) == BAR_COLUMNS
    pd.testing.assert_series_equal(path["ts"], BARS["ts"])
    pd.testing.assert_frame_equal(path.iloc[:1], BARS.iloc[:1])  # the starting bar
    assert path.dtypes.equals(BARS.dtypes)


def test_sign_flip_keeps_absolute_returns_in_order() -> None:  # T-Y6, T-Y7
    expected = np.abs(demeaned(BARS))
    all_paths = paths(BARS, "sign_flip", 100)
    for path in all_paths[:20]:
        size = np.abs(log_returns(path))
        np.testing.assert_allclose(size, expected, atol=1e-12)
        assert lag1(size) == pytest.approx(lag1(expected), abs=1e-9)
    assert lag1(expected) > 0.1  # volatility clusters survive
    means = np.array([log_returns(p).mean() for p in all_paths])
    assert abs(means.mean()) < 4 * means.std(ddof=1) / np.sqrt(len(means))


def test_mirrored_day_by_hand() -> None:
    # Closes 100, 110, 110: log moves ln 1.1 and 0, mean m = ln(1.1) / 2 = ln sqrt(1.1).
    # Day 2 opens at 100 and runs to 110, high 120, low 80. Demeaned gap -m, body ln 1.1.
    # Mirrored: gap +m, body -ln 1.1, high and low move ln(100/80) up and ln(120/100) down.
    bars = normalise_bars(
        pd.DataFrame(
            {
                "ts": pd.bdate_range("2020-01-01", periods=3, tz="Asia/Kolkata"),
                "open": [100.0, 100.0, 110.0],
                "high": [100.0, 120.0, 110.0],
                "low": [100.0, 80.0, 110.0],
                "close": [100.0, 110.0, 110.0],
                "volume": [1, 2, 3],
            }
        )
    )
    root = 1.1**0.5
    kept = [100 / root, 120 / root, 80 / root, 110 / root]
    mirrored = [100 * root, 125 * root, 100 * root / 1.2, 100 * root / 1.1]
    seen = set()
    for seed in range(20):
        path = make_path(bars, "sign_flip", np.random.default_rng(seed))
        day = path[["open", "high", "low", "close"]].iloc[1].to_numpy(dtype=np.float64)
        flipped = bool(day[0] > 100)
        np.testing.assert_allclose(day, mirrored if flipped else kept, rtol=1e-12)
        seen.add(flipped)
        assert path["volume"].tolist() == [1, 2, 3]
    assert seen == {True, False}


def test_gaussian_matches_volatility_and_has_normal_tails() -> None:
    r = np.concatenate([log_returns(p) for p in paths(BARS, "gaussian", 50)])
    assert r.std() == pytest.approx(log_returns(BARS).std(ddof=1), rel=0.01)
    assert abs(r.mean()) < 4 * r.std() / np.sqrt(len(r))
    z = (r - r.mean()) / r.std()
    assert np.mean(z**4) == pytest.approx(3.0, abs=0.1)  # normal; the source's is above 4
    assert np.mean(((demeaned(BARS)) / demeaned(BARS).std()) ** 4) > 4


def test_inconsistent_source_is_refused() -> None:
    bad = BARS.copy()
    bad.loc[7, "high"] = bad.loc[7, "low"] * 0.99
    with pytest.raises(ValueError, match="1 bar"):
        make_path(bad, "shuffle", np.random.default_rng(1))


# ---------------------------------------------------------------------- build_synth


@pytest.fixture
def store(tmp_path: Path) -> BarStore:
    store = BarStore(tmp_path, HOLDOUT)
    store.write_dev_bars("NIFTY 50", "day", BARS)
    store.write_dev_bars("NIFTY BANK", "day", BARS)
    return store


def snapshot(root: Path) -> dict[str, bytes]:
    return {
        str(p.relative_to(root)): p.read_bytes()
        for p in sorted((root / "synth").rglob("*"))
        if p.is_file()
    }


@pytest.mark.parametrize("method", METHODS)
def test_build_writes_loadable_paths(store: BarStore, method: str) -> None:
    synth_id = build_synth(method, "NIFTY 50", 3, 7, store=store)  # type: ignore[arg-type]
    assert synth_id.startswith(f"{method}-")
    frames = [
        store.load_bars("NIFTY 50", dataset=path_dataset(synth_id, path)) for path in range(3)
    ]
    for bars in frames:
        pd.testing.assert_series_equal(bars["ts"], BARS["ts"])
    assert not np.allclose(frames[0]["close"], frames[1]["close"])
    info = json.loads((store.artifacts_dir / "synth" / synth_id / "synth.json").read_text("utf-8"))
    assert (info["method"], info["source_symbol"], info["n_paths"], info["seed"]) == (
        method, "NIFTY 50", 3, 7,
    )  # fmt: skip
    assert len(info["files"]) == 3


def test_build_is_deterministic_and_repairs_damage(store: BarStore) -> None:
    synth_id = build_synth("shuffle", "NIFTY 50", 2, 7, store=store)
    before = snapshot(store.artifacts_dir)
    assert build_synth("shuffle", "NIFTY 50", 2, 7, store=store) == synth_id
    assert snapshot(store.artifacts_dir) == before
    dataset = path_dataset(synth_id, 1).removeprefix("synth:")
    store.synth_path(dataset, "NIFTY 50").write_bytes(b"damaged")
    build_synth("shuffle", "NIFTY 50", 2, 7, store=store)
    assert snapshot(store.artifacts_dir) == before


def test_instruments_methods_and_seeds_get_their_own_paths(store: BarStore) -> None:
    ids = [
        build_synth("shuffle", "NIFTY 50", 1, 7, store=store),
        build_synth("shuffle", "NIFTY BANK", 1, 7, store=store),
        build_synth("shuffle", "NIFTY 50", 1, 8, store=store),
        build_synth("sign_flip", "NIFTY 50", 1, 7, store=store),
    ]
    assert len(set(ids)) == 4
    symbols = ["NIFTY 50", "NIFTY BANK", "NIFTY 50", "NIFTY 50"]
    closes = [
        store.load_bars(s, dataset=path_dataset(i, 0))["close"].to_numpy()
        for i, s in zip(ids, symbols, strict=True)
    ]
    for i in range(4):
        for j in range(i):
            assert not np.allclose(closes[i], closes[j])  # although the sources are equal


def test_more_paths_keep_the_earlier_ones(store: BarStore) -> None:
    few, many = (build_synth("shuffle", "NIFTY 50", n, 7, store=store) for n in (2, 4))
    for path in range(2):
        pd.testing.assert_frame_equal(
            store.load_bars("NIFTY 50", dataset=path_dataset(few, path)),
            store.load_bars("NIFTY 50", dataset=path_dataset(many, path)),
        )


def test_a_changed_source_gives_a_new_id(store: BarStore) -> None:
    first = build_synth("shuffle", "NIFTY 50", 1, 7, store=store)
    store.write_dev_bars("NIFTY 50", "day", source(seed=12))
    assert build_synth("shuffle", "NIFTY 50", 1, 7, store=store) != first


def test_bad_requests_are_refused(store: BarStore) -> None:
    with pytest.raises(SynthError, match="n_paths"):
        build_synth("shuffle", "NIFTY 50", 0, 7, store=store)
    with pytest.raises(SynthError, match="method"):
        build_synth("other", "NIFTY 50", 1, 7, store=store)  # type: ignore[arg-type]
    with pytest.raises(FileNotFoundError):
        build_synth("shuffle", "ABSENT", 1, 7, store=store)


def test_command_builds_every_method_and_instrument(
    store: BarStore, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("ALPHA_ARTIFACTS_DIR", str(store.artifacts_dir))
    config = tmp_path / "small.yaml"
    config.write_text("synth: { n_paths: 2 }\n", encoding="utf-8")
    result = CliRunner().invoke(app, ["synth", "build", "--config", str(config)])
    assert result.exit_code == 0, result.output
    assert len(result.output.splitlines()) == len(METHODS) * 2
    assert len(list((store.artifacts_dir / "synth").glob("*/synth.json"))) == len(METHODS) * 2


def test_command_refuses_prices_with_a_break(
    store: BarStore, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("ALPHA_ARTIFACTS_DIR", str(store.artifacts_dir))
    config = tmp_path / "broken.yaml"
    config.write_text("synth: { instruments: [CGPOWER] }\n", encoding="utf-8")
    result = CliRunner().invoke(app, ["synth", "build", "--config", str(config)])
    assert result.exit_code == 1
    assert "CGPOWER" in result.output
