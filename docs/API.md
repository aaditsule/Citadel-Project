# API — Internal Python API and REST Service

Part 1 defines the Python interfaces between components. Part 2 defines the local REST service the dashboard uses. Part 3 lists the CLI, which is the primary way to run the pipeline.

Signatures are contracts: the agent may add private helpers but must not change these without updating this file.

---

## Part 1 — Internal Python API

### 1.1 Data layer (`alphaillusion.data`)

```python
class Instrument(BaseModel):
    symbol: str                      # e.g. "NIFTY 50", "RELIANCE", "NIFTY-FUT"; also a file name
    kind: Literal["index", "stock", "future"]
    exchange: str
    source_ref: dict                 # adapter-specific, e.g. {"instrument_token": 256265}

class DataSource(Protocol):
    name: str
    def list_instruments(self, universe: UniverseConfig) -> list[Instrument]: ...
    def fetch_bars(self, instrument: Instrument, interval: Interval,
                   start: date, end: date) -> pd.DataFrame: ...   # columns per SDD 5.1;
                                                                  # both ends inclusive

# bars.py
def normalise_bars(bars: pd.DataFrame) -> pd.DataFrame
    # Canonical SDD 5.1 form, or BarSchemaError. Checks structure, not plausibility.
```

```python
# kite.py: the only module that knows Kite's formats. Two GET requests, no order code.
class KiteClient:
    def __init__(self, config: KiteConfig, *, api_key: SecretStr, session: KiteSession)
    def instrument_master(self, exchange: str | None = None) -> bytes      # CSV, verbatim
    def candles(self, instrument_token: int, interval: Interval, start: date, end: date, *,
                continuous: bool = False, oi: bool = False) -> list[CandlePage]
        # CandlePage: start, end, body (verbatim). Several pages if the span was halved.
    # Errors, all KiteError: KiteInputError (400), KiteSessionExpiredError (403 or expired),
    # KiteUnavailableError (retries used up), KiteResponseError (anything undocumented).
```

```python
# kite_format.py: pure parsing
def parse_candles(body: bytes) -> pd.DataFrame                      # rows as received, ts in IST
def resolve_instruments(master: bytes, universe: UniverseConfig, stocks: Sequence[str],
                        today: date) -> list[Instrument]
    # InstrumentResolutionError names everything without exactly one match.

# universe.py
def load_stock_list(path: Path) -> StockList    # symbols, source, retrieved, sha256 (checked)
```

```python
# kite_fetch.py
class KiteFetcher:
    def __init__(self, client: KiteClient, data: DataConfig, kite: KiteConfig, data_dir: Path,
                 *, say: Callable[[str], None])
    def run(self, interval: Interval = "day", *, refetch: bool = False) -> FetchReport
def read_raw_bars(raw_dir: Path, symbol: str, interval: Interval,
                  start: date, end: date) -> RawBars          # bars, duplicates_dropped
    # Holdout period included: for the data checks and the freeze only. RawDataError if
    # any day was not fetched or any file was altered.
class KiteDataSource                                          # the DataSource for Kite
```

```python
# kite_login.py
def login(config: KiteConfig, env: EnvSettings, *, say: Callable[[str], None]) -> KiteSession
    # The whole browser login; stores the session. KiteLoginError on any failure.
def load_session(artifacts_dir: Path) -> KiteSession
    # KiteSessionExpiredError ("run `alpha data login`") if missing or damaged.
```

```python
# store.py
def load_bars(symbol: str, interval: Interval = "day",
              start: date | None = None, end: date | None = None,
              dataset: str = "real") -> pd.DataFrame
    # Never returns rows on or after splits.holdout_start. dataset may be "synth:<synth_id>-p<path>"
    # (daily only). start and end are both inclusive. FileNotFoundError if not stored.

@dataclass(frozen=True)
class BarStore:                                      # load_bars uses default_store()
    artifacts_dir: Path
    holdout_start: date
    def load_bars(...) -> pd.DataFrame               # same arguments as the function
    def write_dev_bars(self, symbol: str, interval: Interval, bars: pd.DataFrame) -> Path
        # HoldoutBoundaryError if any row is on or after holdout_start; nothing is written.

def default_store() -> BarStore
    # ALPHA_ARTIFACTS_DIR, and holdout_start from configs/base.yaml (never an experiment file).

# holdout.py
def guard_state(repo: Path, artifacts_dir: Path) -> GuardState
    # prereg_committed, prereg_final, tree_clean, git_commit, prereg_sha256, ledger;
    # .obstacles lists why the final run would be refused.
def issue_token(repo: Path, artifacts_dir: Path, run_id: str) -> HoldoutToken
    # Writes the ledger and so USES UP THE HOLDOUT. Only for `alpha holdout run`.
    # HoldoutError, with nothing written, if a condition is not met.
def load_bars_with_holdout(symbol: str, interval: Interval, token: HoldoutToken,
                           *, store: BarStore | None = None) -> pd.DataFrame
    # Development and holdout bars together. HoldoutError without the ledger's own token.

# manifest.py
def load_manifest(data_dir: Path) -> Manifest        # ManifestError if absent or damaged
def verify_manifest(data_dir: Path, holdout_start: date) -> list[ManifestMismatch]
    # Empty list = verified. Each mismatch has a path and a problem: "missing", "changed",
    # "unlisted", or "holdout_start" (frozen with another boundary than the one in use).
def manifest_hash(data_dir: Path) -> str             # SHA-256 of manifest.json itself
# Manifest: source, start, freeze_date, holdout_start, fetched_from, fetched_to, fetch_rounds,
# checks_passed, universe, instruments (first, last, dev_bars, holdout_bars,
# before_listing_dropped, repeated_days, first_kept), files (path,
# sha256, rows), history. Dates, counts and hashes only.

# freeze.py
def freeze_data(data: DataConfig, store: BarStore, *,
                accept_failed_checks: bool = False) -> tuple[Manifest, CheckReport]
    # FreezeError if the holdout ledger exists, or if a data check fails and is not accepted.

# breaks.py: unadjusted demergers, data.price_breaks (D47)
def break_in_era(data: DataConfig, symbol: str, era: Era) -> date | None
    # First break inside the era's windows. None = the instrument may enter the era.
def history_start(data: DataConfig, symbol: str, era: Era) -> date | None
    # First day usable for warm-up; None = no limit. ValueError if the era contains a break.

# calendar.py
@dataclass(frozen=True)
class TradingCalendar:                               # CalendarError outside first..last
    first: date; last: date; closed: frozenset[date]; sessions: frozenset[date]
    def kind(self, day: date) -> Literal["trading", "session", "closed"]
    def trading_days(self, start: date, end: date) -> list[date]   # no special sessions
def load_calendar(path: Path) -> TradingCalendar

# checks.py
def check_bars(bars: pd.DataFrame, symbol: str, kind: InstrumentClass, calendar: TradingCalendar,
               *, end: date, holdout_start: date, ...) -> InstrumentChecks                # pure
def run_checks(data: DataConfig, data_dir: Path, holdout_start: date,
               symbols: Sequence[str] | None = None) -> CheckReport
    # Daily bars of the whole universe, read from the raw responses. RawDataError if an
    # instrument was not fetched completely.
def read_instrument_bars(data: DataConfig, data_dir: Path,
                         symbol: str) -> tuple[RawBars, list[date]]
    # What the checks and the freeze use: raw bars without those before data.listed_from,
    # and the days left out. Holdout period included.
def write_report(report: CheckReport, data_dir: Path) -> Path      # <data_dir>/checks.json
# CheckReport: passed, instruments, missing_everywhere, unexpected_everywhere.
# InstrumentChecks: symbol, kind, bars, first, last, findings (check, outcome, days, details);
# outcome is "fail", "review" or "note".
```

### 1.2 Signal-free data (`alphaillusion.synth`)

```python
def build_synth(method: Literal["shuffle", "gaussian", "sign_flip"], source_symbol: str,
                n_paths: int, seed: int, *, store: BarStore | None = None) -> str
    # Returns the synth_id. A complete dataset is left alone, a damaged one rebuilt.
def path_dataset(synth_id: str, path: int) -> str    # "synth:<synth_id>-p03", for load_bars
def make_path(bars: pd.DataFrame, method: SynthMethod, rng: np.random.Generator) -> pd.DataFrame
    # One path; pure.
```

A synthetic path has the same dates, columns and first bar as its source, so eras apply unchanged. The source is development data only, so the holdout era has no signal-free counterpart.

### 1.3 Strategy spec (`alphaillusion.spec`)

```python
class StrategySpec(BaseModel): ...                    # STRATEGY_SPEC.md

class ValidationResult(BaseModel):
    valid: bool
    reasons: list[str]                                # machine-readable codes
    spec: StrategySpec | None

def parse_and_validate(raw: str | dict) -> ValidationResult
def canonical_json(spec: StrategySpec) -> str
def spec_from_canonical(text: str) -> StrategySpec   # same hash; named "canonical"
def spec_hash(spec: StrategySpec) -> str              # 16 hex chars
class Complexity(BaseModel):                          # STRATEGY_SPEC.md section 6
    n_params: int
    n_indicators: int
    n_conditions: int
    depth: int

def complexity(spec: StrategySpec) -> Complexity
def perturbations(spec: StrategySpec, pct: float) -> list[StrategySpec]
def json_schema() -> dict                             # draft 2020-12
def export_json_schema(path: Path = Path("schemas/strategy_spec.v1.json")) -> None
```

### 1.4 Backtester (`alphaillusion.backtest`)

```python
class SegmentStats(BaseModel):                       # one window; None where undefined
    # sharpe, exposure, excess_sharpe, return_ann, vol_ann, skew, kurt, max_dd, trades,
    # turnover, n_obs (SDD 6.6 to 6.8)

class BacktestResult(BaseModel):
    status: Literal["ok", "no_trades", "not_applicable", "error"]
    direction_applied: str
    returns: np.ndarray | None        # daily net returns over IS + OOS, float32
    positions: np.ndarray | None      # -1, 0, 1 per day, int8
    is_stats: SegmentStats | None     # computed before rounding to float32
    oos_stats: SegmentStats | None    # None if the bars end before the OOS window
    error: str | None

def run_backtest(spec: StrategySpec, bars: pd.DataFrame, era: Era, costs: CostModel,
                 kind: Literal["index", "stock", "future"]) -> BacktestResult

def run_many(specs: Sequence[StrategySpec], bars: pd.DataFrame, era: Era,
             costs: CostModel, kind: Literal["index", "stock", "future"], *,
             workers: int = 1) -> list[BacktestResult]
    # Shares the indicator cache across specs. Equals run_backtest applied one by one.
    # workers > 1 (0: one per core) divides the specs over new processes; the calling
    # script then needs an `if __name__ == "__main__"` guard.

def param_sensitivities(specs: Sequence[StrategySpec], bars: pd.DataFrame, era: Era,
                        costs: CostModel, kind: Literal["index", "stock", "future"],
                        pct: float) -> list[float | None]
    # Spread of the in-sample Sharpe across each spec's perturbations (SDD 6.4, D57).
    # Never looks at bars after the in-sample window.

class Market:                                        # one instrument's bars, shared values cached
    def __init__(self, bars: pd.DataFrame)
    # prices, indicator(ind), window(days), benchmark(window); read-only arrays.
    # run_backtest, compute_signals and era_positions take it in place of bars.

def compute_indicator(bars: pd.DataFrame, ind: IndicatorSpec) -> np.ndarray
    # As long as bars; NaN where there is no value (STRATEGY_SPEC.md section 3).
def warmup_bars(ind: IndicatorSpec) -> int           # bars without a value at the start


def compute_signals(spec: StrategySpec, bars: pd.DataFrame) -> Signals
    # entry, exit, short_entry, short_exit: one bool per bar, or None (D51).
def signal_warmup(spec: StrategySpec) -> int         # bars before every operand has a value

def hold(signals: Signals, open_: np.ndarray, close: np.ndarray,
         risk: Risk | None) -> np.ndarray            # positions over one window
def era_positions(spec: StrategySpec, bars: pd.DataFrame, era: Era,
                  kind: Literal["index", "stock", "future"]) -> EraPositions
    # status, direction_applied, in_sample, oos, is_trades, oos_trades (D52, D53).
    # bars include the history before the era; oos is None if they end before it.

@dataclass(frozen=True)
class CostModel:                                     # one profile, one market segment
    @classmethod
    def from_config(cls, costs: CostsConfig, profile: str, kind: str) -> CostModel
    def cost(self, side: Literal["buy", "sell"], notional: float) -> float    # rupees
    def rate(self, side: Literal["buy", "sell"]) -> float                     # per rupee traded
    holding_rate: float                              # per rupee held and trading day (D55)
    def daily(self, positions: np.ndarray) -> np.ndarray   # per day, fraction of notional
```

### 1.5 Generators (`alphaillusion.generators`)

```python
def generate_grid_pool(cfg: GridConfig, *, artifacts_dir: Path | None = None) -> str
    # Returns pool_id. A complete pool is left alone. Raises PoolError if the grid is
    # smaller than target_size.
def grid_pool_id(cfg: GridConfig) -> str                       # without building it
def generate_llm_pool(cfg: LLMConfig, resume: bool = True) -> str
def load_pool(pool_id: str, valid_only: bool = True, *,
              artifacts_dir: Path | None = None) -> pd.DataFrame
    # Columns of SDD 5.2. Raises PoolError if the pool is missing or changed since built.

class LLMProvider(Protocol):
    name: str
    def generate(self, model: str, system: str, user: str, temperature: float,
                 max_output_tokens: int, json_schema: dict | None) -> LLMResponse: ...

class LLMResponse(BaseModel):
    text: str
    reported_model: str | None
    input_tokens: int | None
    output_tokens: int | None
    finish_reason: str | None
    raw: dict                                                   # full provider payload
```

Adapters: `AnthropicProvider`, `OpenAIProvider`, `GoogleProvider`, and `ReplayProvider`, which serves recorded responses for tests.

### 1.6 Metrics (`alphaillusion.metrics`)

```python
def sharpe(returns: np.ndarray, periods: int = 252) -> float
def annualised_return(returns: np.ndarray, periods: int = 252) -> float      # D37
def annualised_volatility(returns: np.ndarray, periods: int = 252) -> float
def skewness(returns: np.ndarray) -> float                    # population moments, D37
def kurtosis(returns: np.ndarray) -> float                    # raw, normal = 3
def max_drawdown(returns: np.ndarray) -> float                # positive fraction, D37
def turnover(positions: np.ndarray, periods: int = 252) -> float              # one-way, D37
def exposure(positions: np.ndarray) -> float
def excess_sharpe(returns: np.ndarray, positions: np.ndarray,
                  benchmark_returns: np.ndarray, periods: int = 252) -> float   # SDD 6.7
def cluster_bootstrap(df: pd.DataFrame, statistic: Callable[[pd.DataFrame], float],
                      cluster: Sequence[str], draws: int, seed: int,
                      level: float = 0.95) -> BootstrapResult          # D29, D42
    # BootstrapResult: estimate, low, high (percentile interval), level, draws,
    # n_clusters, n_undefined (draws where the statistic was nan), values.
def expected_max_sharpe(n_trials: float, sharpe_std: float) -> float
def sqrt_2lnN(n_trials: float) -> float
def psr(sr: float, sr_benchmark: float, n_obs: int, skew: float, kurt: float) -> float
def dsr(sr: float, n_trials: float, sharpe_std: float,
        n_obs: int, skew: float, kurt: float) -> float
def dsr_from_returns(returns: np.ndarray, *, sr: float, n_trials: float,
                     sharpe_std: float) -> float
    # DSR from a return series, with a unit check: raises ValueError unless sr is the
    # per-period Sharpe of returns (catches an annualised value).
def per_period_sharpe(sharpe_annualised: float, periods: int = 252) -> float
def pbo_cscv(returns: np.ndarray, blocks: int = 16) -> PBOResult     # returns: T x N matrix
    # PBOResult: pbo, logits, is_best, n_strategies, n_blocks, block_length, rows_dropped,
    # n_combinations. Details in D38.
def min_btl(n_trials: float, target_sharpe: float) -> float           # years; target annualised
def min_btl_upper_bound(n_trials: float, target_sharpe: float) -> float   # 2 ln N / target^2
def spa_test(returns: np.ndarray, bootstrap: int, mean_block: float, seed: int) -> SPAResult
    # returns: T x N, benchmark zero. SPAResult: p_value (consistent), p_lower, p_upper,
    # statistic, best, t_statistics, n_strategies, n_left_out, n_obs, bootstrap,
    # mean_block. Details in D41.
def stationary_bootstrap_indices(n_obs: int, bootstrap: int, mean_block: float,
                                 seed: int) -> np.ndarray               # bootstrap x n_obs
def n_eff(returns: np.ndarray, method: str = "participation_ratio",
          cluster_threshold: float = 0.5) -> float                    # returns: T x N; D12, D39
def participation_ratio(returns: np.ndarray) -> NeffResult
    # NeffResult: n_eff (corrected, primary), n_eff_raw (D12 as written), n_strategies,
    # n_flat (constant columns left out), n_rows.
def cluster_count(returns: np.ndarray, threshold: float = 0.5) -> int
def correlation_eigenvalues(returns: np.ndarray) -> np.ndarray       # largest first
def best_of_n_curve(trials: pd.DataFrame, n_grid: Sequence[int],
                    draws: int, seed: int, max_n_fraction: float = 0.1) -> pd.DataFrame
    # N values above max_n_fraction * len(trials) are dropped (D29). trials needs
    # is_sharpe, oos_sharpe, is_excess_sharpe, oos_excess_sharpe and eligible. One row
    # per kept N: n, draws, n_no_winner, n_flat_oos, and <column>_median, _p05, _p95
    # for each of the four Sharpe columns. Details in D42.
def best_of_n_winners(trials: pd.DataFrame, n_grid: Sequence[int],
                      draws: int, seed: int, max_n_fraction: float = 0.1) -> pd.DataFrame
    # One row per (n, draw): the winner's row position in trials, -1 if the subset
    # held no eligible trial. The subsets are those behind best_of_n_curve.
```

Conventions: `psr`, `dsr` and `dsr_from_returns` take **non-annualised** Sharpe and `kurt` as raw kurtosis (normal = 3); `sharpe_std`, the standard deviation of the trials' Sharpe ratios, is non-annualised too, and `expected_max_sharpe` returns a value in the units of the `sharpe_std` it is given. `sharpe()` returns annualised. Converting between them is the caller's job (`per_period_sharpe`) and is covered by tests; code that has the return series should call `dsr_from_returns`, which refuses a Sharpe ratio in the wrong units. `n_trials` may be fractional (N_eff) and must be at least 1 (D40). Every function here returns `nan` where its statistic is undefined (too few observations, no variation) and raises `ValueError` for input that is not one-dimensional or holds a non-finite value.

### 1.7 Runner (`alphaillusion.runner`)

```python
def run_experiment(config_path: Path, force: bool = False) -> str     # returns run_id
def load_trials(run_id: str, filters: dict | None = None) -> pd.DataFrame
def load_returns(run_id: str, dataset: str, instrument: str, era: str) -> pd.DataFrame
def list_runs() -> list[RunInfo]
def run_holdout(config_path: Path, token: HoldoutToken) -> str
```

### 1.8 Detector (`alphaillusion.detector`)

```python
def build_dataset(run_ids: list[str], cfg: DetectorConfig) -> pd.DataFrame
def time_split(df, cfg) -> Split
def instrument_folds(df, cfg) -> list[Split]
def train(df_train, model: str) -> FittedModel
def evaluate(model: FittedModel, df_test, bootstrap: int, seed: int,
             cluster: Sequence[str] = ("instrument", "era")) -> Evaluation
```

`model` names come from `detector.models`, `detector.baselines` and `detector.robustness_models` in `CONFIG.md`. Intervals resample whole clusters (D29).

### 1.9 Figures (`alphaillusion.figures`)

```python
def build_all(out_dir: Path) -> list[Path]
def build(fig_id: Literal["fig1","fig2","fig3","fig4","fig5","table1","table2","table3"],
          out_dir: Path) -> list[Path]
```

Each figure module also writes the exact plotted data as CSV next to the PDF.

### 1.10 Configuration (`alphaillusion.config`)

```python
class ConfigError(ValueError)                                   # any config problem

def load_config(path: str | Path, config_root: str | Path | None = None) -> Config
    # Reads the file, merges its `extends` chain, validates. Raises ConfigError.
def load_raw(path: str | Path, config_root: str | Path | None = None) -> dict
    # The merged mapping before validation.

def resolved_dict(cfg: Config) -> dict                          # JSON-compatible, dates as ISO strings
def dump_resolved(cfg: Config) -> str                           # deterministic YAML, no `extends`
def write_resolved(cfg: Config, path: str | Path) -> None       # config.resolved.yaml

def load_env(env_file: str | Path | None = ".env",
             environ: Mapping[str, str] | None = None) -> EnvSettings
    # Secrets as SecretStr, plus artifacts_dir. The process environment overrides the file.
```

`Config` has one attribute per top-level section of `CONFIG.md`: `data`, `kite`, `splits`, `backtest`, `synth`, `selection`, `metrics`, `detector` and `api` always; `costs`, `grid` and `llm` only when a loaded file provides them (otherwise `None`); plus `experiment`, `seed` and `pools`. Section models are `UniverseConfig`, `GridConfig`, `LLMConfig`, `DetectorConfig` and so on. All models are frozen.

- `Config.is_holdout` is true only for `experiment: holdout_final`.
- `LLMConfig.require_pinned()` raises `ConfigError` while any `model` or `training_cutoff` is a placeholder or an alias; the generation commands call it.
- `GridConfig.full_size()` is the number of strategies in the full grid (D23).

### 1.11 Seeds, IDs and logging (`alphaillusion.seeds`, `.ids`, `.log`)

```python
# seeds.py — SDD section 12
def derive_seeds(root: int, names: Sequence[str]) -> dict[str, np.random.SeedSequence]
    # SeedSequence(root).spawn(len(names)); child i goes to names[i]. Append new names at the end.
def spawn(parent: np.random.SeedSequence, n: int) -> list[np.random.SeedSequence]   # does not mutate parent
def make_rng(seed: np.random.SeedSequence) -> np.random.Generator
def seed_to_int(seed: np.random.SeedSequence) -> int       # for interfaces that take `seed: int`

# ids.py — SDD section 4
def canonical_json(payload: Any) -> str                    # sorted keys, compact, no NaN
def content_hash(payload: Any) -> str                      # SHA-256 hex of the canonical JSON
def deterministic_id(name: str, payload: Any) -> str       # "<name>-<first 10 hex>"

# log.py — SDD section 13
def setup_logging(secrets: Iterable[str] = (), *, level: int = logging.INFO,
                  json_path: str | Path | None = None, console: IO[str] | None = None) -> logging.Logger
def get_logger(name: str) -> logging.Logger                # child of the "alphaillusion" logger
```

Every handler installed by `setup_logging` replaces the given secret values with `***REDACTED***`, in messages, structured fields and tracebacks.

---

## Part 2 — REST service

### 2.1 Conventions

- Framework: FastAPI. Base path `/api/v1`. Bound to `127.0.0.1`. No authentication; it must not be exposed beyond localhost.
- JSON only. Timestamps ISO 8601 with offset. Dates `YYYY-MM-DD`.
- NaN and infinity are serialised as `null`.
- OpenAPI document at `/api/v1/openapi.json`; the dashboard's TypeScript types are generated from it.
- **Pagination:** `?limit=` (default 100, max `api.max_page_size`) and `?offset=`. List responses use:

```json
{ "items": [], "total": 0, "limit": 100, "offset": 0 }
```

- **Sorting:** `?sort=field` or `?sort=-field`.
- **Errors:**

```json
{ "error": { "code": "not_found", "message": "Run e3-1a2b3c4d5e not found", "details": {} } }
```

| HTTP | `code` | When |
| --- | --- | --- |
| 400 | `bad_request` | Invalid query or body |
| 403 | `holdout_locked` | Holdout results requested before the holdout run exists |
| 403 | `not_allowed` | Action is CLI-only (D20) |
| 404 | `not_found` | Unknown ID |
| 409 | `conflict` | Identical run already exists or is running |
| 422 | `validation_error` | Body fails schema validation |
| 500 | `internal` | Unexpected error |

### 2.2 Endpoints

#### System

| Method | Path | Returns |
| --- | --- | --- |
| GET | `/health` | `{status, version, git_commit, artifacts_dir}` |
| GET | `/summary` | Counts of instruments, pools, strategies, runs, trials; data manifest hash; holdout status |
| GET | `/config/{name}` | A named config, resolved, with secrets absent |
| GET | `/decisions` | Parsed summary table of `DECISIONS.md` |

#### Data

| Method | Path | Returns |
| --- | --- | --- |
| GET | `/data/manifest` | Files, hashes, row counts, fetch time, universe, verification state |
| GET | `/data/instruments` | Instruments with kind, first and last bar, bar count |
| GET | `/data/checks` | Check report; filter `?status=fail&symbol=` |
| GET | `/data/bars/{symbol}` | Bars; `?interval=day&from=&to=`. Never returns holdout dates |
| GET | `/data/synth` | Signal-free datasets |
| GET | `/data/synth/{synth_id}/bars/{symbol}` | Synthetic bars; `?path=0` |

#### Pools and strategies

| Method | Path | Returns |
| --- | --- | --- |
| GET | `/pools` | Pools with generator, counts, validity rate |
| GET | `/pools/{pool_id}` | Pool detail with per-cell breakdown and invalid-reason counts |
| GET | `/pools/{pool_id}/strategies` | Paginated; filters `valid`, `provider`, `model`, `prompt_style`, `temperature`, `prompt_id`, `spec_hash` |
| GET | `/pools/{pool_id}/strategies/{item_id}` | One item: spec, complexity, validation result |
| GET | `/pools/{pool_id}/calls/{call_id}` | The verbatim LLM request and response |
| GET | `/pools/{pool_id}/distributions` | Histograms of complexity measures by group; `?by=model|prompt_style|temperature|generator` |
| GET | `/prompts` | The prompt bank and guardrail text, with versions |

#### Runs and trials

| Method | Path | Returns |
| --- | --- | --- |
| GET | `/runs` | Runs with experiment, status, times, trial count |
| POST | `/runs` | Starts a development run; see 2.3 |
| GET | `/runs/{run_id}` | `run.json` plus resolved config and progress |
| GET | `/runs/{run_id}/trials` | Paginated trial log; filters on any identity, provenance or setting column, plus `min_is_sharpe`, `eligible`, `status` |
| GET | `/runs/{run_id}/trials/{trial_id}` | One trial with its spec |
| GET | `/runs/{run_id}/trials/{trial_id}/series` | Daily returns, cumulative equity and positions, with the IS/OOS boundary |
| GET | `/runs/{run_id}/scatter` | Down-sampled IS vs OOS Sharpe points; `?group_by=&max_points=5000` |

#### Metrics

All take `?instrument=&dataset=&era=&cost_profile=` and, where relevant, `?group_by=`.

| Method | Path | Returns |
| --- | --- | --- |
| GET | `/runs/{run_id}/metrics/best-of-n` | N, median and band of IS and OOS Sharpe, theoretical expected max and bound |
| GET | `/runs/{run_id}/metrics/pbo` | PBO, logit distribution, performance-degradation fit |
| GET | `/runs/{run_id}/metrics/dsr` | DSR of the best strategy with raw N and with N_eff |
| GET | `/runs/{run_id}/metrics/neff` | N, N_eff, eigenvalue spectrum |
| GET | `/runs/{run_id}/metrics/spa` | SPA p-values |
| GET | `/runs/{run_id}/metrics/summary` | One row per group: the Table 2 quantities |

#### Detector

| Method | Path | Returns |
| --- | --- | --- |
| GET | `/detectors` | Trained detectors |
| GET | `/detectors/{detector_id}` | Models, coefficients, split definition, population size |
| GET | `/detectors/{detector_id}/evaluation` | AUC with interval, Brier, ROC points, reliability curve, per model and split |

#### Figures and holdout

| Method | Path | Returns |
| --- | --- | --- |
| GET | `/figures` | Paper figures and tables with build time and source run IDs |
| GET | `/figures/{fig_id}` | Metadata and plotted data |
| GET | `/figures/{fig_id}/file` | The PDF or PNG; `?format=png` |
| GET | `/holdout/status` | `{locked: bool, prereg_committed: bool, ledger: null | {...}}` |

### 2.3 Starting a run

```
POST /api/v1/runs
{ "config": "experiments/e3_grid_vs_llm.yaml", "force": false }
```

Rules:

- `config` must be a file under `configs/experiments/`. Inline overrides are not accepted: every run must be reproducible from a committed file.
- Rejected with `403 not_allowed` if the config is `holdout_final.yaml`, if it would trigger LLM generation, or if `api.allow_run_start` is false.
- The run executes as a background subprocess running the same CLI command. Response: `202` with `{run_id, status: "queued"}`.
- Progress is polled through `GET /runs/{run_id}`, which reports `status` (`queued`, `running`, `done`, `failed`), `trials_done`, `trials_total` and the last log lines.
- One run at a time; a second request while one is running returns `409`.

There are no update or delete endpoints. Artifacts are removed only through the CLI.

### 2.4 Example responses

`GET /runs/{run_id}/metrics/best-of-n?instrument=NIFTY%2050&dataset=real&era=E-C&cost_profile=realistic&group_by=generator`

```json
{
  "groups": [
    {
      "key": { "generator": "llm" },
      "points": [
        { "n": 100, "is_median": null, "is_p05": null, "is_p95": null,
          "oos_median": null, "oos_p05": null, "oos_p95": null,
          "expected_max": null, "bound": null }
      ]
    }
  ],
  "draws": 1000,
  "min_is_trades": 10
}
```

(Values shown as `null` here are numbers in real responses.)

`GET /runs/{run_id}/trials/{trial_id}`

```json
{
  "trial_id": "t-000123", "run_id": "e3-1a2b3c4d5e", "pool_id": "llm-pilot-9f8e7d6c5b",
  "spec_hash": "a1b2c3d4e5f60718", "generator": "llm",
  "provider": "anthropic", "model": "<pinned version>", "prompt_id": "p001",
  "prompt_style": "plain", "temperature": 0.7,
  "instrument": "NIFTY 50", "dataset": "real", "era": "E-C", "cost_profile": "realistic",
  "status": "ok", "eligible": true,
  "is": { "sharpe": null, "exposure": null, "excess_sharpe": null, "trades": null, "turnover": null, "skew": null, "kurt": null, "max_dd": null },
  "oos": { "sharpe": null, "exposure": null, "excess_sharpe": null, "trades": null, "max_dd": null },
  "complexity": { "n_params": 5, "n_indicators": 2, "n_conditions": 3, "depth": 2 },
  "param_sensitivity": null,
  "spec": { "spec_version": 1 }
}
```

---

## Part 3 — CLI

Entry point `alpha`. Every command accepts `--config` where relevant and exits non-zero on failure.

| Command | Purpose |
| --- | --- |
| `alpha data login` | Kite browser login; stores the day's access token |
| `alpha data fetch [--interval day|minute] [--refetch]` | Fetch bars; resumable |
| `alpha data check` | Run data checks on the fetched daily bars and write `checks.json`; exit code 1 if a check fails |
| `alpha data freeze [--accept-failed-checks]` | Run the data checks, split dev/holdout, write the hash manifest; refuses on a failed check unless told to accept it |
| `alpha data verify` | Recompute and compare hashes; print the manifest's own hash |
| `alpha synth build` | Build signal-free datasets |
| `alpha spec validate <file>` | Validate a spec; print hash and complexity |
| `alpha spec export-schema` | Write `schemas/strategy_spec.v1.json` |
| `alpha gen grid` | Build the grid pool from `configs/grid.yaml`; prints its ID. A complete pool is left alone |
| `alpha gen probe` | One call per model and temperature to confirm settings are accepted |
| `alpha gen llm [--dry-run]` | Build or resume the LLM pool; `--dry-run` prints the plan and cost estimate |
| `alpha run <experiment.yaml> [--force]` | Run a development experiment |
| `alpha detector train` / `alpha detector eval` | Train and evaluate the detector |
| `alpha holdout status` | Show guard state and what still blocks the final run |
| `alpha holdout run` | The single final run; asks for typed confirmation |
| `alpha figures build [fig_id]` | Build paper figures and tables |
| `alpha repro` | Verify manifest, then rebuild all metrics, figures and tables from stored trial logs |
| `alpha serve` | Start the REST service |
