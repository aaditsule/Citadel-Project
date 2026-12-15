"""Best-of-N curve and cluster bootstrap (M3.7: T-M11, T-M13, T-M14).

Every expected value here is a hand calculation on a pool small enough to reason
about, or a sampling-error bound stated beside the test. Rules under test: D21, D29
and D42.
"""

from __future__ import annotations

import math

import numpy as np
import pandas as pd
import pytest

from alphaillusion.metrics import (
    BootstrapResult,
    best_of_n_curve,
    best_of_n_winners,
    cluster_bootstrap,
)


def _pool(
    is_sharpe: list[float] | np.ndarray,
    *,
    oos_sharpe: list[float] | np.ndarray | None = None,
    eligible: list[bool] | np.ndarray | None = None,
) -> pd.DataFrame:
    """A trial log with only the columns the curve reads. Unless given, OOS Sharpe
    is minus IS Sharpe and the excess columns are simple multiples, so each column
    of the output can be told apart."""
    is_values = np.asarray(is_sharpe, dtype=float)
    oos = -is_values if oos_sharpe is None else np.asarray(oos_sharpe, dtype=float)
    return pd.DataFrame(
        {
            "is_sharpe": is_values,
            "oos_sharpe": oos,
            "is_excess_sharpe": is_values / 2,
            "oos_excess_sharpe": oos / 2,
            "eligible": np.ones(is_values.size, dtype=bool) if eligible is None else eligible,
        }
    )


# ---------------------------------------------------------------- hand calculation


def test_whole_pool_subset_always_picks_the_best_eligible_trial() -> None:
    # N equals the pool size, so every subset is the whole pool and the winner is
    # row 2 (IS Sharpe 3.0). Row 3 has a higher IS Sharpe but is not eligible.
    trials = _pool([1.0, 2.0, 3.0, 9.0], eligible=[True, True, True, False])
    winners = best_of_n_winners(trials, [4], draws=25, seed=1, max_n_fraction=1.0)
    assert winners["winner"].tolist() == [2] * 25
    curve = best_of_n_curve(trials, [4], draws=25, seed=1, max_n_fraction=1.0)
    row = curve.iloc[0]
    assert row["n"] == 4
    assert row["draws"] == 25
    assert row["n_no_winner"] == 0
    for stat in ("median", "p05", "p95"):
        assert row[f"is_sharpe_{stat}"] == 3.0
        assert row[f"oos_sharpe_{stat}"] == -3.0
        assert row[f"is_excess_sharpe_{stat}"] == 1.5
        assert row[f"oos_excess_sharpe_{stat}"] == -1.5


def test_pairs_from_three_trials_pick_each_winner_at_the_exact_rate() -> None:
    # Three trials with IS Sharpe 1, 2, 3. The three pairs {1,2}, {1,3}, {2,3} are
    # equally likely and their winners are 2, 3, 3: row 1 wins one third of the
    # time, row 2 two thirds, row 0 never. With 6,000 draws the standard error of
    # a share of 1/3 is sqrt((1/3)(2/3)/6000) = 0.0061; the check allows four.
    winners = best_of_n_winners(_pool([1.0, 2.0, 3.0]), [2], draws=6000, seed=3, max_n_fraction=1.0)
    share = winners["winner"].value_counts(normalize=True)
    assert 0 not in share.index
    assert share[1] == pytest.approx(1 / 3, abs=4 * 0.0061)
    assert share[2] == pytest.approx(2 / 3, abs=4 * 0.0061)


def test_ties_go_to_the_earlier_row() -> None:
    trials = _pool([2.0, 5.0, 5.0, 1.0])
    winners = best_of_n_winners(trials, [4], draws=10, seed=0, max_n_fraction=1.0)
    assert winners["winner"].tolist() == [1] * 10


def test_quantiles_of_a_known_winner_distribution() -> None:
    # N = 1 from the pool 0, 1, ..., 9 with max_n_fraction 1: over many draws the
    # winner is uniform on the ten values, so the median is near 4.5, the 5th
    # percentile near 0 and the 95th near 9. Exact check instead: the reported
    # figures equal numpy's quantiles of the winners actually drawn.
    trials = _pool(np.arange(10.0))
    winners = best_of_n_winners(trials, [1], draws=400, seed=5, max_n_fraction=1.0)
    drawn = trials["is_sharpe"].to_numpy()[winners["winner"].to_numpy()]
    row = best_of_n_curve(trials, [1], draws=400, seed=5, max_n_fraction=1.0).iloc[0]
    assert row["is_sharpe_median"] == np.median(drawn)
    assert row["is_sharpe_p05"] == np.quantile(drawn, 0.05)
    assert row["is_sharpe_p95"] == np.quantile(drawn, 0.95)
    assert row["oos_sharpe_median"] == np.median(-drawn)


# ------------------------------------------------------------------------- T-M11


def test_tm11_n_equal_one_gives_the_pool_median() -> None:
    # At N = 1 the winner is one eligible trial drawn uniformly, so the curve's
    # median estimates the median of the eligible pool. The pool is 0, 1, ..., 999
    # (median 499.5). The sample median of B uniform draws has standard error
    # 0.5 / sqrt(B) in rank terms: 0.5 / sqrt(4000) = 0.0079, or 7.9 of 1,000
    # ranks. The check allows four standard errors.
    values = np.random.default_rng(11).permutation(1000).astype(float)
    row = best_of_n_curve(_pool(values), [1], draws=4000, seed=2, max_n_fraction=1.0).iloc[0]
    assert row["is_sharpe_median"] == pytest.approx(499.5, abs=4 * 7.9)
    assert row["oos_sharpe_median"] == pytest.approx(-499.5, abs=4 * 7.9)


def test_tm11_n_equal_one_ignores_ineligible_trials_in_the_median() -> None:
    # Eligible trials are 0..499 (median 249.5); the ineligible ones all have a
    # far higher IS Sharpe and must not move the median. Half the draws find no
    # eligible trial; they are left out and counted (D42). Standard error of the
    # count: sqrt(4000 * 0.25) = 31.6. About 2,000 draws remain, so the median's
    # standard error is 0.5 / sqrt(2000) = 0.0112 of 500 ranks = 5.6.
    values = np.concatenate([np.arange(500.0), np.full(500, 1e6)])
    eligible = np.concatenate([np.ones(500, dtype=bool), np.zeros(500, dtype=bool)])
    row = best_of_n_curve(
        _pool(values, eligible=eligible), [1], draws=4000, seed=4, max_n_fraction=1.0
    ).iloc[0]
    assert row["n_no_winner"] == pytest.approx(2000, abs=4 * 31.6)
    assert row["is_sharpe_median"] == pytest.approx(249.5, abs=4 * 5.6)
    assert row["is_sharpe_p95"] <= 499.0


def test_tm11_is_sharpe_is_non_decreasing_in_n() -> None:
    values = np.random.default_rng(8).normal(size=3000)
    grid = [1, 2, 5, 10, 20, 50, 100, 200]
    curve = best_of_n_curve(_pool(values), grid, draws=300, seed=6)
    assert curve["n"].tolist() == grid
    for stat in ("median", "p05", "p95"):
        assert (np.diff(curve[f"is_sharpe_{stat}"].to_numpy()) >= 0).all()
    # The largest subset holds 200 of 3,000 trials: its median winner is far above
    # the pool median, which is what the curve exists to show.
    assert curve["is_sharpe_median"].iloc[-1] > curve["is_sharpe_median"].iloc[0] + 1.0


def test_tm11_each_draw_is_nested_so_the_winner_never_gets_worse() -> None:
    values = np.random.default_rng(9).normal(size=500)
    winners = best_of_n_winners(_pool(values), [1, 5, 25, 50], draws=200, seed=7)
    wide = winners.pivot(index="draw", columns="n", values="winner")
    is_sharpe = values[wide.to_numpy()]
    assert (np.diff(is_sharpe, axis=1) >= 0).all()


def test_tm11_ineligible_trials_are_never_selected() -> None:
    rng = np.random.default_rng(10)
    values = rng.normal(size=800)
    eligible = rng.random(800) < 0.4
    values[~eligible] += 5.0  # the ineligible trials look best in sample
    winners = best_of_n_winners(
        _pool(values, eligible=eligible), [1, 2, 5, 10, 20, 50, 80], draws=300, seed=12
    )
    chosen = winners.loc[winners["winner"] >= 0, "winner"].to_numpy()
    assert chosen.size > 0
    assert eligible[chosen].all()
    # A draw with no eligible trial has no winner, marked -1; it happens at N = 1
    # with probability 0.6 and essentially never at N = 80.
    assert (winners.loc[winners["n"] == 1, "winner"] == -1).any()
    assert (winners.loc[winners["n"] == 80, "winner"] >= 0).all()


def test_tm11_ineligible_trials_count_toward_n() -> None:
    # D21: an ineligible trial still takes a place in the subset. One eligible
    # trial among ten, N = 5: it is in the subset with probability 5/10, so about
    # half the draws have no winner. Standard error of the share over 4,000 draws:
    # sqrt(0.25 / 4000) = 0.0079.
    eligible = [True] + [False] * 9
    winners = best_of_n_winners(
        _pool(np.arange(10.0), eligible=eligible), [5], draws=4000, seed=13, max_n_fraction=1.0
    )
    assert (winners["winner"] == -1).mean() == pytest.approx(0.5, abs=4 * 0.0079)
    assert set(winners["winner"]) == {-1, 0}


def test_pool_with_no_eligible_trial_gives_nan_and_counts_every_draw() -> None:
    trials = _pool([1.0, 2.0, 3.0], eligible=[False, False, False])
    row = best_of_n_curve(trials, [2], draws=20, seed=0, max_n_fraction=1.0).iloc[0]
    assert row["n_no_winner"] == 20
    assert math.isnan(row["is_sharpe_median"])
    assert math.isnan(row["oos_sharpe_p95"])


# -------------------------------------------------------- D42: undefined OOS Sharpe


def test_winner_with_undefined_oos_sharpe_counts_as_zero() -> None:
    # The only possible winner never trades out of sample, so its OOS Sharpe and
    # OOS excess Sharpe are undefined. D42: it enters the median as 0 and is counted.
    trials = _pool([1.0, 2.0, 3.0], oos_sharpe=[0.4, 0.5, math.nan])
    row = best_of_n_curve(trials, [3], draws=15, seed=0, max_n_fraction=1.0).iloc[0]
    assert row["n_flat_oos"] == 15
    assert row["oos_sharpe_median"] == 0.0
    assert row["oos_excess_sharpe_median"] == 0.0
    assert row["is_sharpe_median"] == 3.0


def test_undefined_oos_sharpe_of_a_trial_that_does_not_win_changes_nothing() -> None:
    trials = _pool([1.0, 2.0, 3.0], oos_sharpe=[math.nan, 0.5, 0.7])
    row = best_of_n_curve(trials, [3], draws=15, seed=0, max_n_fraction=1.0).iloc[0]
    assert row["n_flat_oos"] == 0
    assert row["oos_sharpe_median"] == 0.7


# ------------------------------------------------------------------------- T-M13


@pytest.mark.parametrize(
    ("pool_size", "fraction", "expected"),
    [
        (100, 0.1, [1, 2, 5, 10]),  # 0.1 * 100 = 10: N = 10 is kept, 20 is not
        (99, 0.1, [1, 2, 5]),  # 9.9
        (30, 0.1, [1, 2]),  # 0.1 * 30 is 3.0000000000000004 in floating point
        (70, 0.1, [1, 2, 5]),  # 7
        (9, 0.1, []),  # 0.9: not even N = 1
        (10, 0.1, [1]),
        (40, 0.5, [1, 2, 5, 10, 20]),
        (40, 1.0, [1, 2, 5, 10, 20]),  # 50 exceeds the pool itself
    ],
)
def test_tm13_no_n_above_the_cap(pool_size: int, fraction: float, expected: list[int]) -> None:
    trials = _pool(np.arange(float(pool_size)))
    grid = [1, 2, 5, 10, 20, 50, 100]
    curve = best_of_n_curve(trials, grid, draws=5, seed=0, max_n_fraction=fraction)
    assert curve["n"].tolist() == expected
    winners = best_of_n_winners(trials, grid, draws=5, seed=0, max_n_fraction=fraction)
    assert sorted(set(winners["n"])) == expected


def test_tm13_cap_counts_ineligible_trials_in_the_pool() -> None:
    # The cap is a tenth of the pool being drawn from, eligible or not (D21, D29).
    eligible = np.arange(200) < 20
    curve = best_of_n_curve(
        _pool(np.arange(200.0), eligible=eligible), [1, 2, 5, 10, 20, 50], draws=5, seed=0
    )
    assert curve["n"].tolist() == [1, 2, 5, 10, 20]


def test_tm13_empty_curve_keeps_its_columns() -> None:
    curve = best_of_n_curve(_pool([1.0, 2.0]), [1, 2], draws=5, seed=0)
    assert len(curve) == 0
    assert "is_sharpe_median" in curve.columns
    assert "oos_excess_sharpe_p95" in curve.columns


# ------------------------------------------------------------- curve: determinism


def test_same_seed_same_curve_and_different_seed_different_curve() -> None:
    trials = _pool(np.random.default_rng(1).normal(size=400))
    a = best_of_n_curve(trials, [1, 5, 20], draws=50, seed=21)
    b = best_of_n_curve(trials, [1, 5, 20], draws=50, seed=21)
    c = best_of_n_curve(trials, [1, 5, 20], draws=50, seed=22)
    pd.testing.assert_frame_equal(a, b)
    assert not a.equals(c)


def test_a_point_does_not_depend_on_the_rest_of_the_grid() -> None:
    trials = _pool(np.random.default_rng(2).normal(size=400))
    full = best_of_n_curve(trials, [1, 5, 20, 40], draws=50, seed=3)
    alone = best_of_n_curve(trials, [5], draws=50, seed=3)
    pd.testing.assert_frame_equal(
        full.loc[full["n"] == 5].reset_index(drop=True), alone.reset_index(drop=True)
    )


def test_index_labels_of_the_trial_log_do_not_matter() -> None:
    trials = _pool(np.random.default_rng(3).normal(size=100))
    relabelled = trials.set_axis([f"t{i}" for i in range(100)], axis=0)
    pd.testing.assert_frame_equal(
        best_of_n_curve(trials, [1, 5, 10], draws=30, seed=1),
        best_of_n_curve(relabelled, [1, 5, 10], draws=30, seed=1),
    )


# --------------------------------------------------------------- curve: bad input


def test_missing_column_is_named() -> None:
    with pytest.raises(ValueError, match="oos_sharpe"):
        best_of_n_curve(_pool([1.0, 2.0]).drop(columns="oos_sharpe"), [1], draws=5, seed=0)


def test_eligible_trial_without_an_is_sharpe_is_refused() -> None:
    with pytest.raises(ValueError, match="is_sharpe"):
        best_of_n_curve(_pool([1.0, math.nan, 2.0]), [1], draws=5, seed=0, max_n_fraction=1.0)


def test_ineligible_trial_without_an_is_sharpe_is_allowed() -> None:
    trials = _pool([1.0, math.nan, 2.0], eligible=[True, False, True])
    row = best_of_n_curve(trials, [3], draws=5, seed=0, max_n_fraction=1.0).iloc[0]
    assert row["is_sharpe_median"] == 2.0


@pytest.mark.parametrize("grid", [[0, 1], [2, 1], [1, 1], [-3]])
def test_grid_must_be_positive_and_increasing(grid: list[int]) -> None:
    with pytest.raises(ValueError, match="n_grid"):
        best_of_n_curve(_pool(np.arange(50.0)), grid, draws=5, seed=0)


@pytest.mark.parametrize("fraction", [0.0, -0.1, 1.5, math.nan])
def test_fraction_must_lie_in_zero_one(fraction: float) -> None:
    with pytest.raises(ValueError, match="max_n_fraction"):
        best_of_n_curve(_pool(np.arange(50.0)), [1], draws=5, seed=0, max_n_fraction=fraction)


def test_draws_must_be_positive() -> None:
    with pytest.raises(ValueError, match="draws"):
        best_of_n_curve(_pool(np.arange(50.0)), [1], draws=0, seed=0)


def test_eligible_column_must_be_boolean() -> None:
    trials = _pool([1.0, 2.0])
    trials["eligible"] = [1.0, 0.0]
    with pytest.raises(ValueError, match="eligible"):
        best_of_n_curve(trials, [1], draws=5, seed=0, max_n_fraction=1.0)


# ------------------------------------------------------------------------- T-M14


def _clustered() -> pd.DataFrame:
    """Six clusters of unequal size, rows interleaved, keyed by two columns."""
    rows = []
    sizes = {
        ("A", "E1"): 3,
        ("A", "E2"): 1,
        ("B", "E1"): 4,
        ("B", "E2"): 2,
        ("C", "E1"): 5,
        ("C", "E2"): 2,
    }
    for (instrument, era), size in sizes.items():
        for k in range(size):
            rows.append({"instrument": instrument, "era": era, "k": k})
    frame = pd.DataFrame(rows)
    frame["value"] = np.arange(len(frame), dtype=float)
    order = np.random.default_rng(0).permutation(len(frame))
    return frame.iloc[order].reset_index(drop=True)


class _Recorder:
    """A statistic that keeps every frame it is handed."""

    def __init__(self) -> None:
        self.frames: list[pd.DataFrame] = []

    def __call__(self, frame: pd.DataFrame) -> float:
        self.frames.append(frame.copy())
        return float(frame["value"].mean())


def test_tm14_every_draw_is_made_of_whole_clusters() -> None:
    data = _clustered()
    sizes = data.groupby(["instrument", "era"]).size()
    recorder = _Recorder()
    cluster_bootstrap(data, recorder, ["instrument", "era"], draws=200, seed=1)
    draws = recorder.frames[1:]  # the first call is the estimate on the data itself
    assert len(draws) == 200
    for frame in draws:
        counts = frame.groupby(["instrument", "era"]).size()
        multiples = counts / sizes.loc[counts.index]
        # Every cluster present is there a whole number of times ...
        assert (multiples == multiples.round()).all()
        # ... with each of its rows equally often, and nothing from other clusters.
        for key, times in multiples.items():
            original = data[(data["instrument"] == key[0]) & (data["era"] == key[1])]
            present = frame[(frame["instrument"] == key[0]) & (frame["era"] == key[1])]
            assert sorted(present["value"]) == sorted(list(original["value"]) * int(times))
        # As many clusters are drawn as the data has.
        assert multiples.sum() == len(sizes)


def test_tm14_first_call_is_the_data_itself() -> None:
    data = _clustered()
    recorder = _Recorder()
    result = cluster_bootstrap(data, recorder, ["instrument", "era"], draws=3, seed=1)
    pd.testing.assert_frame_equal(recorder.frames[0], data)
    assert result.estimate == data["value"].mean()


def test_tm14_same_seed_same_draws() -> None:
    data = _clustered()
    first, second, other = _Recorder(), _Recorder(), _Recorder()
    a = cluster_bootstrap(data, first, ["instrument", "era"], draws=40, seed=5)
    b = cluster_bootstrap(data, second, ["instrument", "era"], draws=40, seed=5)
    c = cluster_bootstrap(data, other, ["instrument", "era"], draws=40, seed=6)
    for x, y in zip(first.frames, second.frames, strict=True):
        pd.testing.assert_frame_equal(x, y)
    np.testing.assert_array_equal(a.values, b.values)
    assert (a.low, a.high) == (b.low, b.high)
    assert not np.array_equal(a.values, c.values)


def test_tm14_draws_do_not_depend_on_row_order() -> None:
    data = _clustered()
    shuffled = data.iloc[np.random.default_rng(4).permutation(len(data))]
    a = cluster_bootstrap(data, lambda f: float(f["value"].sum()), ["instrument", "era"], 50, 9)
    b = cluster_bootstrap(shuffled, lambda f: float(f["value"].sum()), ["instrument", "era"], 50, 9)
    np.testing.assert_allclose(a.values, b.values, rtol=1e-12)


def test_tm14_all_clusters_are_drawn_about_equally_often() -> None:
    # Each of 6 clusters fills each of 6 places with probability 1/6. Over 600
    # draws a cluster is expected 600 times in total, with standard error
    # sqrt(3600 * (1/6) * (5/6)) = 22.4. The check allows four.
    data = _clustered()
    recorder = _Recorder()
    cluster_bootstrap(data, recorder, ["instrument", "era"], draws=600, seed=2)
    sizes = data.groupby(["instrument", "era"]).size()
    drawn = pd.concat(recorder.frames[1:])
    total = drawn.groupby(["instrument", "era"]).size() / sizes
    assert np.abs(total.to_numpy() - 600).max() < 4 * 22.4


# ------------------------------------------------------- bootstrap: the interval


def test_interval_is_the_percentile_interval_of_the_draws() -> None:
    data = _clustered()
    result = cluster_bootstrap(
        data, lambda f: float(f["value"].mean()), ["instrument", "era"], 500, 3
    )
    assert isinstance(result, BootstrapResult)
    assert result.level == 0.95
    assert result.draws == 500
    assert result.n_clusters == 6
    assert result.n_undefined == 0
    assert result.values.shape == (500,)
    assert result.low == np.quantile(result.values, 0.025)
    assert result.high == np.quantile(result.values, 0.975)
    assert result.low < result.estimate < result.high


def test_level_changes_the_interval_and_not_the_draws() -> None:
    data = _clustered()

    def mean(frame: pd.DataFrame) -> float:
        return float(frame["value"].mean())

    wide = cluster_bootstrap(data, mean, ["instrument", "era"], 500, 3)
    narrow = cluster_bootstrap(data, mean, ["instrument", "era"], 500, 3, level=0.9)
    np.testing.assert_array_equal(wide.values, narrow.values)
    assert narrow.low == np.quantile(narrow.values, 0.05)
    assert narrow.high == np.quantile(narrow.values, 0.95)
    assert wide.low <= narrow.low < narrow.high <= wide.high


def test_interval_of_a_cluster_mean_matches_the_exact_bootstrap_distribution() -> None:
    # Two clusters of one row each, values 0 and 1. A draw picks two clusters with
    # replacement, so its mean is 0, 0.5 or 1 with probability 1/4, 1/2, 1/4. The
    # 2.5th percentile is therefore 0 and the 97.5th is 1. Share of draws equal to
    # 0.5: standard error sqrt(0.25 / 4000) = 0.0079.
    data = pd.DataFrame({"g": ["a", "b"], "value": [0.0, 1.0]})
    result = cluster_bootstrap(data, lambda f: float(f["value"].mean()), ["g"], 4000, 8)
    assert set(np.unique(result.values)) == {0.0, 0.5, 1.0}
    assert (result.values == 0.5).mean() == pytest.approx(0.5, abs=4 * 0.0079)
    assert (result.low, result.high) == (0.0, 1.0)
    assert result.estimate == 0.5


def test_undefined_draws_are_left_out_and_counted() -> None:
    # The statistic is undefined on any draw that misses cluster "a". With two
    # clusters that is the draw (b, b): one in four.
    data = pd.DataFrame({"g": ["a", "b"], "value": [0.0, 1.0]})

    def needs_a(frame: pd.DataFrame) -> float:
        return float(frame["value"].mean()) if (frame["g"] == "a").any() else math.nan

    result = cluster_bootstrap(data, needs_a, ["g"], 4000, 8)
    assert result.n_undefined == pytest.approx(1000, abs=4 * math.sqrt(4000 * 0.25 * 0.75))
    assert np.isnan(result.values).sum() == result.n_undefined
    assert (result.low, result.high) == (0.0, 0.5)


def test_statistic_undefined_everywhere_gives_nan_interval() -> None:
    data = pd.DataFrame({"g": ["a", "b"], "value": [0.0, 1.0]})
    result = cluster_bootstrap(data, lambda f: math.nan, ["g"], 10, 0)
    assert result.n_undefined == 10
    assert math.isnan(result.low)
    assert math.isnan(result.high)
    assert math.isnan(result.estimate)


# ------------------------------------------------------------ bootstrap: bad input


def test_single_cluster_is_refused() -> None:
    data = pd.DataFrame({"g": ["a", "a"], "value": [0.0, 1.0]})
    with pytest.raises(ValueError, match="two clusters"):
        cluster_bootstrap(data, lambda f: 0.0, ["g"], 10, 0)


def test_unknown_cluster_column_is_named() -> None:
    with pytest.raises(ValueError, match="era"):
        cluster_bootstrap(
            _clustered().drop(columns="era"), lambda f: 0.0, ["instrument", "era"], 5, 0
        )


def test_missing_cluster_key_is_refused() -> None:
    data = pd.DataFrame({"g": ["a", None, "b"], "value": [0.0, 1.0, 2.0]})
    with pytest.raises(ValueError, match="missing"):
        cluster_bootstrap(data, lambda f: 0.0, ["g"], 5, 0)


@pytest.mark.parametrize("level", [0.0, 1.0, -0.5, 1.2, math.nan])
def test_level_must_lie_strictly_between_zero_and_one(level: float) -> None:
    with pytest.raises(ValueError, match="level"):
        cluster_bootstrap(_clustered(), lambda f: 0.0, ["instrument"], 5, 0, level=level)


def test_bootstrap_draws_and_cluster_list_are_checked() -> None:
    with pytest.raises(ValueError, match="draws"):
        cluster_bootstrap(_clustered(), lambda f: 0.0, ["instrument"], 0, 0)
    with pytest.raises(ValueError, match="cluster"):
        cluster_bootstrap(_clustered(), lambda f: 0.0, [], 5, 0)
