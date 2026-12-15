"""PBO by CSCV (M3.3: T-M5, T-M6, T-M7)."""

from __future__ import annotations

import itertools
import math

import numpy as np
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from alphaillusion.metrics import PBOResult, n_cscv_combinations, pbo_cscv


def reference_sharpe(column: np.ndarray) -> float:  # type: ignore[type-arg]
    """Per-period Sharpe; 0 for a column with no variation (D38)."""
    if np.ptp(column) == 0.0:
        return 0.0
    return float(column.mean() / column.std(ddof=1))


def reference_pbo(returns: np.ndarray, blocks: int) -> tuple[float, list[float], list[int]]:  # type: ignore[type-arg]
    """Brute-force CSCV written straight from the procedure, with no shared code:
    explicit loops, rows concatenated per combination, ranks by counting."""
    n_rows, n = returns.shape
    length = n_rows // blocks
    trimmed = returns[n_rows - length * blocks :]
    pieces = [trimmed[b * length : (b + 1) * length] for b in range(blocks)]
    logits: list[float] = []
    winners: list[int] = []
    for chosen in itertools.combinations(range(blocks), blocks // 2):
        rest = [b for b in range(blocks) if b not in chosen]
        train = np.concatenate([pieces[b] for b in chosen])
        test = np.concatenate([pieces[b] for b in rest])
        sharpe_is = [reference_sharpe(train[:, j]) for j in range(n)]
        sharpe_oos = [reference_sharpe(test[:, j]) for j in range(n)]
        best = max(range(n), key=lambda j: (sharpe_is[j], -j))  # ties: lowest index
        below = sum(1 for value in sharpe_oos if value < sharpe_oos[best])
        tied = sum(1 for value in sharpe_oos if value == sharpe_oos[best])
        rank = below + (tied + 1) / 2
        relative = rank / (n + 1)
        logits.append(math.log(relative / (1 - relative)))
        winners.append(best)
    pbo = sum(1 for value in logits if value <= 0) / len(logits)
    return pbo, logits, winners


def noise(seed: int, rows: int, strategies: int) -> np.ndarray:  # type: ignore[type-arg]
    return np.random.default_rng(seed).normal(0.0, 0.01, size=(rows, strategies))


# ------------------------------------------------------------- hand calculation


def test_two_block_case_matches_hand_calculation() -> None:
    # S = 2, so two combinations. Per-block Sharpe (two rows each, sample deviation):
    #            block 1                     block 2
    #   A  0.02, 0.04 ->  0.03/0.01414 =  2.12   -0.01, -0.03 -> -1.41
    #   B  0.01, 0.03 ->  0.02/0.01414 =  1.41    0.01,  0.03 ->  1.41
    #   C -0.02, 0.00 -> -0.01/0.01414 = -0.71    0.00,  0.04 ->  0.71
    # In-sample block 1: best is A; out of sample A is worst of three: rank 1,
    #   relative rank 1/4, logit ln(1/3).
    # In-sample block 2: best is B; out of sample (block 1) B is second: rank 2,
    #   relative rank 2/4, logit 0.
    # Both logits are <= 0, so PBO = 1.
    returns = np.array(
        [
            [0.02, 0.01, -0.02],
            [0.04, 0.03, 0.00],
            [-0.01, 0.01, 0.00],
            [-0.03, 0.03, 0.04],
        ]
    )
    result = pbo_cscv(returns, blocks=2)
    assert result.logits == pytest.approx([math.log(1 / 3), 0.0], abs=1e-12)
    assert result.is_best.tolist() == [0, 1]
    assert result.pbo == 1.0
    assert (result.n_combinations, result.block_length, result.rows_dropped) == (2, 2, 0)


def test_logit_of_exactly_zero_counts_as_overfit() -> None:
    # SDD section 7: PBO is the share of logits <= 0. Three strategies, the winner
    # landing in the middle out of sample, gives a logit of exactly 0.
    returns = np.array(
        [
            [0.01, 0.03, 0.02],
            [0.02, 0.05, 0.03],
            [0.03, 0.01, 0.05],
            [0.05, 0.02, 0.09],
        ]
    )
    # Block 1 Sharpe: A 0.015/0.00707 = 2.12, B 0.04/0.01414 = 2.83, C 0.025/0.00707 = 3.54
    # Block 2 Sharpe: A 0.04/0.01414 = 2.83, B 0.015/0.00707 = 2.12, C 0.07/0.02828 = 2.47
    # IS block 1 -> C, out of sample middle (rank 2): logit 0.
    # IS block 2 -> A, out of sample worst (rank 1): logit ln(1/3).
    result = pbo_cscv(returns, blocks=2)
    assert result.is_best.tolist() == [2, 0]
    assert result.logits == pytest.approx([0.0, math.log(1 / 3)], abs=1e-12)
    assert result.pbo == 1.0


# ------------------------------------------------------------- the paper's figures
# Bailey, Borwein, López de Prado and Zhu, "The probability of backtest overfitting",
# revision of February 2015 (page numbers are that version's).


def test_ranking_example_of_the_paper() -> None:
    # Page 9: for N = 3, in-sample Sharpe (0.5, 1.1, 0.7) and out-of-sample Sharpe
    # (0.6, 0.7, 1.3) give ranks (1, 3, 2) and (1, 2, 3), so rank 1 is the worst.
    # The in-sample best is the second strategy; its out-of-sample rank is 2, so by
    # steps f and g on page 12 its relative rank is 2/4 and its logit 0.
    # The mirrored combination picks the third strategy, whose rank in the first
    # vector is 2 as well: logit 0 again.
    # Two rows m + d and m - d with d = 1/sqrt(2) have mean m and sample deviation
    # 1, so the Sharpe ratio of each block is exactly the paper's figure.
    first = np.array([0.5, 1.1, 0.7])
    second = np.array([0.6, 0.7, 1.3])
    d = 1 / math.sqrt(2)
    result = pbo_cscv(np.array([first + d, first - d, second + d, second - d]), blocks=2)
    assert result.is_best.tolist() == [1, 2]
    assert result.logits.tolist() == [0.0, 0.0]


def test_combination_counts_of_the_paper() -> None:
    # Figure 1: six combinations for S = 4. Page 22: 924 for S = 12 and 2,704,156
    # for S = 24. Pages 11 and 22 print 12,780 for S = 16; Eq. (2.3) gives 12,870,
    # so that figure is a misprint with two digits swapped.
    assert [n_cscv_combinations(s) for s in (4, 12, 24)] == [6, 924, 2_704_156]
    assert n_cscv_combinations(16) == 12_870


# --------------------------------------------------------------------------- T-M7


@pytest.mark.parametrize(
    ("seed", "rows", "strategies", "blocks"),
    [(1, 48, 5, 4), (2, 60, 7, 6), (3, 80, 12, 8), (4, 83, 9, 8), (5, 40, 3, 10), (6, 37, 20, 4)],
)
def test_matches_brute_force_reference(seed: int, rows: int, strategies: int, blocks: int) -> None:
    returns = noise(seed, rows, strategies)
    returns[:, 0] += 0.002  # a mild true winner, so the cases are not all alike
    pbo, logits, winners = reference_pbo(returns, blocks)
    result = pbo_cscv(returns, blocks=blocks)
    assert result.is_best.tolist() == winners
    assert result.logits == pytest.approx(logits, abs=1e-9)
    assert result.pbo == pbo
    assert result.n_combinations == math.comb(blocks, blocks // 2)


def test_matches_brute_force_with_flat_strategies_and_ties() -> None:
    # Sparse strategies: flat for long stretches, so many have no variation on a half
    # and tie at Sharpe 0 (D38).
    rng = np.random.default_rng(7)
    returns = rng.normal(0.0, 0.01, size=(64, 10))
    returns[:, 1] = 0.0  # never trades
    returns[:, 2] = 0.0
    returns[:32, 3] = 0.0  # trades only in the second half
    returns[32:, 4] = 0.0  # trades only in the first half
    returns[:, 5] = returns[:, 6]  # two identical strategies: tied everywhere
    pbo, logits, winners = reference_pbo(returns, 8)
    result = pbo_cscv(returns, blocks=8)
    assert result.is_best.tolist() == winners
    assert result.logits == pytest.approx(logits, abs=1e-9)
    assert result.pbo == pbo


@settings(max_examples=40, deadline=None)
@given(
    seed=st.integers(0, 10_000),
    rows=st.integers(16, 50),
    strategies=st.integers(2, 8),
    blocks=st.sampled_from([2, 4, 6]),
    flat=st.booleans(),
)
def test_matches_brute_force_on_random_shapes(
    seed: int, rows: int, strategies: int, blocks: int, flat: bool
) -> None:
    returns = noise(seed, rows, strategies)
    if flat:
        returns[: rows // 2, 0] = 0.0
    pbo, logits, winners = reference_pbo(returns, blocks)
    result = pbo_cscv(returns, blocks=blocks)
    assert result.is_best.tolist() == winners
    assert result.logits == pytest.approx(logits, abs=1e-9)
    assert result.pbo == pbo


# --------------------------------------------------------------------------- T-M5


def test_pbo_on_noise_is_near_one_half() -> None:
    # With no skill the in-sample winner's out-of-sample rank is uniform, so about half
    # the logits fall below zero. One matrix gives a noisy estimate because its
    # combinations overlap, so average over 40 independent matrices. The observed
    # spread of single estimates here is about 0.15, so the mean has a standard error
    # near 0.024; 0.08 is over three of them.
    estimates = [pbo_cscv(noise(1000 + k, 400, 50), blocks=8).pbo for k in range(40)]
    assert float(np.std(estimates)) < 0.25
    assert float(np.mean(estimates)) == pytest.approx(0.5, abs=0.08)


def test_pbo_on_noise_with_sixteen_blocks() -> None:
    result = pbo_cscv(noise(42, 800, 30), blocks=16)
    assert result.n_combinations == 12870
    assert 0.2 < result.pbo < 0.8
    # The logits are symmetric about zero for pure noise, up to sampling error.
    assert abs(float(np.mean(result.logits))) < 1.0


# --------------------------------------------------------------------------- T-M6


def test_pbo_with_a_true_winner_is_zero() -> None:
    returns = noise(11, 400, 50)
    returns[:, 17] += 0.01  # mean of one standard deviation a day: unmistakable
    result = pbo_cscv(returns, blocks=8)
    assert set(result.is_best.tolist()) == {17}
    # Always best out of sample too: rank 50 of 50, logit ln(50 / 1).
    assert result.logits == pytest.approx(math.log(50), abs=1e-12)
    assert result.pbo == 0.0


def test_pbo_falls_as_the_winner_gets_stronger() -> None:
    def pbo_with_edge(edge: float) -> float:
        values = []
        for k in range(15):
            returns = noise(2000 + k, 400, 40)
            returns[:, 0] += edge
            values.append(pbo_cscv(returns, blocks=8).pbo)
        return float(np.mean(values))

    none, small, large = pbo_with_edge(0.0), pbo_with_edge(0.001), pbo_with_edge(0.004)
    assert none > small > large
    assert large < 0.05


def test_strategy_that_wins_in_sample_and_loses_out_of_sample_gives_pbo_one() -> None:
    # A strategy fitted to the first half: strongly positive there, strongly negative
    # after. Whichever half holds more of its good blocks picks it, and it then ranks
    # last. With S = 2 both combinations are decided this way by a mirrored pair.
    returns = noise(5, 200, 10) * 0.1
    returns[:100, 0] += 0.01
    returns[100:, 0] -= 0.01
    returns[:100, 1] -= 0.01
    returns[100:, 1] += 0.01
    assert pbo_cscv(returns, blocks=2).pbo == 1.0


# ---------------------------------------------------------------- details, D38


def test_earliest_rows_are_dropped_when_rows_do_not_divide() -> None:
    returns = noise(21, 83, 6)  # 83 = 8 * 10 + 3
    result = pbo_cscv(returns, blocks=8)
    assert (result.rows_dropped, result.block_length) == (3, 10)
    trimmed = pbo_cscv(returns[3:], blocks=8)
    assert trimmed.rows_dropped == 0
    assert result.logits.tolist() == trimmed.logits.tolist()
    # Dropping the latest rows instead would give a different answer.
    assert result.logits.tolist() != pbo_cscv(returns[:80], blocks=8).logits.tolist()


def test_flat_strategy_counts_as_sharpe_zero() -> None:
    # Two strategies, S = 2. A never trades; B loses in block 1 and gains in block 2.
    #   IS block 1: A is 0, B negative -> A is best. OOS block 2: B positive beats A:
    #     A has rank 1 of 2, relative rank 1/3, logit ln(1/2).
    #   IS block 2: B is best. OOS block 1: B negative is below A's 0:
    #     B has rank 1 of 2, logit ln(1/2).
    returns = np.array([[0.0, -0.01], [0.0, -0.03], [0.0, 0.01], [0.0, 0.03]])
    result = pbo_cscv(returns, blocks=2)
    assert result.is_best.tolist() == [0, 1]
    assert result.logits == pytest.approx([math.log(0.5), math.log(0.5)], abs=1e-12)


def test_tied_strategies_share_their_average_rank() -> None:
    # Three identical columns: in every combination all three tie. The first is chosen
    # in sample; out of sample the three share rank (1 + 2 + 3) / 3 = 2, relative rank
    # 2/4, logit 0.
    column = noise(31, 40, 1)
    result = pbo_cscv(np.hstack([column, column, column]), blocks=4)
    assert set(result.is_best.tolist()) == {0}
    assert result.logits == pytest.approx(0.0, abs=1e-12)
    assert result.pbo == 1.0


def test_pbo_does_not_depend_on_scale_or_column_order() -> None:
    returns = noise(51, 96, 9)
    base = pbo_cscv(returns, blocks=6)
    scaled = pbo_cscv(returns * np.linspace(0.5, 20, 9), blocks=6)
    assert scaled.logits == pytest.approx(base.logits, abs=1e-9)
    order = np.random.default_rng(0).permutation(9)
    shuffled = pbo_cscv(returns[:, order], blocks=6)
    assert shuffled.logits == pytest.approx(base.logits, abs=1e-9)
    assert order[shuffled.is_best].tolist() == base.is_best.tolist()


def test_result_does_not_depend_on_chunking(monkeypatch: pytest.MonkeyPatch) -> None:
    import alphaillusion.metrics.pbo as module

    returns = noise(61, 120, 11)
    whole = pbo_cscv(returns, blocks=8)
    monkeypatch.setattr(module, "_CHUNK_ELEMENTS", 1)  # one combination at a time
    piecewise = pbo_cscv(returns, blocks=8)
    assert piecewise.logits.tolist() == whole.logits.tolist()
    assert piecewise.is_best.tolist() == whole.is_best.tolist()


def test_float32_input_and_non_mutation() -> None:
    returns = noise(71, 64, 5).astype(np.float32)  # stored returns matrices are float32
    copy = returns.copy()
    result = pbo_cscv(returns, blocks=4)
    assert isinstance(result, PBOResult)
    assert np.array_equal(returns, copy)
    assert result.logits.dtype == np.float64


def test_combinations_are_in_lexicographic_order_of_the_in_sample_blocks() -> None:
    # The implementation fills the second half of the combinations from the first by
    # symmetry; this pins the order against the plainly ordered reference.
    returns = noise(81, 72, 6)
    returns[:, 2] += 0.003
    _, logits, winners = reference_pbo(returns, 6)
    result = pbo_cscv(returns, blocks=6)
    assert result.is_best.tolist() == winners
    assert result.logits == pytest.approx(logits, abs=1e-9)
    assert len(set(np.round(result.logits, 9))) > 3  # not a degenerate case


def test_combination_count() -> None:
    assert [n_cscv_combinations(s) for s in (2, 4, 8, 16)] == [2, 6, 70, 12870]


@pytest.mark.parametrize(
    ("returns", "blocks", "message"),
    [
        (np.zeros(10), 2, "T x N matrix"),
        (np.zeros((10, 1)), 2, "at least two strategies"),
        (np.zeros((10, 3)), 3, "even number"),
        (np.zeros((10, 3)), 0, "even number"),
        (np.zeros((3, 3)), 4, "too few"),
        (np.full((10, 3), np.nan), 2, "non-finite"),
    ],
)
def test_invalid_inputs_are_rejected(returns: np.ndarray, blocks: int, message: str) -> None:  # type: ignore[type-arg]
    with pytest.raises(ValueError, match=message):
        pbo_cscv(returns, blocks=blocks)
