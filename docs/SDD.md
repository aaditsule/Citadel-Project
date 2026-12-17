# SDD — Software Design Document

## 1. Architecture

Two generators emit one strategy spec. One backtester runs every spec with identical costs and splits. Every trial lands in the trial log, which feeds the metrics, the detector, the figure pipeline and the dashboard.

```
            prompts/ + models                 configs/grid.yaml
                   |                                 |
            LLM generator                     Grid generator
                   \                               /
                    +----- strategy spec (JSON) --+
                                   |
                              Pool store
                                   |
   Data layer ---> bars --->  Backtester  <--- cost profiles, eras
   (real + signal-free)            |
                              Trial log  (every trial)
                    +--------------+---------------+
                    |              |               |
                 Metrics        Detector     Figure pipeline --> paper
                    +--------------+---------------+
                                   |
                         REST service --> React dashboard
```

**Key property:** generation and backtesting are decoupled (D15). A pool is generated once and can be backtested on any dataset, era or cost profile without calling an LLM again.

## 2. Repository layout

```
alpha-illusion/
  pyproject.toml  uv.lock  .env.example  Makefile
  configs/            # YAML configs (CONFIG.md)
  prompts/            # prompt bank, versioned and published
  schemas/            # exported JSON Schemas
  docs/               # these documents
  src/alphaillusion/
    config/           # pydantic settings, loader, resolved-config writer
    data/             # DataSource, adapters, store, checks, manifest, holdout guard
    synth/            # signal-free data
    spec/             # schema, validation, canonical hash, complexity
    backtest/         # indicators, signals, engine, costs
    metrics/          # sharpe, dsr, pbo, minbtl, spa, neff, bestofn
    generators/       # grid, llm (providers, prompts, client, pool)
    runner/           # experiments, trial log, run registry
    detector/         # features, splits, models, evaluation
    figures/          # one module per paper figure and table
    api/              # FastAPI app
    cli.py            # Typer app, entry point `alpha`
    seeds.py          # seed derivation from the root seed (section 12)
    ids.py            # canonical JSON, content hash, deterministic IDs (section 4)
    log.py            # logging setup with secret redaction (section 13)
  tests/
  web/                # React dashboard (UI.md)
  artifacts/          # git-ignored outputs (section 4)
```

## 3. Components

| Component | Responsibility | Depends on |
| --- | --- | --- |
| Data layer | Fetch, cache, hash, check, freeze; serve bars by instrument and date range | — |
| Signal-free data | Build synthetic datasets matched to real instruments | Data layer |
| Strategy spec | Schema, validation, hash, complexity | — |
| Metrics | Statistical measures on returns and trial sets | — |
| Backtester | Spec + bars → daily returns and trade statistics | Data layer, Spec |
| Generators | Produce pools of specs | Spec |
| Experiment runner | Orchestrate trials, write trial log, compute run metrics | All above |
| Detector | Predict OOS failure from IS features | Trial log, Metrics |
| Figure pipeline | Build paper figures and tables | Trial log, Detector |
| REST service | Read artifacts; start development runs | All above |
| Dashboard | Inspect everything | REST service |

Build order follows these dependencies; see `PLAN.md`.

## 4. Artifact layout

Everything a run produces is a file under `artifacts/`. There is no database server.

```
artifacts/
  data/
    manifest.json              # files, SHA-256, row counts, fetch time, universe, history
    checks.json                # data-check results
    corporate_actions.md       # manual spot-check record
    raw/                       # verbatim source responses, instrument master, fetch journal;
                               # includes the holdout period (section 11)
    dev/<interval>/<symbol>.parquet       # bars before holdout_start
    holdout/<interval>/<symbol>.parquet   # bars from holdout_start (guarded)
  synth/<synth_id>/synth.json             # method, source, seed, file hashes
  synth/<synth_id>-p<path>/<symbol>.parquet   # one directory per path
  pools/<pool_id>/
    pool.json                  # generator config, counts, validity rate, model training cutoffs (D32)
    strategies.parquet         # one row per generated item, valid or not
    llm_calls.jsonl            # verbatim request and response per call (LLM pools)
  runs/<run_id>/
    run.json                   # status, git commit, manifest hash, seeds, timings
    config.resolved.yaml
    trials.parquet             # the trial log for this run
    returns/<dataset>/<instrument>/<era>.parquet   # daily returns matrix
    metrics/*.parquet          # best-of-N curves, PBO, DSR, N_eff, SPA
  detector/<detector_id>/      # model, coefficients, predictions, evaluation
  figures/                     # fig1.pdf … fig5.pdf, table1.tex …, plus data CSVs
  holdout_ledger.json          # written once, when the holdout is used
```

IDs are deterministic: `pool_id` and `run_id` are `<name>-<first 10 hex of SHA-256 of resolved config + code-relevant inputs>`. Re-running an identical config resolves to the same ID and is a no-op unless `--force` is passed.

DuckDB queries the Parquet files directly for the REST service and figure pipeline.

## 5. Data model

### 5.1 Bars

| Column | Type | Notes |
| --- | --- | --- |
| `ts` | timestamp (IST, tz-aware) | Daily bars: session date at 00:00 IST |
| `open`, `high`, `low`, `close` | float64 | As delivered by the source |
| `volume` | int64 | 0 for indices |
| `oi` | int64, nullable | Futures only; the column is always present |

Timestamps are strictly increasing. Reading and writing enforce this structure only; implausible values (`high < low`, zero volume, missing days) are left for the data checks to report.

### 5.2 Pool strategies (`strategies.parquet`)

`pool_id`, `item_id`, `generator` (`grid`/`llm`/`llm_code`), `provider`, `model`, `prompt_id`, `prompt_style` (`plain`/`guardrailed`), `temperature`, `sample_seed`, `call_id`, `valid` (bool), `invalid_reasons` (list), `spec_json`, `spec_hash`, `n_params`, `n_indicators`, `n_conditions`, `depth`, `created_at`.

For a grid pool the columns from `provider` to `call_id` and `created_at` are null: `created_at` is the time of an LLM's answer, and a build time would make equal pools differ. `item_id` is the item's place in the full grid (`g000000` on), which does not depend on the draw. `spec_json` is the spec as generated, with its name. `pool.json` is written last and holds the SHA-256 of `strategies.parquet`; loading a pool checks it.

### 5.3 Trial log (`trials.parquet`)

One row per trial. Written before any selection or filtering.

| Group | Columns |
| --- | --- |
| Identity | `trial_id`, `run_id`, `pool_id`, `item_id`, `spec_hash` |
| Provenance | `generator`, `provider`, `model`, `prompt_id`, `prompt_style`, `temperature` |
| Setting | `instrument`, `dataset` (`real` or `synth:<synth_id>-p<path>`), `era`, `cost_profile` |
| IS results | `is_sharpe`, `is_exposure`, `is_excess_sharpe`, `is_return_ann`, `is_vol_ann`, `is_skew`, `is_kurt`, `is_max_dd`, `is_trades`, `is_turnover`, `is_n_obs` |
| OOS results | `oos_sharpe`, `oos_exposure`, `oos_excess_sharpe`, `oos_return_ann`, `oos_vol_ann`, `oos_max_dd`, `oos_trades`, `oos_n_obs` |
| Complexity | `n_params`, `n_indicators`, `n_conditions`, `depth` |
| Derived | `param_sensitivity`, `eligible` (≥ `selection.min_is_trades`) |
| Status | `status` (`ok`, `no_trades`, `not_applicable`, `error`), `error` |

OOS columns for era `E-H` are null until the holdout run fills them.

### 5.4 Returns matrices

For each (dataset, instrument, era): a Parquet file with one row per day and one `float32` column per `trial_id`, covering IS and OOS, plus a `segment` column. Required by PBO, SPA and N_eff, which need full return series, not summaries.

### 5.5 LLM call log (`llm_calls.jsonl`)

One JSON object per call: `call_id`, `provider`, `model` (exact version string), `request` (messages, temperature, max tokens, any structured-output settings), `response_text` (verbatim), `response_meta` (provider's reported model, token counts, finish reason), `started_at`, `latency_ms`, `attempt`, `transport_error`.

### 5.6 Signal-free paths

Built by `synth/paths.py` from development bars (D18, D28). Each day after the first becomes a gap from the previous close plus high, low and close relative to the open, all in logs. The mean close-to-close log return is taken out of the gap. Prices are rebuilt from the source's first bar.

| Method | What happens to the days | Volume and open interest |
| --- | --- | --- |
| `shuffle` | Drawn at random with replacement (D49) | Move with their day |
| `sign_flip` | Stay in place; each is mirrored with probability one half | Stay in place |
| `gaussian` | Replaced by a random walk: independent normal gap and open-to-close moves, variances in the source's proportion and adding up to its close-to-close variance; high and low drawn from the distributions of a Brownian path's maximum and minimum | Stay in place |

Paths are independent across instruments, methods and path numbers; the seed of a path depends on the root seed, the method, the instrument's name and the path number. Because it is the log mean that is set to zero, the mean simple return stays at about half the variance: holding the index has an annual Sharpe of about +0.08 (NIFTY 50) and +0.12 (NIFTY BANK) on these paths.

## 6. Backtester

### 6.1 Timeline

For signal bar *t* and each instrument:

1. Indicators use data up to and including the close of *t*.
2. Entry/exit conditions are evaluated on *t*.
3. The target position for *t+1* is set.
4. The position changes at the open of *t+1*; cost is charged on the traded notional at that open.
5. Daily return of day *t+1* = position-weighted return, with the open-to-close leg for a newly opened position and the close-to-open leg for one being closed.

In detail, as implemented in `backtest/engine.py`:

- A day held throughout earns position × close-to-close return. A short position is therefore kept at full notional from day to day; that rebalancing is not charged.
- On the day of a flip the two legs are compounded: (1 + old position × gap)(1 + new position × open-to-close) − 1.
- Costs are subtracted from the day's return as a fraction of notional.
- The first bar of a series has no previous close; its benchmark return (§6.7) is 0.
- A return that is not a finite number makes the result `status = error`.

Positions are −1, 0 or +1 times full notional. No leverage, no pyramiding, no partial sizing.

### 6.2 State machine

Flat → Long on `entry`. Long → Flat on `exit` or any risk exit. For `long_short`: Flat → Short on `short_entry`; Short → Flat on `short_exit` or a risk exit. If entry and exit are both true on the same bar, exit wins. If the other side wants to enter on the bar that closes a position, it is opened at the same open (D54). If both entries are true on the same bar, neither is taken (D53). Stock instruments ignore short conditions (D14), which is recorded in the trial as `direction_applied`.

The state machine is the only non-vectorised part; it is a plain Python loop over precomputed boolean arrays, which is fast enough without compiling it (section 14).

### 6.3 Warm-up and eras

Indicators are computed on all available history before the era's IS start, but on nothing up to and including an unadjusted price break (D47, `data.breaks.history_start`), so the first IS day already has valid values. Where that history is too short, the strategy stays flat until every operand has a value; it gets `status = not_applicable` if none has one by the end of the IS window (D52). Positions are flattened at the IS/OOS boundary; OOS starts flat. An instrument enters an era only if it has bars for the full IS window and no price break in the IS or OOS window (D47, `data.breaks.break_in_era`).

### 6.4 Parameter sensitivity

For each trial, perturbed variants of the spec (`STRATEGY_SPEC.md` §7) are backtested in-sample only. `param_sensitivity` = standard deviation of IS Sharpe across the variants (`ddof = 1`, annualised). A variant that never trades counts as Sharpe 0, one that is not applicable is left out, and the value is null if the strategy itself is not `ok` or fewer than two variants are left (D57). Variants are not trials and are not written to the trial log. This step is the costliest part of a run and can be disabled with `backtest.param_sensitivity: false` for exploratory runs.

### 6.5 Costs

Costs are computed from component rates per side, not from a single hand-typed total. Profiles are in `CONFIG.md` §6. Profile `none` gives the costs-off results. Stocks pay the delivery rates; indices and futures the futures rates. Each day is charged, as a fraction of notional, for what is traded at its open (a flip trades twice the notional) and for the roll cost if a position is held (D55). The brokerage cap in rupees uses the assumed notional of the config at every price level.

### 6.6 Sharpe

`sharpe = mean(r) / std(r, ddof=1) * sqrt(252)` on daily returns including flat days, with risk-free 0 (D22). If the strategy never trades in a window, that window's Sharpe is null; `status = no_trades` refers to the IS window (D53). Sharpe is also null where there are trades but no variance.

### 6.7 Exposure and excess Sharpe (D24)

Computed separately for the IS and OOS windows:

- `exposure` = mean of the daily position (−1, 0, +1) over the window.
- Benchmark return `b_t` = the instrument's close-to-close simple return, with no costs.
- Excess return `e_t = r_t − exposure · b_t`, where `r_t` is the strategy's net daily return.
- `excess_sharpe = mean(e) / std(e, ddof=1) * sqrt(252)`. Null wherever Sharpe is null.

Excess Sharpe asks whether the strategy's timing added anything over holding the same average position. It defines the primary failure label. Selection of best-of-N winners still uses raw `is_sharpe`.

### 6.8 Other summary statistics (D37)

Computed per window by `alphaillusion.metrics`:

| Column | Definition |
| --- | --- |
| `*_return_ann` | `mean(r) * 252` (arithmetic; the Sharpe numerator) |
| `*_vol_ann` | `std(r, ddof=1) * sqrt(252)` |
| `is_skew` | `m3 / m2^1.5`, population moments |
| `is_kurt` | `m4 / m2^2`, population moments; raw, normal = 3 |
| `*_max_dd` | Largest peak-to-trough fall of the compounded equity curve starting at 1, as a positive fraction |
| `is_turnover` | `mean(abs(change in position)) * 252`, the window starting flat; a flip counts 2 |

A statistic that is undefined (fewer than two observations, or no variation in the series) is null.

## 7. Metrics

All functions take plain arrays and return plain numbers or small dataframes. Each cites its source in the docstring and is tested against that source (`TESTING.md` §5).

| Metric | Definition | Source |
| --- | --- | --- |
| Expected maximum Sharpe | `E[max] ≈ σ · ((1−γ)·Φ⁻¹(1 − 1/N) + γ·Φ⁻¹(1 − 1/(N·e)))`, γ = Euler–Mascheroni, σ = std of trial Sharpes | Bailey & López de Prado (2014) |
| Upper bound | `√(2·ln N)` for unit-variance trials | Same |
| PSR | `Φ((SR − SR*)·√(T−1) / √(1 − γ₃·SR + (γ₄−1)/4·SR²))`, non-annualised SR | Bailey & López de Prado (2012) |
| DSR | PSR with `SR* = E[max]` given N (or N_eff) trials | Bailey & López de Prado (2014) |
| PBO | CSCV: split T into S blocks, form all S/2-block training sets, rank the IS-best strategy OOS, logit of relative rank; PBO = share of logits ≤ 0 | Bailey, Borwein, López de Prado & Zhu (2017) |
| MinBTL | Minimum years of backtest so that E[max] of N skill-less trials stays below a target Sharpe: `(E[max_N] / target)²` with unit-variance `E[max_N]` and an annualised target; bounded above by `2·ln N / target²` | Bailey et al. (2014), Eq. (6) |
| SPA | Test that the best strategy does not beat the benchmark (zero), stationary bootstrap | Hansen (2005) |
| N_eff | `(Σλ)² / Σλ²` on eigenvalues of the IS return correlation matrix, which equals `N² / (N + Σ_{i≠j} r²)`; each off-diagonal `r²` is replaced by its adjusted value `1 − (1 − r²)(T − 1)/(T − 2)` to remove the finite-sample bias, and the uncorrected value is reported beside it. Robustness: number of clusters from average-linkage clustering on `1 − r`, cut at average correlation 0.5. Flat strategies are left out (D12, D39) | — |
| Best-of-N curve | For each N on a log grid: draw B subsets of size N from the pool without replacement, pick the eligible strategy with the highest IS Sharpe, record its IS and OOS Sharpe and excess Sharpe; report median and 5–95% band. N values above one tenth of the pool being drawn from are dropped (D29) | — |

DSR is reported twice: with N = raw trial count and with N = N_eff. The gap between them is a result. Every Sharpe ratio inside the expected maximum, PSR and DSR is per period, and so is the spread of the trials' Sharpe ratios; T is the number of return observations. The expected maximum is the published large-N approximation: it accepts a fractional N, is zero for one trial and is floored at zero (D40).

**PBO details (D38).** Blocks are consecutive and equal; if T is not a multiple of S the earliest `T mod S` rows are dropped. A strategy with no variation on a half has Sharpe 0 there. The procedure is Algorithm 2.3 of the paper and the estimator is its section 3.1, which counts logits up to and including 0; the paper's formal Eq. (2.2) says rank < N/2, which differs only when the winner sits at the middle of the ranking, so by about 1/N. Relative rank is `rank / (N + 1)` with rank 1 the worst and ties sharing their average rank; a tie for in-sample best goes to the lowest column index. The implementation never revisits the rows: it keeps per-block sums and takes matrix products with the block-membership matrix, and it uses the fact that each combination's two halves are those of its mirror image with the roles swapped. Measured on the development machine, S = 16 and 1,480 rows: 0.9 s for 1,000 strategies, 8.4 s for 9,000.

**SPA details (D41).** The relative performance of a strategy is its daily return (benchmark zero). The statistic is the largest studentised mean, floored at zero; each mean's variance uses the closed-form stationary-bootstrap estimator of Hansen (2005), page 18. Resamples are drawn with restart probability `1 / mean_block` and wrap from the last day to the first. Three p-values are computed from the same resamples, differing in how the null is imposed: consistent (reported), lower and upper. Flat strategies are left out and counted. The resampled means are computed as products of a count matrix with the return matrix, in chunks; restart decisions and start days use separate random streams, so the result does not depend on chunk size. Measured on the development machine: 5.7 s for 9,000 strategies, 1,500 days and 5,000 resamples.

**Best-of-N details (D42).** Ineligible trials take a place in a subset but cannot win (D21); a subset with no eligible trial has no winner, is left out of the percentiles and is counted. A winner whose OOS Sharpe or excess Sharpe is undefined, because it never traded out of sample, counts as 0 and is counted. Equal IS Sharpe: the earlier row of the trial log wins. Each draw uses one random ordering of the pool for every N, so its subsets are nested and a draw's winning IS Sharpe never falls as N grows; each subset alone is still a uniform random subset. Percentiles interpolate linearly. Measured on the development machine: 1.6 s for a pool of 50,000, the full N grid and 1,000 draws.

**Cluster bootstrap details (D42).** Each draw picks as many clusters as the data has, with replacement and equal probability, and holds every row of each picked cluster. The interval is the 95% percentile interval (`metrics.bootstrap.level`): from the 2.5th to the 97.5th percentile of the statistic over the draws. Draws on which the statistic is undefined are left out and counted. Fewer than two clusters is an error.

**Intervals (D29).** The 5–95% band of a best-of-N curve describes variation across subsets, not sampling uncertainty about the market. Confidence intervals for the IS–OOS gap and for detector AUC come from a cluster bootstrap that resamples whole (instrument, era) clusters; on signal-free data the cluster is the synthetic path. Index-level results (two correlated instruments) are reported as point values without intervals.

## 8. Experiments

Each experiment is a module in `runner/experiments/` with a named config.

| # | Inputs | Procedure | Outputs |
| --- | --- | --- | --- |
| E1 | Grid and LLM pools; signal-free data | Best-of-N curve of IS and OOS Sharpe vs N; overlay the expected-max formula and the √(2·ln N) bound | Fig 1 |
| E2 | Same pools; real index and stock data | Same sweep per instrument; summary across instruments | Fig 2, Table 1 |
| E3 | Grid pool vs LLM pool, subsampled to equal N | Best-of-N Sharpe against the expected-maximum formula at raw N and at N_eff (H3a); N_eff ratio (H3b); PBO, DSR (raw and N_eff); complexity distributions, descriptive only (D26) | Fig 3, Table 2 |
| E4 | LLM pool split by cell | IS–OOS gap, validity rate, N_eff per raw N, duplicate rate, dispersion of trial Sharpes, complexity (descriptive) per model, style, temperature; plain vs guardrailed paired by prompt | Fig 4 |
| E5 | Trial logs from E2–E4 | Train and evaluate detector vs three single-feature baselines (D30) | Table 3, Fig 5 |
| R | As above | Cost levels, minute bars, alternative split dates, the two robustness labels (D24), free-code subset, with/without `min_is_trades`, N_eff by clustering, `sign_flip` data (D28), named vs instrument-blind prompt pools (D32), detector with complexity features (D26) | Appendix |

Development runs use eras E-A to E-C. The final run uses E-H once.

## 9. LLM generator

1. **Plan.** Expand config into cells; for each cell, a list of (prompt_id, sample index) work items until `per_cell` items are scheduled. Prompts are cycled evenly.
2. **Call.** One call returns one strategy. Calls within a cell are independent; nothing from earlier outputs or backtests is fed back (D15, D16).
3. **Log.** Write the call to `llm_calls.jsonl` before parsing.
4. **Parse and validate.** Extract JSON; run two-stage validation; record reasons.
5. **Store.** Append to `strategies.parquet` whether valid or not.

**Instrument-blind sub-pool (D32).** A separate pool is generated from the blind twins of the prompt bank, at the plain style and one temperature, with the same pipeline. It is backtested like any other pool and compared with the matching named cell in robustness set R.

Resumability: work items are keyed by (cell, prompt_id, sample index). Completed keys are skipped on restart. A budget guard stops scheduling when estimated spend reaches `llm.budget_usd`.

Provider adapters implement one interface (`API.md` §1.5). Structured-output modes are off for every provider in the main pool (D31): the schema is given in the system prompt and the response is parsed from text. The setting is still logged per call, and config validation rejects a pool whose models differ in it. Where a provider reports a model version in the response, it is compared with the pinned one and a mismatch fails the call.

## 10. Detector

- **Population:** top 5% by IS Sharpe within each (pool, instrument, era), eligible trials only (D17).
- **Features:** `is_trades`, `is_turnover`, `param_sensitivity`, `is_sharpe`, `is_skew`, `is_kurt`, `is_max_dd`, generator type (one-hot). Complexity measures are not in the primary set (D26); a secondary model adding `n_params`, `n_indicators` and `n_conditions` is reported under robustness.
- **Label:** primary `oos_excess_sharpe <= 0` (D24); robustness `oos_sharpe <= 0` and `oos_sharpe < 0.5 * is_sharpe`.
- **Splits:** time-based (train E-A + E-B, validate E-C, test E-H) and instrument-based (grouped K-fold by instrument within development eras). A unit test fails if any split function shuffles rows without a group or time key.
- **Models:** L2 logistic regression on standardised features; depth-3 decision tree. Baselines: three single-feature logistic regressions, on DSR, on `is_sharpe` and on `is_trades` (D30).
- **Evaluation:** ROC AUC with cluster-bootstrap confidence interval (clusters are (instrument, era); D29), Brier score, reliability curve, coefficients / permutation importance.

Feature scalers are fitted on the training split only.

## 11. Holdout guard

- Holdout bars are stored under `artifacts/data/holdout/`.
- `data.store.load_bars()` never reads that directory. Only `data.holdout.load_bars_with_holdout()` does, and it requires a `HoldoutToken`. (`alpha data freeze` writes the directory and `alpha data verify` hashes its files.) A test lists the modules that may use the token or this function.
- The raw responses under `artifacts/data/raw/` include the holdout period. Only the data checks and the freeze read them, through `read_raw_bars()`; no analysis code may, and the coding agent does not open them.
- The boundary is enforced on both sides of the development files: the writer refuses any row on or after `holdout_start`, and the reader filters on it whatever the file holds. The date is read from `configs/base.yaml`, so an experiment config cannot move it.
- A `HoldoutToken` is issued only by `alpha holdout run`, which checks: `docs/PREREGISTRATION.md` is committed and marked final (its status line begins `Status: **FINAL**`); the working tree is clean, untracked files included; `holdout_ledger.json` does not exist.
- On issue, the ledger is written with timestamp, git commit, pre-registration hash (of the committed file), run ID and the SHA-256 of the token's random secret. A second attempt fails. The secret itself is never stored, so a token cannot be rebuilt from the ledger and ends with its run. It affects no result, so it is not derived from the root seed.
- Because the ledger is written before the run, a crash during the run uses up the holdout. What happens then is open (Q9 in `PROGRESS.md`) and must be settled before M6.8.
- The REST service has no code path that takes a token. It serves E-H results only by reading a completed run.

This is a guard against mistakes, not against a determined user. The ledger and the git history are the evidence.

## 12. Reproducibility

- One root seed per run. Component seeds are derived with `numpy.random.SeedSequence(root).spawn()` in a fixed order; no global RNG.
- `run.json` stores git commit, dirty flag, data manifest hash, pool IDs, package lockfile hash and seeds. Runs from a dirty tree are marked and excluded from the figure pipeline.
- Parquet writes use a fixed row order and compression so identical inputs give byte-identical files where the format allows; where it does not, equality is checked on content hashes of the data.
- LLM outputs are not reproducible by re-calling the API. Reproducibility for the LLM arm means: the archived pool is the input.

## 13. Error handling and logging

- Structured logs (JSON lines) per run under the run directory; human-readable to the console.
- A failing trial is recorded with `status = error` and the run continues. A run fails only on infrastructure errors (missing data, schema mismatch, disk).
- Secrets are redacted by the logger; a test asserts that no configured secret value appears in any artifact.

## 14. Performance

Indicators are computed once per (instrument, indicator type, parameters) and cached within a run, since many strategies share them. Trials are parallelised across processes by instrument: the runner gives each process one instrument and all its specs, so that the cache is shared. `run_many` can also divide the specs of one instrument over processes, which is seldom worth it. Returns matrices are `float32`. PBO with S = 16 evaluates 12,870 combinations and is vectorised over strategies (timings in section 7).

Measured for NFR-4 on 2026-12-17, on a 12-core laptop: 10,000 strategies of the grid in section 8 of `STRATEGY_SPEC.md`, on one instrument with 3,700 made-up daily bars and an era of 1,975 days. One process takes 8.4 s, or 0.8 ms per trial; the target is 10 minutes. Four processes take 6.8 s and twelve 8.2 s, because starting them and sending the results back costs what they save. Called one by one, without a shared cache, `run_backtest` takes 1.5 ms per trial. Parameter sensitivity takes about 11 ms per strategy of that grid, which has 7 variants on average: some 2 minutes for 10,000.
