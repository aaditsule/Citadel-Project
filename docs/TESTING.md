# TESTING — Test Strategy and Acceptance Gates

In this project a wrong number is worse than a crash. Tests therefore focus on three things: the backtester has no look-ahead and matches hand calculation; the metrics match their source papers; runs are deterministic and the holdout is protected.

## 1. Tools

| Layer | Tools |
| --- | --- |
| Python unit and integration | pytest, hypothesis (property tests), pytest-xdist |
| Static checks | ruff (lint and format), mypy on `src/` |
| Backtester cross-check | vectorbt (test dependency only) |
| REST | FastAPI test client; schema checks against the OpenAPI document |
| Frontend | Vitest, React Testing Library, Playwright, `tsc --noEmit`, eslint |
| CI entry points | `make check` (fast, under 2 minutes), `make test-all` (everything offline) |

No test in `make check` or `make test-all` calls Zerodha or an LLM API. Live tests are marked `@pytest.mark.live` and run only by hand.

## 2. Fixtures

| Fixture | Content |
| --- | --- |
| `tests/fixtures/bars_tiny.parquet` | 30 hand-written daily bars for hand-calculated cases |
| `tests/fixtures/golden/` | The hand calculations of T-B1, T-B2 and T-B15, one row per day with its formula |
| `tests/fixtures/bars_synth_2k.parquet` | 2,000 seeded synthetic daily bars for integration tests |
| `tests/fixtures/kite/` | Recorded Kite responses: instruments CSV extract, candle pages, error bodies for 400, 403, 429 |
| `tests/fixtures/llm/` | Recorded responses per provider: valid spec, invalid JSON, schema-invalid spec, wrapped in prose, refusal |
| `tests/fixtures/specs/` | One valid spec per indicator and operator; one invalid spec per reason code |
| `tests/fixtures/artifacts_small/` | A complete miniature artifacts tree (2 instruments, 2 pools, 1 run) for API and UI tests |

Real market data never enters the repo.

## 3. Test catalogue by component

### 3.1 Data layer

| ID | Test |
| --- | --- |
| T-D1 | Kite adapter parses recorded candles into the bar schema with IST timestamps |
| T-D2 | Windowing splits a date range into spans within the per-interval limit, with no gaps or overlaps (property test) |
| T-D3 | Rate limiter never exceeds the configured rate (simulated clock) |
| T-D4 | 429 and 5xx trigger backoff and eventual success; 403 stops with the login message; 400 "exceeds max limit" halves the window |
| T-D5 | Interrupted fetch resumes from the journal with no duplicate or missing windows |
| T-D6 | Each data check detects a planted defect: missing day, duplicate bar, zero volume, `high < low`, `close > high` |
| T-D7 | Indices are exempt from the zero-volume check |
| T-D8 | Manifest verification detects a single changed byte |
| T-D9 | `load_bars` returns no row on or after `holdout_start`, for every argument combination (property test) |
| T-D10 | `load_bars_with_holdout` fails without a valid token |
| T-D11 | Freeze refuses when the holdout ledger exists |
| T-D12 | No secret value appears in logs or artifacts after a mocked fetch |
| T-D13 | An era containing an unadjusted price break of an instrument is found at both window edges; warm-up starts after the last earlier break; the stocks left out per era match D47 |

### 3.2 Signal-free data

| ID | Test |
| --- | --- |
| T-Y1 | Shuffled path: every return is one of the source's demeaned returns; the mean daily log return is zero within tolerance over many paths; the means of two halves of a path are uncorrelated (D49) |
| T-Y2 | OHLC consistency holds for every synthetic bar |
| T-Y3 | Same seed gives identical paths; different seeds differ |
| T-Y4 | Lag-1 autocorrelation of returns across many paths is centred on zero |
| T-Y5 | Dates and columns match the source |
| T-Y6 | Sign-flip path: the sequence of absolute demeaned close-to-close log returns equals the source's, in order; mean daily log return is zero within tolerance over many paths |
| T-Y7 | Sign-flip path: lag-1 autocorrelation of returns across many paths is centred on zero, while the lag-1 autocorrelation of absolute returns equals the source's |

### 3.3 Strategy spec

| ID | Test |
| --- | --- |
| T-S1 | Every fixture valid spec validates; every invalid fixture fails with exactly its expected reason code |
| T-S2 | Hash is invariant to `name`, `description`, indicator id renaming and `and`/`or` argument order |
| T-S3 | Hash changes when any parameter, constant or operator changes |
| T-S4 | `canonical_json` round-trips: parse(canonical(spec)) has the same hash (property test over generated specs) |
| T-S5 | Complexity counts match hand counts on ten fixture specs |
| T-S6 | Every grid family's output validates |
| T-S7 | Exported JSON Schema accepts and rejects the same fixtures as the pydantic model |
| T-S8 | Perturbations stay within ranges and never equal the original |

### 3.4 Backtester

| ID | Test |
| --- | --- |
| T-B1 | **Golden:** an SMA-crossover strategy on `bars_tiny` matches a hand calculation, day by day, for positions, costs and returns, to 1e-10. The hand calculation is a committed spreadsheet-style CSV. |
| T-B2 | **Golden:** a second case with stop-loss and max-holding exits |
| T-B3 | **No look-ahead (truncation):** signals for days ≤ *t* computed on bars[:t+1] equal those computed on the full series, for random *t* and random specs (property test) |
| T-B4 | **No look-ahead (future shock):** multiplying all prices after day *t* by 10 leaves positions up to *t+1* unchanged |
| T-B5 | Each indicator matches an independent reference implementation on random data |
| T-B6 | `highest`/`lowest` exclude the current bar |
| T-B7 | **vectorbt cross-check:** for the grid families, total return and trade count agree with vectorbt within 1e-6 relative with costs off, and within a stated tolerance with a flat-fee cost model. So do the positions, day by day. `make check` runs 40 strategies per family, `make test-all` the whole grid |
| T-B8 | Cost model: component rates reproduce a hand-computed rupee cost for one buy and one sell in each profile; profile `none` is exactly zero |
| T-B9 | Costs reduce returns monotonically: `none` ≥ `low` ≥ `realistic` ≥ `high` for every trial |
| T-B10 | `run_many` equals `run_backtest` applied one by one |
| T-B11 | Positions are flat at the OOS start; stocks never hold −1 |
| T-B12 | A strategy with no trades gets `status = no_trades` and null Sharpe |
| T-B13 | A lookback longer than the history up to the end of the IS window gives `not_applicable`, not an error; a shorter one waits flat until its values exist (D52) |
| T-B14 | A constant-position strategy reproduces buy-and-hold returns net of one entry cost |
| T-B15 | **Golden:** exposure and excess Sharpe on `bars_tiny` match a hand calculation (`SDD.md` §6.7); on every day a full long position is held from close to close with costs off, the excess return is exactly zero when exposure is 1 |

**Tolerance of T-B7 with fees.** We subtract the fee from the day's return; vectorbt takes it out of the order. On a trading day the two final values differ by a factor of about 1 + fee × (|*r*| + fee), where *r* is the return between that day's order and the close it is measured against. The tolerance on the log of the final value is the sum of fee × (|*r*| + fee) over the trading days, plus 10% for higher orders. The test also requires the fee's whole effect to be over ten times the tolerance. Measured on every seventh strategy of the grid with a fee of 10 bps a side, the largest difference was 0.03% of the final value.

**Where vectorbt is set up by hand** (`tests/helpers/vbt_reference.py`): its EMA and RSI start differently from ours (D50), so both are built from its `ewm_mean`; stops are given closes only, as ours use closes; the holding limit is a pair of stops at the entry price. For long/short strategies only positions and trade counts are compared, without risk exits: vectorbt does not keep a short at constant notional (`SDD.md` §6.1) and cannot open the other side on the bar of a risk exit (D54).

### 3.5 Metrics

| ID | Test |
| --- | --- |
| T-M1 | Sharpe matches a hand calculation; annualisation factor applied once |
| T-M2 | **DSR worked example:** reproduce the numerical example in Bailey & López de Prado (2014). The agent must take the inputs and expected output from the paper itself and cite the page in the test; do not use values from memory or from this document |
| T-M3 | PSR equals 0.5 when SR equals the benchmark; increases with T; decreases with negative skew |
| T-M4 | Expected maximum Sharpe matches a Monte Carlo estimate from simulated normal Sharpes for N in {10, 100, 1,000, 10,000} within sampling error plus the formula's own approximation error (it is a large-N approximation: 2.3% above the exact value at N = 10, shrinking as N grows; the test checks this against the exact integral), and stays below √(2·ln N) |
| T-M5 | **PBO on noise:** for i.i.d. zero-mean strategies PBO is near 0.5 |
| T-M6 | **PBO with a true winner:** when one strategy has a real positive mean, PBO is near 0 |
| T-M7 | PBO reproduces a small case computed by a brute-force reference implementation |
| T-M8 | MinBTL reproduces the worked figure in Bailey et al. (2014), taken from the paper |
| T-M9 | SPA: under the null the p-value is roughly uniform across simulations; with a planted winner it rejects |
| T-M10 | N_eff equals N for independent series (within tolerance), 1 for identical series, and *k* for *k* blocks of identical series |
| T-M11 | Best-of-N at N = 1 equals the pool median behaviour; is non-decreasing in N for IS Sharpe; ineligible trials are never selected |
| T-M12 | Units: a test that feeds annualised Sharpe to `dsr` where non-annualised is required is caught by the wrapper's assertion |
| T-M13 | Best-of-N never reports an N above `max_n_fraction` of the pool being drawn from |
| T-M14 | Cluster bootstrap resamples whole clusters: every draw contains all rows of each chosen cluster and none of an unchosen one; the same seed gives the same draws |

"Reproduce worked examples from the original papers" is the plan's done-criterion for metrics. T-M2 and T-M8 are that gate; T-M4 to T-M7 are independent corroboration.

### 3.6 Generators

| ID | Test |
| --- | --- |
| T-G1 | Grid pool: every item valid; size and content identical for the same seed; the full grid from the documented config has 13,962 items (D23) |
| T-G2 | LLM planner schedules exactly `per_cell` items per cell with prompts cycled evenly |
| T-G3 | Each provider adapter builds the expected request and parses a recorded response (via `ReplayProvider`) |
| T-G4 | Response handling: fenced JSON and JSON wrapped in prose are extracted; non-JSON gets `not_json`; schema failures get their reason codes |
| T-G5 | The call is written to `llm_calls.jsonl` before parsing, even when parsing raises |
| T-G6 | Resume skips completed work items and makes no duplicate calls |
| T-G7 | Budget guard stops scheduling at the cap |
| T-G8 | Reported-model mismatch fails the call |
| T-G9 | Plain and guardrailed requests for the same prompt differ only by the guardrail text |
| T-G10 | No invalid response triggers a second call with feedback (D16) |
| T-G11 | Free-code sandbox: network access, file writes and disallowed imports fail; a look-ahead function is rejected; a timeout is enforced |
| T-G12 | Config validation rejects an LLM pool whose models differ in `structured_output`, and one with a placeholder `training_cutoff` (D31, D32) |
| T-G13 | Blind prompt bank: same ids as the named bank; no blind text contains a term from the configured list of market and instrument names; the blind pool's requests differ from the named cell's only in the prompt text (D32) |

### 3.7 Experiment runner

| ID | Test |
| --- | --- |
| T-R1 | **Determinism:** two runs of the same config and seed on the fixture data produce identical trial logs and metric files (content hash) |
| T-R2 | Trial count equals pool size × instruments × datasets × eras × cost profiles; nothing is dropped |
| T-R3 | A deliberately failing spec yields `status = error` and the run completes |
| T-R4 | Development configs cannot reference era E-H (config validation) |
| T-R5 | `run.json` records git commit, manifest hash, lockfile hash and seeds |
| T-R6 | Re-running an identical config is a no-op without `--force` |
| T-R7 | Holdout run: refuses without committed pre-registration, with a dirty tree, or with an existing ledger; writes the ledger exactly once |
| T-R8 | End-to-end on fixtures: on signal-free data, median OOS Sharpe of best-of-N winners is near zero while IS Sharpe rises with N |

T-R8 is the first scientific sanity check of the whole pipeline and should pass before any real-data run.

### 3.8 Detector

| ID | Test |
| --- | --- |
| T-X1 | Time split: every training row's era precedes every test row's era |
| T-X2 | Instrument folds: no instrument appears in both train and test |
| T-X3 | A guard test fails if any split uses ungrouped shuffling |
| T-X4 | Scaler statistics come from the training split only |
| T-X5 | On synthetic data with a planted relationship the detector beats 0.5 AUC; on pure noise its AUC interval covers 0.5 |
| T-X6 | No OOS-derived column is among the features (checked by name prefix) |
| T-X7 | The primary feature set contains no complexity measure; each baseline uses exactly one feature (D26, D30) |

### 3.9 Figure pipeline

| ID | Test |
| --- | --- |
| T-F1 | `alpha figures build` on fixture artifacts creates every expected file |
| T-F2 | The CSV next to each figure matches the data passed to the plot |
| T-F3 | Figures refuse to build from runs with a dirty git flag unless `--allow-dirty` |
| T-F4 | `alpha repro` on fixtures regenerates metrics and figure data identical to the stored ones |

### 3.10 REST service

| ID | Test |
| --- | --- |
| T-A1 | Every endpoint in `API.md` returns 200 on the fixture tree and conforms to the OpenAPI schema |
| T-A2 | Pagination, sorting and each documented filter work on `/trials` |
| T-A3 | `/data/bars` never returns holdout dates |
| T-A4 | E-H OOS values are null and flagged locked before a holdout run exists |
| T-A5 | `POST /runs` rejects the holdout config and LLM-generating configs with 403, non-existent configs with 400, and a second concurrent run with 409 |
| T-A6 | NaN values serialise as `null` |
| T-A7 | Error responses use the documented envelope |

### 3.11 Dashboard

| ID | Test |
| --- | --- |
| T-U1 | Each page renders loading, empty, error and populated states (component tests against mocked API) |
| T-U2 | Context selections round-trip through the URL |
| T-U3 | Playwright: data → pool → strategy → trial navigation |
| T-U4 | Playwright: start a development run and see it complete |
| T-U5 | Playwright: holdout page shows locked; trial page for E-H shows locked OOS |
| T-U6 | Type generation from OpenAPI is up to date (build fails on drift) |
| T-U7 | Trial table with 50,000 rows stays responsive through server-side paging |

## 4. Acceptance gates

A component is done only when its gate passes. These map one-to-one to the plan's "Done when" column.

| Component | Gate |
| --- | --- |
| Data layer | T-D1…D12 and T-Y1…Y7 pass; real universe fetched; manifest written and verified; data checks pass or each failure is explained in writing; corporate-action spot-check recorded |
| Strategy spec | T-S1…S8 pass; grid and recorded LLM outputs validate against one schema |
| Metrics | T-M1…M14 pass, including the paper examples T-M2 and T-M8 |
| Backtester | T-B1…B15 pass, including golden cases and the vectorbt cross-check with costs |
| Generators | T-G1…G13 pass; pilot produces valid specs from all three providers; prompts, versions and outputs logged |
| Experiment runner | T-R1…R8 pass |
| Detector | T-X1…X7 pass; evaluated on time and instrument splits; compared with the three single-feature baselines |
| Figure pipeline | T-F1…F4 pass; one command rebuilds every figure and table |
| REST service | T-A1…A7 pass |
| Dashboard | T-U1…U7 pass |

The REST service and Dashboard gates are required for the project to be complete but do not gate the pilot (M11) or the holdout run (M12); see `PLAN.md` §1.

## 5. Manual checks

| Check | When | Record |
| --- | --- | --- |
| Live Kite smoke test (30 days of NIFTY 50) | Before the full fetch | `PROGRESS.md` log |
| Corporate-action spot-check, 5–10 events | After fetch | `artifacts/data/corporate_actions.md` |
| Continuous-futures roll-jump measurement | After fetch | `DECISIONS.md` D11 |
| `alpha gen probe` for each model | Before the pilot | `DECISIONS.md` L1 |
| Read 50 random LLM strategies and their backtests | After the pilot | `PROGRESS.md` log |
| Pre-holdout review of the full checklist in `PREREGISTRATION.md` | Before `alpha holdout run` | The pre-registration file |

## 6. Rules for the agent

- A failing test is never fixed by loosening its tolerance or deleting it. If a test is wrong, say why in the commit message and in `PROGRESS.md`.
- Golden values are computed by hand or taken from a cited source, never generated by the code under test.
- New behaviour comes with a test in the same commit.
