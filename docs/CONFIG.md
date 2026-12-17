# CONFIG — Configuration Reference

## 1. Principles

- **Secrets in `.env`, everything else in YAML.** Secrets never appear in YAML, logs or artifacts.
- **Config is validated on load** by pydantic models in `alphaillusion/config/`. Unknown keys are errors.
- **Every run stores its fully resolved config** as `config.resolved.yaml`. IDs are derived from it.
- **No behaviour-changing environment variables** other than the secrets and `ALPHA_ARTIFACTS_DIR`.

## 2. Files

```
.env                      # secrets, git-ignored
.env.example              # committed template, no values
configs/
  base.yaml               # shared defaults: data, splits, backtest, selection, metrics
  costs.yaml              # cost profiles
  grid.yaml               # grid families and ranges
  llm.yaml                # models, temperatures, prompt bank, budget
  experiments/
    e1_signal_free.yaml
    e2_indian_data.yaml
    e3_grid_vs_llm.yaml
    e4_model_prompt_temp.yaml
    e5_detector.yaml
    robustness.yaml
    holdout_final.yaml
```

An experiment config names the files it extends and overrides keys:

```yaml
extends: [base.yaml, costs.yaml]
experiment: e3_grid_vs_llm
seed: 20261209
pools: { grid: grid-main, llm: llm-pilot }
```

Merge rules:

- Files in `extends` are merged in the order listed; a later file overrides an earlier one, and the extending file overrides them all. An extended file may itself use `extends`; a cycle is an error.
- Mappings merge key by key, recursively. Any other value, a list included, is replaced whole.
- `extends` paths are relative to the config root: the nearest ancestor directory named `configs`.
- A key that appears twice in one mapping is an error.
- The top-level keys of an experiment file are `extends`, `experiment` (one of the seven file names above, without `.yaml`), `seed` (required when `experiment` is set) and `pools`. Keys specific to one experiment are added by the task that builds it.

## 3. Secrets (`.env`)

| Variable | Purpose |
| --- | --- |
| `KITE_API_KEY` | Kite Connect app key |
| `KITE_API_SECRET` | Kite Connect app secret |
| `ANTHROPIC_API_KEY` | Claude API |
| `OPENAI_API_KEY` | GPT API |
| `GOOGLE_API_KEY` | Gemini API |
| `ALPHA_ARTIFACTS_DIR` | Optional; default `./artifacts` |

The Kite access token is short-lived and is stored in `artifacts/.kite_session.json` (git-ignored, file mode 600), not in `.env`. See `BROKER_Zerodha.md` §3.

## 4. `base.yaml`

### `data`

| Key | Default | Meaning |
| --- | --- | --- |
| `data.source` | `kite` | Adapter name |
| `data.start` | `2010-01-01` | First bar requested |
| `data.freeze_date` | `2026-11-30` | Last bar requested; fixed at first fetch |
| `data.intervals` | `[day]` | `minute` is added for robustness |
| `data.minute_start` | `2021-01-01` | First minute bar requested |
| `data.universe.indices` | `[NIFTY 50, NIFTY BANK]` | Index instruments |
| `data.universe.stocks` | `nifty100` | Resolved to a symbol list file at freeze |
| `data.universe.stocks_file` | `configs/universe/nifty100_<freeze_date>.csv` | Constituents as of the freeze: `#` lines with source, retrieval date and SHA-256, then NSE's CSV unchanged. If omitted, it is derived from `stocks` and `freeze_date` |
| `data.universe.futures` | `[NIFTY, BANKNIFTY]` | Continuous futures, daily only |
| `data.checks.max_missing_days` | `0` | Per instrument, against the trading calendar |
| `data.checks.allow_zero_volume` | `[indices]` | Classes exempt from the zero-volume check |
| `data.calendar_file` | `configs/calendar/nse_holidays.csv` | Weekdays without trading (`closed`) and special sessions (`session`), each with its source; a `# covers:` line gives the complete range |
| `data.listed_from` | `{MAZDOCK: 2020-10-12}` | First trading day of an instrument for which the source has earlier rows; those rows are left out by the data checks and the freeze (D43) |
| `data.keep_first_bar` | `{NIFTY BANK: [2015-08-10]}` | Days with several daily bars on which the freeze keeps the earliest instead of the latest (D44, D45) |
| `data.price_breaks` | six stocks, see `configs/base.yaml` | Days on which prices jump because a demerger was not adjusted for. The stock is left out of eras that contain one, and no earlier bars are used for warm-up (D47) |

### `kite`

| Key | Default | Meaning |
| --- | --- | --- |
| `kite.base_url` | `https://api.kite.trade` | API root; `https` and no path |
| `kite.redirect_port` | `8765` | Local port for the login callback |
| `kite.requests_per_second` | `2.5` | Kept below the documented limit of 3 |
| `kite.max_days_per_request` | `{day: 2000, minute: 60}` | Per-request span; halved automatically on an "exceeds max limit" error |
| `kite.max_attempts` | `5` | Retries on 429, 5xx and network errors |

### `splits`

| Key | Default | Meaning |
| --- | --- | --- |
| `splits.holdout_start` | `2024-12-01` | Start of holdout; bars from here go to `data/holdout/` |
| `splits.eras` | see below | Era definitions (D13) |
| `splits.dev_eras` | `[E-A, E-B, E-C]` | Eras used in development runs |
| `splits.holdout_era` | `E-H` | Era used by the final run |

```yaml
splits:
  eras:
    E-A: { is: [2010-01-01, 2015-12-31], oos: [2016-01-01, 2017-12-31] }
    E-B: { is: [2014-01-01, 2019-12-31], oos: [2020-01-01, 2021-12-31] }
    E-C: { is: [2017-01-01, 2022-12-31], oos: [2023-01-01, 2024-11-30] }
    E-H: { is: [2019-01-01, 2024-11-30], oos: [2024-12-01, 2026-11-30] }
```

Validation rules: no development era may include a date on or after `holdout_start`; the holdout era is never a development era; the holdout era's OOS window starts on or after `holdout_start`; `holdout_start` lies after `data.start` and not after `data.freeze_date`; in every era the OOS window starts after the IS window ends.

### `backtest`

| Key | Default | Meaning |
| --- | --- | --- |
| `backtest.fill` | `next_open` | Only supported value in v1 |
| `backtest.index_series` | `spot` | `spot` or `continuous_futures` (D11) |
| `backtest.stock_direction` | `long_flat` | Stocks ignore short conditions (D14) |
| `backtest.index_direction` | `as_spec` | Index strategies may short |
| `backtest.cost_profiles` | `[realistic, none]` | Profiles to run for every trial |
| `backtest.param_sensitivity` | `true` | Compute the sensitivity feature |
| `backtest.perturbation_pct` | `10` | Size of each parameter perturbation |
| `backtest.risk_free_rate` | `0.0` | Annual, for Sharpe (D22) |
| `backtest.annualisation` | `252` | Trading days per year |
| `backtest.workers` | `0` | Processes; 0 = number of cores |

### `synth`

| Key | Default | Meaning |
| --- | --- | --- |
| `synth.methods` | `[shuffle, gaussian, sign_flip]` | D18, D28; `shuffle` is primary |
| `synth.n_paths` | `20` | Independent synthetic paths per instrument |
| `synth.instruments` | `[NIFTY 50, NIFTY BANK]` | Real series each path is matched to |
| `synth.seed` | `7` | Root seed for synthetic data |

### `selection`

| Key | Default | Meaning |
| --- | --- | --- |
| `selection.min_is_trades` | `10` | Eligibility as best-of-N winner (D21) |
| `selection.n_grid` | `[1, 2, 5, 10, 20, 50, 100, 200, 500, 1000, 2000, 5000]` | N values for best-of-N curves, subject to `max_n_fraction` |
| `selection.max_n_fraction` | `0.1` | N values above this fraction of the pool being drawn from are dropped (D29) |
| `selection.bootstrap_draws` | `1000` | Subsets drawn per N |

### `metrics`

| Key | Default | Meaning |
| --- | --- | --- |
| `metrics.pbo.blocks` | `16` | S in CSCV |
| `metrics.spa.bootstrap` | `5000` | Stationary bootstrap replications |
| `metrics.spa.mean_block` | `10` | Mean block length in days |
| `metrics.neff.method` | `participation_ratio` | The corrected participation ratio; or `clustering` (D12, D39) |
| `metrics.neff.cluster_threshold` | `0.5` | Clustering method only: clusters merge while their average correlation is at least this; strictly between 0 and 1 (D39) |
| `metrics.minbtl.target_sharpe` | `1.0` | Annualised |
| `metrics.bootstrap.cluster` | `[instrument, era]` | Cluster keys for confidence intervals; the synthetic path on signal-free data (D29) |
| `metrics.bootstrap.draws` | `2000` | Cluster-bootstrap replications for the IS–OOS gap |
| `metrics.bootstrap.level` | `0.95` | Confidence level of every cluster-bootstrap interval, the detector's AUC intervals included; percentile method (D42) |

### `detector`

| Key | Default | Meaning |
| --- | --- | --- |
| `detector.population_top_pct` | `5` | D17 |
| `detector.label.primary` | `oos_excess_sharpe_le_0` | D24 |
| `detector.label.robustness` | `[oos_sharpe_le_0, oos_lt_half_is]` | D24 (D9's labels) |
| `detector.splits.time` | `{train: [E-A, E-B], validate: [E-C], test: [E-H]}` | Time-based split |
| `detector.splits.instrument_folds` | `5` | Grouped K-fold |
| `detector.models` | `[logistic_l2, tree_depth3]` | |
| `detector.baselines` | `[dsr_only, is_sharpe_only, is_trades_only]` | Single-feature baselines (D30) |
| `detector.robustness_models` | `[logistic_l2_complexity]` | Primary features plus the complexity measures (D26) |
| `detector.bootstrap` | `2000` | For AUC confidence intervals |
| `detector.bootstrap_cluster` | `[instrument, era]` | Whole clusters are resampled (D29) |

## 5. `llm.yaml`

```yaml
llm:
  budget_usd: 150            # hard stop for one generation command
  per_cell: 500              # D10 pilot size
  temperatures: [0.2, 0.7, 1.0]
  prompt_styles: [plain, guardrailed]
  max_output_tokens: 1500
  concurrency: 4
  transport_retries: 1       # no content feedback, D16
  models:
    - { provider: anthropic, model: "<pin at pilot>", structured_output: false, training_cutoff: "<enter at pilot>" }
    - { provider: openai,    model: "<pin at pilot>", structured_output: false, training_cutoff: "<enter at pilot>" }
    - { provider: google,    model: "<pin at pilot>", structured_output: false, training_cutoff: "<enter at pilot>" }
  prompt_bank: prompts/novice_v1.yaml
  guardrail_text: prompts/guardrail_v1.md
  system_prompt: prompts/system_v1.md
  leakage_check:             # D32: instrument-blind sub-pool, generated as its own pool
    enabled: true
    per_model: 500
    temperature: 0.7
    prompt_style: plain
    prompt_bank: prompts/novice_blind_v1.yaml
  free_code:
    enabled: false
    per_cell: 50
    timeout_s: 20
    memory_mb: 512
```

Notes:

- `model` must be a dated or otherwise immutable version string, never an alias such as "latest". Config validation rejects the placeholder. The committed file keeps its placeholders until the pilot, so this check runs when a generation command starts (`LLMConfig.require_pinned()`), not when the file is merely loaded.
- `structured_output` must be the same for every model in a pool; config validation rejects a mixed setting. The main pool uses `false` (D31).
- `training_cutoff` is the provider's stated cutoff, entered by hand from its documentation at pilot time with the date noted, and copied into `pool.json` (D32). Config validation rejects the placeholder.
- `budget_usd` uses per-model prices from `configs/llm_prices.yaml`, entered by hand from the providers' pricing pages at pilot time with the date noted.
- Before the pilot, `alpha gen probe` sends one request per model and temperature to confirm the model accepts the temperature and structured-output settings. Some models fix or ignore temperature; a model that does is recorded in `DECISIONS.md` and the design adjusted.

### Prompt bank format (`prompts/novice_v1.yaml`)

```yaml
version: 1
prompts:
  - id: p001
    text: "Make me a trading strategy for Nifty that makes good money."
    instrument_class: index
  - id: p002
    text: "I want a simple strategy to buy stocks when they are cheap and sell when they go up."
    instrument_class: stock
```

The guardrailed style appends `guardrail_text` to the same prompt. Nothing else differs between styles.

`prompts/novice_blind_v1.yaml` has the same format and the same prompt ids. Each text is the named prompt with market and instrument names replaced by generic terms ("Nifty" becomes "a stock index"); nothing else differs (D32).

## 6. `costs.yaml`

Rates are fractions of traded notional per side. Values are taken from Zerodha's published charges, checked on 2026-12-09; re-check before the final run.

```yaml
costs:
  profiles:
    none: { enabled: false }

    realistic:
      equity_delivery:        # stocks, held overnight
        brokerage: 0.0
        stt: { buy: 0.001, sell: 0.001 }          # 0.1% both sides
        exchange_txn: 0.0000307                   # NSE 0.00307%
        sebi: 0.000001                            # Rs 10 per crore
        stamp: { buy: 0.00015, sell: 0.0 }        # 0.015% buy side
        gst_rate: 0.18                            # on brokerage + sebi + exchange_txn
        slippage_bps: 5
      index_futures:
        brokerage: { rate: 0.0003, cap_inr: 20, assumed_notional_inr: 1500000 }
        stt: { buy: 0.0, sell: 0.0005 }           # 0.05% sell side
        exchange_txn: 0.0000183                   # NSE 0.00183%
        sebi: 0.000001
        stamp: { buy: 0.00002, sell: 0.0 }        # 0.002% buy side
        gst_rate: 0.18
        slippage_bps: 2
        roll_cost_bps_per_month: 2                # applied while a position is held, D11

    low:  { inherit: realistic, slippage_multiplier: 0.5 }
    high: { inherit: realistic, slippage_multiplier: 3.0 }
```

For orientation only: before slippage, equity delivery works out to roughly 11.9 bps on the buy side and 10.4 bps on the sell side. The code computes totals from components; these figures are a sanity check, not an input.

Assumptions to state in the paper: slippage, roll cost and the assumed futures notional are modelling choices, not published charges; flat per-sale depository charges on delivery trades are ignored.

## 7. `grid.yaml`

```yaml
grid:
  seed: 11
  target_size: 9000          # matched to the LLM pilot's valid-strategy count after the pilot
  sampling: random           # random draw from the full grid, without replacement
  families:                  # range: [first, last, step], both ends included
    sma_cross:   { fast: { range: [5, 50, 5] }, slow: { range: [60, 300, 10] } }                    # 10 x 25 = 250
    ema_cross:   { fast: { range: [5, 50, 5] }, slow: { range: [60, 300, 10] } }                    # 250
    price_vs_ma: { period: { range: [5, 400, 5] } }                                                 # 80
    rsi_revert:  { period: [2, 3, 5, 7, 9, 14, 21, 28], entry: { range: [10, 40, 5] }, exit: { range: [50, 80, 5] } }   # 8 x 7 x 7 = 392
    bb_revert:   { period: { range: [10, 100, 5] }, k: { range: [1.0, 3.0, 0.25] } }                # 19 x 9 = 171
    donchian:    { entry: { range: [10, 200, 10] }, exit: { range: [5, 100, 5] } }                  # 20 x 20 = 400
    roc_mom:     { period: { range: [5, 250, 5] }, threshold: [0, 1, 2, 3, 5, 7.5, 10, 15] }        # 50 x 8 = 400
    macd_cross:  { fast: { range: [6, 20, 2] }, slow: { range: [22, 50, 4] }, signal: { range: [5, 15, 2] } }   # 8 x 8 x 6 = 384
  risk_overlay:              # crossed with every base combination: 3 x 2 = 6
    stop_loss_pct: [null, 5, 10]
    max_holding_days: [null, 20]
```

Size (D23): 2,327 base combinations × 6 risk overlays = 13,962 strategies; the pool is a seeded random draw of `target_size` from them. Combinations that are not valid specs are left out before the draw and counted in `pool.json`; the documented grid has none. T-G1 asserts the full-grid count. If `target_size` is later raised above the full grid, ranges are widened in config and the change noted in `DECISIONS.md`. Equal-N comparison in E3 subsamples the larger pool to the smaller.

## 8. `api` and `web`

| Key | Default | Meaning |
| --- | --- | --- |
| `api.host` | `127.0.0.1` | Bound to localhost only |
| `api.port` | `8000` | |
| `api.cors_origins` | `[http://localhost:5173]` | Vite dev server |
| `api.max_page_size` | `500` | Rows per page |
| `api.allow_run_start` | `true` | Enables `POST /runs` for development experiments (D20) |
| `VITE_API_BASE` (web `.env`) | `http://127.0.0.1:8000/api/v1` | Dashboard's API base URL |

## 9. Changing configuration safely

- Changing anything under `data`, `splits` or `costs` after the first real run invalidates comparisons; record the reason in `DECISIONS.md`.
- Changing `splits.holdout_start` after the data freeze requires re-running `alpha data freeze`, which refuses if the holdout ledger exists.
- After `PREREGISTRATION.md` is finalised, the keys it lists are locked: the holdout run compares the resolved config against the hashes recorded there.
