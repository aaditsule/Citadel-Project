# Golden cases for the backtester (T-B1, T-B2, T-B15)

Worked out by hand on the 30 invented bars of `../bars_tiny.parquet`. Positions and the formulas in `gross` and `benchmark` were written by hand; `net` is their value less the cost. One row per day.

| File | Strategy | Costs |
| --- | --- | --- |
| `sma_cross.csv` | Long when the 2-day mean crosses above the 4-day mean, out when it crosses below | Stock, profile `realistic`: buy 168.7406 and sell 153.7406 rupees per 100,000 |
| `risk_exits.csv` | Long while the 2-day mean is above the 4-day mean, short while below; stop-loss 0.5%, at most 4 days | Index, `realistic`: buy 387.761 and sell 1,107.761 rupees per 1,500,000, roll 2/21 bps a day |

The in-sample window is days 5 to 20, the out-of-sample window days 21 to 30.
