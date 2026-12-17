"""Pydantic models for every configuration key in docs/CONFIG.md.

Sections with a defaults table in CONFIG.md (section 4 and section 8) carry those
defaults here, and ``configs/base.yaml`` repeats them; a test asserts the two agree.
Sections given only as a YAML listing (``costs``, ``grid``, ``llm``) have no defaults:
their values live in the YAML files alone.

Unknown keys are errors everywhere.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from datetime import date
from typing import Annotated, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from alphaillusion.config.errors import ConfigError

Interval = Literal["day", "minute"]
InstrumentClass = Literal["indices", "stocks", "futures"]
SynthMethod = Literal["shuffle", "gaussian", "sign_flip"]
PromptStyle = Literal["plain", "guardrailed"]
Provider = Literal["anthropic", "openai", "google"]
LabelName = Literal["oos_excess_sharpe_le_0", "oos_sharpe_le_0", "oos_lt_half_is"]
ExperimentName = Literal[
    "e1_signal_free",
    "e2_indian_data",
    "e3_grid_vs_llm",
    "e4_model_prompt_temp",
    "e5_detector",
    "robustness",
    "holdout_final",
]
GridFamily = Literal[
    "sma_cross",
    "ema_cross",
    "price_vs_ma",
    "rsi_revert",
    "bb_revert",
    "donchian",
    "roc_mom",
    "macd_cross",
]

HOLDOUT_EXPERIMENT: ExperimentName = "holdout_final"

PositiveInt = Annotated[int, Field(gt=0)]
NonNegativeInt = Annotated[int, Field(ge=0)]
PositiveFloat = Annotated[float, Field(gt=0)]
NonNegativeFloat = Annotated[float, Field(ge=0)]
Rate = Annotated[float, Field(ge=0, le=1)]


def _default_price_breaks() -> dict[str, list[date]]:
    return {
        "ADANIENT": [date(2015, 6, 3), date(2018, 4, 5), date(2018, 9, 6)],
        "CGPOWER": [date(2015, 1, 1), date(2016, 3, 15)],
        "GRASIM": [date(2017, 7, 19)],
        "MOTHERSON": [date(2022, 1, 14)],
        "SIEMENS": [date(2025, 4, 7)],
        "VEDL": [date(2026, 4, 30)],
    }


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, populate_by_name=True)


def _require_unique(values: Sequence[object], what: str) -> None:
    if len(set(values)) != len(values):
        raise ValueError(f"{what} contains duplicates: {list(values)}")


# --------------------------------------------------------------------------- data


class UniverseConfig(_Model):
    indices: list[str] = ["NIFTY 50", "NIFTY BANK"]
    stocks: str = "nifty100"
    stocks_file: str | None = None
    """Defaults to ``configs/universe/<stocks>_<freeze_date>.csv``; filled by DataConfig."""
    futures: list[str] = ["NIFTY", "BANKNIFTY"]


class DataChecksConfig(_Model):
    max_missing_days: NonNegativeInt = 0
    allow_zero_volume: list[InstrumentClass] = ["indices"]


class DataConfig(_Model):
    source: str = "kite"
    start: date = date(2010, 1, 1)
    freeze_date: date = date(2026, 11, 30)
    intervals: list[Interval] = ["day"]
    minute_start: date = date(2021, 1, 1)
    universe: UniverseConfig = Field(default_factory=UniverseConfig)
    checks: DataChecksConfig = Field(default_factory=DataChecksConfig)
    calendar_file: str = "configs/calendar/nse_holidays.csv"
    listed_from: dict[str, date] = {"MAZDOCK": date(2020, 10, 12)}
    """First trading day of an instrument for which the source has earlier rows (D43)."""
    keep_first_bar: dict[str, list[date]] = {"NIFTY BANK": [date(2015, 8, 10)]}
    """Days with several daily bars on which the earliest is kept, not the latest (D44, D45)."""
    price_breaks: dict[str, list[date]] = Field(default_factory=_default_price_breaks)
    """Days on which prices jump because a demerger was not adjusted for (D47)."""

    @model_validator(mode="after")
    def _check(self) -> Self:
        if self.start >= self.freeze_date:
            raise ValueError("data.start must be before data.freeze_date")
        if not self.intervals:
            raise ValueError("data.intervals must not be empty")
        _require_unique(self.intervals, "data.intervals")
        for symbol, days in self.price_breaks.items():
            if not days or sorted(set(days)) != days:
                raise ValueError(f"data.price_breaks[{symbol}] must list increasing dates")
        if self.universe.stocks_file is None:
            path = f"configs/universe/{self.universe.stocks}_{self.freeze_date.isoformat()}.csv"
            universe = self.universe.model_copy(update={"stocks_file": path})
            object.__setattr__(self, "universe", universe)
        return self


class KiteConfig(_Model):
    base_url: Annotated[str, Field(pattern=r"^https://[^/]+$")] = "https://api.kite.trade"
    """Scheme and host only. The access token is sent here, hence ``https``."""
    redirect_port: Annotated[int, Field(gt=0, lt=65536)] = 8765
    requests_per_second: PositiveFloat = 2.5
    max_days_per_request: dict[Interval, PositiveInt] = {"day": 2000, "minute": 60}
    max_attempts: PositiveInt = 5


# ------------------------------------------------------------------------- splits


class Era(_Model):
    """One era: an in-sample window and the out-of-sample window that follows it (D13).

    Both windows are ``[first day, last day]``, inclusive.
    """

    in_sample: tuple[date, date] = Field(alias="is")
    oos: tuple[date, date]

    @model_validator(mode="after")
    def _check(self) -> Self:
        if self.in_sample[0] > self.in_sample[1]:
            raise ValueError("era `is` window ends before it starts")
        if self.oos[0] > self.oos[1]:
            raise ValueError("era `oos` window ends before it starts")
        if self.in_sample[1] >= self.oos[0]:
            raise ValueError("era `oos` window must start after the `is` window ends")
        return self

    @property
    def last_day(self) -> date:
        return self.oos[1]


def _default_eras() -> dict[str, Era]:
    def era(is_: tuple[date, date], oos: tuple[date, date]) -> Era:
        return Era(in_sample=is_, oos=oos)

    return {
        "E-A": era((date(2010, 1, 1), date(2015, 12, 31)), (date(2016, 1, 1), date(2017, 12, 31))),
        "E-B": era((date(2014, 1, 1), date(2019, 12, 31)), (date(2020, 1, 1), date(2021, 12, 31))),
        "E-C": era((date(2017, 1, 1), date(2022, 12, 31)), (date(2023, 1, 1), date(2024, 11, 30))),
        "E-H": era((date(2019, 1, 1), date(2024, 11, 30)), (date(2024, 12, 1), date(2026, 11, 30))),
    }


class SplitsConfig(_Model):
    holdout_start: date = date(2024, 12, 1)
    eras: dict[str, Era] = Field(default_factory=_default_eras)
    dev_eras: list[str] = ["E-A", "E-B", "E-C"]
    holdout_era: str = "E-H"

    @model_validator(mode="after")
    def _check(self) -> Self:
        if not self.dev_eras:
            raise ValueError("splits.dev_eras must not be empty")
        _require_unique(self.dev_eras, "splits.dev_eras")
        for name in [*self.dev_eras, self.holdout_era]:
            if name not in self.eras:
                raise ValueError(f"era {name!r} is not defined in splits.eras")
        if self.holdout_era in self.dev_eras:
            raise ValueError(f"holdout era {self.holdout_era!r} must not appear in splits.dev_eras")
        # CONFIG.md section 4: no development era may include a date on or after holdout_start.
        for name in self.dev_eras:
            if self.eras[name].last_day >= self.holdout_start:
                raise ValueError(
                    f"development era {name!r} ends on {self.eras[name].last_day}, "
                    f"on or after splits.holdout_start ({self.holdout_start}); "
                    "a development era must not overlap the holdout"
                )
        holdout = self.eras[self.holdout_era]
        if holdout.oos[0] < self.holdout_start:
            raise ValueError(
                f"holdout era {self.holdout_era!r} has an `oos` window starting before "
                f"splits.holdout_start ({self.holdout_start})"
            )
        return self


# ----------------------------------------------------------------------- backtest


class BacktestConfig(_Model):
    fill: Literal["next_open"] = "next_open"
    index_series: Literal["spot", "continuous_futures"] = "spot"
    stock_direction: Literal["long_flat"] = "long_flat"
    index_direction: Literal["as_spec"] = "as_spec"
    cost_profiles: list[str] = ["realistic", "none"]
    param_sensitivity: bool = True
    perturbation_pct: PositiveFloat = 10
    risk_free_rate: float = 0.0
    """Annual (D22)."""
    annualisation: PositiveInt = 252
    """Trading days per year."""
    workers: NonNegativeInt = 0
    """Processes; 0 = number of cores."""

    @model_validator(mode="after")
    def _check(self) -> Self:
        if not self.cost_profiles:
            raise ValueError("backtest.cost_profiles must not be empty")
        _require_unique(self.cost_profiles, "backtest.cost_profiles")
        return self


class SynthConfig(_Model):
    methods: list[SynthMethod] = ["shuffle", "gaussian", "sign_flip"]
    n_paths: PositiveInt = 20
    instruments: list[str] = ["NIFTY 50", "NIFTY BANK"]
    seed: NonNegativeInt = 7


class SelectionConfig(_Model):
    min_is_trades: NonNegativeInt = 10
    n_grid: list[PositiveInt] = [1, 2, 5, 10, 20, 50, 100, 200, 500, 1000, 2000, 5000]
    max_n_fraction: Annotated[float, Field(gt=0, le=1)] = 0.1
    bootstrap_draws: PositiveInt = 1000

    @model_validator(mode="after")
    def _check(self) -> Self:
        if sorted(set(self.n_grid)) != self.n_grid:
            raise ValueError("selection.n_grid must be strictly increasing")
        return self


# ------------------------------------------------------------------------ metrics


class PBOConfig(_Model):
    blocks: Annotated[int, Field(ge=2)] = 16

    @model_validator(mode="after")
    def _check(self) -> Self:
        if self.blocks % 2:
            raise ValueError("metrics.pbo.blocks must be even (CSCV uses S/2-block halves)")
        return self


class SPAConfig(_Model):
    bootstrap: PositiveInt = 5000
    mean_block: PositiveFloat = 10
    """Mean block length in days."""


class NeffConfig(_Model):
    method: Literal["participation_ratio", "clustering"] = "participation_ratio"
    cluster_threshold: float = Field(default=0.5, gt=0, lt=1)
    """Clusters merge while their average correlation is at least this (D39)."""


class MinBTLConfig(_Model):
    target_sharpe: PositiveFloat = 1.0
    """Annualised."""


class ClusterBootstrapConfig(_Model):
    cluster: list[str] = ["instrument", "era"]
    draws: PositiveInt = 2000
    level: Annotated[float, Field(gt=0, lt=1)] = 0.95
    """Confidence level of every cluster-bootstrap percentile interval (D42)."""


class MetricsConfig(_Model):
    pbo: PBOConfig = Field(default_factory=PBOConfig)
    spa: SPAConfig = Field(default_factory=SPAConfig)
    neff: NeffConfig = Field(default_factory=NeffConfig)
    minbtl: MinBTLConfig = Field(default_factory=MinBTLConfig)
    bootstrap: ClusterBootstrapConfig = Field(default_factory=ClusterBootstrapConfig)


# ----------------------------------------------------------------------- detector


class DetectorLabelConfig(_Model):
    primary: LabelName = "oos_excess_sharpe_le_0"
    robustness: list[LabelName] = ["oos_sharpe_le_0", "oos_lt_half_is"]


class DetectorTimeSplit(_Model):
    train: list[str] = ["E-A", "E-B"]
    validate_: list[str] = Field(default=["E-C"], alias="validate")
    test: list[str] = ["E-H"]

    def all_eras(self) -> list[str]:
        return [*self.train, *self.validate_, *self.test]

    @model_validator(mode="after")
    def _check(self) -> Self:
        _require_unique(self.all_eras(), "detector.splits.time")
        return self


class DetectorSplitsConfig(_Model):
    time: DetectorTimeSplit = Field(default_factory=DetectorTimeSplit)
    instrument_folds: Annotated[int, Field(ge=2)] = 5


class DetectorConfig(_Model):
    population_top_pct: Annotated[float, Field(gt=0, le=100)] = 5
    label: DetectorLabelConfig = Field(default_factory=DetectorLabelConfig)
    splits: DetectorSplitsConfig = Field(default_factory=DetectorSplitsConfig)
    models: list[Literal["logistic_l2", "tree_depth3"]] = ["logistic_l2", "tree_depth3"]
    baselines: list[Literal["dsr_only", "is_sharpe_only", "is_trades_only"]] = [
        "dsr_only",
        "is_sharpe_only",
        "is_trades_only",
    ]
    robustness_models: list[Literal["logistic_l2_complexity"]] = ["logistic_l2_complexity"]
    bootstrap: PositiveInt = 2000
    bootstrap_cluster: list[str] = ["instrument", "era"]


# ---------------------------------------------------------------------------- api


class ApiConfig(_Model):
    host: str = "127.0.0.1"
    port: Annotated[int, Field(gt=0, lt=65536)] = 8000
    cors_origins: list[str] = ["http://localhost:5173"]
    max_page_size: PositiveInt = 500
    allow_run_start: bool = True


# -------------------------------------------------------------------------- costs


class SideRates(_Model):
    """A rate that differs by side, as a fraction of traded notional."""

    buy: Rate
    sell: Rate


class CappedBrokerage(_Model):
    """Brokerage charged as a rate with a per-order cap in rupees."""

    rate: Rate
    cap_inr: NonNegativeFloat
    assumed_notional_inr: PositiveFloat


class SegmentCosts(_Model):
    """Component rates for one market segment, per side, as fractions of notional."""

    brokerage: Rate | CappedBrokerage
    stt: SideRates
    exchange_txn: Rate
    sebi: Rate
    stamp: SideRates
    gst_rate: Rate
    """Applied to brokerage + sebi + exchange_txn."""
    slippage_bps: NonNegativeFloat
    roll_cost_bps_per_month: NonNegativeFloat = 0.0
    """Applied while a position is held (D11); futures only."""


class CostProfile(_Model):
    """One cost profile: disabled, a full set of segment rates, or a variant of another."""

    enabled: bool = True
    inherit: str | None = None
    slippage_multiplier: NonNegativeFloat = 1.0
    equity_delivery: SegmentCosts | None = None
    index_futures: SegmentCosts | None = None

    @property
    def has_segments(self) -> bool:
        return self.equity_delivery is not None and self.index_futures is not None

    @model_validator(mode="after")
    def _check(self) -> Self:
        any_segment = self.equity_delivery is not None or self.index_futures is not None
        if not self.enabled:
            if self.inherit is not None or any_segment or self.slippage_multiplier != 1.0:
                raise ValueError("a disabled cost profile must set nothing but `enabled: false`")
        elif self.inherit is not None:
            if any_segment:
                raise ValueError("a cost profile sets either `inherit` or segment rates, not both")
        elif not self.has_segments:
            raise ValueError(
                "an enabled cost profile needs `inherit`, "
                "or both `equity_delivery` and `index_futures`"
            )
        return self


class CostsConfig(_Model):
    profiles: dict[str, CostProfile]

    @model_validator(mode="after")
    def _check(self) -> Self:
        for name, profile in self.profiles.items():
            if profile.inherit is None:
                continue
            parent = self.profiles.get(profile.inherit)
            if parent is None:
                raise ValueError(
                    f"cost profile {name!r} inherits unknown profile {profile.inherit!r}"
                )
            if not parent.has_segments:
                raise ValueError(
                    f"cost profile {name!r} must inherit a profile that defines segment rates; "
                    f"{profile.inherit!r} does not"
                )
        return self


# --------------------------------------------------------------------------- grid

Number = int | float


class RangeSpec(_Model):
    """``range: [first, last, step]``, both ends included."""

    range: tuple[Number, Number, Number]

    def _count(self) -> int:
        first, last, step = self.range
        return round((last - first) / step) + 1

    @model_validator(mode="after")
    def _check(self) -> Self:
        first, last, step = self.range
        if step <= 0:
            raise ValueError("range step must be positive")
        if last < first:
            raise ValueError("range last must not be below first")
        steps = (last - first) / step
        if not math.isclose(steps, round(steps), abs_tol=1e-9):
            raise ValueError(
                f"range {list(self.range)}: last is not first plus a whole number of steps"
            )
        return self

    def values(self) -> list[Number]:
        first, _, step = self.range
        n = self._count()
        if all(isinstance(v, int) for v in self.range):
            return [first + i * step for i in range(n)]
        # Rounding removes binary floating-point drift so equal configs give equal values.
        return [round(float(first) + i * float(step), 10) for i in range(n)]


ParamValues = RangeSpec | list[Number]


def expand_values(spec: ParamValues) -> list[Number]:
    """The explicit list of values a grid parameter takes."""
    return spec.values() if isinstance(spec, RangeSpec) else list(spec)


class RiskOverlayConfig(_Model):
    stop_loss_pct: list[PositiveFloat | None]
    max_holding_days: list[PositiveInt | None]

    def n_combinations(self) -> int:
        return len(self.stop_loss_pct) * len(self.max_holding_days)


class GridConfig(_Model):
    seed: NonNegativeInt
    target_size: PositiveInt
    sampling: Literal["random"]
    families: dict[GridFamily, dict[str, ParamValues]]
    risk_overlay: RiskOverlayConfig

    @model_validator(mode="after")
    def _check(self) -> Self:
        for family, params in self.families.items():
            if not params:
                raise ValueError(f"grid family {family!r} has no parameters")
            for name, spec in params.items():
                values = expand_values(spec)
                if not values:
                    raise ValueError(f"grid.families.{family}.{name} has no values")
                _require_unique(values, f"grid.families.{family}.{name}")
        return self

    def family_sizes(self) -> dict[str, int]:
        """Parameter combinations per family, before risk overlays and before any
        validity filtering by the generator."""
        return {
            family: math.prod(len(expand_values(spec)) for spec in params.values())
            for family, params in self.families.items()
        }

    def n_base_combinations(self) -> int:
        return sum(self.family_sizes().values())

    def full_size(self) -> int:
        """Base combinations times risk overlays (D23)."""
        return self.n_base_combinations() * self.risk_overlay.n_combinations()


# ---------------------------------------------------------------------------- llm


def _is_placeholder(value: str) -> bool:
    return not value.strip() or "<" in value or ">" in value


class LLMModelConfig(_Model):
    provider: Provider
    model: str
    structured_output: bool
    training_cutoff: str

    def unpinned_reasons(self) -> list[str]:
        reasons = []
        if _is_placeholder(self.model):
            reasons.append(f"{self.provider}: `model` is a placeholder ({self.model!r})")
        elif "latest" in self.model.lower():
            reasons.append(
                f"{self.provider}: `model` {self.model!r} is an alias; "
                "use a dated or otherwise immutable version string"
            )
        if _is_placeholder(self.training_cutoff):
            reasons.append(
                f"{self.provider}: `training_cutoff` is a placeholder ({self.training_cutoff!r})"
            )
        return reasons


class LeakageCheckConfig(_Model):
    enabled: bool
    per_model: PositiveInt
    temperature: NonNegativeFloat
    prompt_style: PromptStyle
    prompt_bank: str


class FreeCodeConfig(_Model):
    enabled: bool
    per_cell: PositiveInt
    timeout_s: PositiveFloat
    memory_mb: PositiveInt


class LLMConfig(_Model):
    budget_usd: PositiveFloat
    per_cell: PositiveInt
    temperatures: list[NonNegativeFloat]
    prompt_styles: list[PromptStyle]
    max_output_tokens: PositiveInt
    concurrency: PositiveInt
    transport_retries: NonNegativeInt
    models: list[LLMModelConfig]
    prompt_bank: str
    guardrail_text: str
    system_prompt: str
    leakage_check: LeakageCheckConfig
    free_code: FreeCodeConfig

    @model_validator(mode="after")
    def _check(self) -> Self:
        if not self.models:
            raise ValueError("llm.models must not be empty")
        if not self.temperatures:
            raise ValueError("llm.temperatures must not be empty")
        if not self.prompt_styles:
            raise ValueError("llm.prompt_styles must not be empty")
        _require_unique(self.temperatures, "llm.temperatures")
        _require_unique(self.prompt_styles, "llm.prompt_styles")
        # D31: structured output must be uniform across the pool.
        if len({m.structured_output for m in self.models}) > 1:
            raise ValueError(
                "llm.models differ in `structured_output`; it must be the same for every "
                "model in a pool (D31)"
            )
        # D32: the blind sub-pool is compared with a matching named cell, which must exist.
        leak = self.leakage_check
        if leak.enabled:
            if leak.temperature not in self.temperatures:
                raise ValueError("llm.leakage_check.temperature is not in llm.temperatures")
            if leak.prompt_style not in self.prompt_styles:
                raise ValueError("llm.leakage_check.prompt_style is not in llm.prompt_styles")
        return self

    def unpinned_reasons(self) -> list[str]:
        """Why this config cannot be used for generation yet; empty when fully pinned."""
        return [reason for m in self.models for reason in m.unpinned_reasons()]

    def require_pinned(self) -> None:
        """Raise unless every model version and training cutoff is pinned (L1, L6, D32).

        Called by the generation commands. The committed ``llm.yaml`` carries
        placeholders until the pilot, so plain loading does not enforce this.
        """
        reasons = self.unpinned_reasons()
        if reasons:
            raise ConfigError("llm config is not pinned: " + "; ".join(reasons))


# ---------------------------------------------------------------------- top level


class Config(_Model):
    """A fully merged and validated configuration."""

    experiment: ExperimentName | None = None
    seed: NonNegativeInt | None = None
    pools: dict[str, str] = {}

    data: DataConfig = Field(default_factory=DataConfig)
    kite: KiteConfig = Field(default_factory=KiteConfig)
    splits: SplitsConfig = Field(default_factory=SplitsConfig)
    backtest: BacktestConfig = Field(default_factory=BacktestConfig)
    synth: SynthConfig = Field(default_factory=SynthConfig)
    selection: SelectionConfig = Field(default_factory=SelectionConfig)
    metrics: MetricsConfig = Field(default_factory=MetricsConfig)
    detector: DetectorConfig = Field(default_factory=DetectorConfig)
    api: ApiConfig = Field(default_factory=ApiConfig)

    costs: CostsConfig | None = None
    grid: GridConfig | None = None
    llm: LLMConfig | None = None

    @model_validator(mode="after")
    def _check(self) -> Self:
        if not self.data.start < self.splits.holdout_start <= self.data.freeze_date:
            raise ValueError(
                "splits.holdout_start must be after data.start and not after data.freeze_date"
            )
        for name in self.detector.splits.time.all_eras():
            if name not in self.splits.eras:
                raise ValueError(f"detector.splits.time names undefined era {name!r}")
        if self.costs is not None:
            for name in self.backtest.cost_profiles:
                if name not in self.costs.profiles:
                    raise ValueError(
                        f"backtest.cost_profiles names {name!r}, "
                        "which costs.profiles does not define"
                    )
        if self.experiment is not None and self.seed is None:
            raise ValueError("an experiment config must set `seed`")
        return self

    @property
    def is_holdout(self) -> bool:
        return self.experiment == HOLDOUT_EXPERIMENT
