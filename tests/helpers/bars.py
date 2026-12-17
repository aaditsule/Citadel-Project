"""Made-up bars for tests. Nothing here comes from market data."""

from __future__ import annotations

import numpy as np
import pandas as pd

from alphaillusion.data import normalise_bars


def random_bars(n: int = 600, seed: int = 3) -> pd.DataFrame:
    """A random walk with consistent prices and positive volume."""
    rng = np.random.default_rng(seed)
    close = 1000 * np.exp(np.cumsum(0.015 * rng.standard_normal(n)))
    open_ = close * np.exp(0.01 * rng.standard_normal(n))
    return normalise_bars(
        pd.DataFrame(
            {
                "ts": pd.bdate_range("2012-01-02", periods=n, tz="Asia/Kolkata"),
                "open": open_,
                "high": np.maximum(open_, close) * np.exp(0.005 * rng.random(n)),
                "low": np.minimum(open_, close) * np.exp(-0.005 * rng.random(n)),
                "close": close,
                "volume": rng.integers(1, 10**9, n),
            }
        )
    )


def closes(*values: float) -> pd.DataFrame:
    """Bars that stand still at each close, without volume."""
    return normalise_bars(
        pd.DataFrame(
            {
                "ts": pd.bdate_range("2020-01-01", periods=len(values), tz="Asia/Kolkata"),
                **{name: list(values) for name in ("open", "high", "low", "close")},
                "volume": [0] * len(values),
            }
        )
    )


def shocked(bars: pd.DataFrame, t: int) -> pd.DataFrame:
    """``bars`` with every price after bar ``t`` multiplied by ten (T-B4)."""
    out = bars.copy()
    for name in ("open", "high", "low", "close"):
        out.loc[t + 1 :, name] = out.loc[t + 1 :, name] * 10
    return out
