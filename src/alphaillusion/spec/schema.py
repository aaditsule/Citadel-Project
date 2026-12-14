"""The strategy spec: pydantic models that are the schema's source of truth.

Reference: docs/STRATEGY_SPEC.md sections 2 and 3. These models carry every rule that
a JSON Schema can express (types, ranges, enums, required fields, no unknown fields),
so the exported schema and the models accept the same documents. Rules that need the
whole spec (refs resolve, depth, counts) are in ``validation.py``.

Number handling (D35): a JSON number is required wherever a number is expected, so
strings and booleans are rejected; a whole-number float such as ``14.0`` is accepted
for an integer field, as in JSON Schema. An explicit ``null`` for an optional field
means the field is absent.
"""

from __future__ import annotations

from typing import Annotated, Any, Literal

from pydantic import BaseModel, BeforeValidator, ConfigDict, Discriminator, Field, StrictStr, Tag
from pydantic_core import PydanticCustomError

SPEC_VERSION = 1

PriceField = Literal["open", "high", "low", "close"]
InputField = Literal["open", "high", "low", "close", "volume"]
Direction = Literal["long_only", "long_short"]
ComparisonOp = Literal["gt", "lt", "ge", "le", "cross_above", "cross_below"]
LogicalOp = Literal["and", "or"]


def _json_number(value: Any) -> Any:
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise PydanticCustomError("not_a_number", "Input should be a JSON number")
    return value


_Number = BeforeValidator(_json_number)

Period1To400 = Annotated[int, _Number, Field(ge=1, le=400)]
Period2To100 = Annotated[int, _Number, Field(ge=2, le=100)]
Period2To400 = Annotated[int, _Number, Field(ge=2, le=400)]
Period3To400 = Annotated[int, _Number, Field(ge=3, le=400)]
Period5To400 = Annotated[int, _Number, Field(ge=5, le=400)]
BandWidth = Annotated[float, _Number, Field(ge=0.5, le=4.0)]
Lag = Annotated[int, _Number, Field(ge=0, le=20)]
Constant = Annotated[float, _Number, Field(allow_inf_nan=False)]
StopLossPct = Annotated[float, _Number, Field(ge=0.5, le=50)]
TakeProfitPct = Annotated[float, _Number, Field(ge=0.5, le=200)]
HoldingDays = Annotated[int, _Number, Field(ge=1, le=250)]
SpecVersion = Annotated[int, _Number, Field(ge=SPEC_VERSION, le=SPEC_VERSION)]
IndicatorId = Annotated[StrictStr, Field(min_length=1)]


class _Node(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


# --------------------------------------------------------------------- indicators


class PeriodParams1To400(_Node):
    period: Period1To400


class PeriodParams2To100(_Node):
    period: Period2To100


class PeriodParams2To400(_Node):
    period: Period2To400


class PeriodParams5To400(_Node):
    period: Period5To400


class MacdParams(_Node):
    """``fast < slow`` is checked in the semantic stage."""

    fast: Period2To100
    slow: Period3To400
    signal: Period2To100


class BBandsParams(_Node):
    period: Period5To400
    k: BandWidth


class _Indicator(_Node):
    id: IndicatorId
    input: InputField = "close"


class WindowIndicator(_Indicator):
    """``sma``, ``ema``: moving average of ``input``. ``stddev``: rolling standard
    deviation of returns. ``highest``, ``lowest``: rolling max / min of ``input`` over the
    previous ``period`` bars, excluding the current bar."""

    type: Literal["sma", "ema", "stddev", "highest", "lowest"]
    params: PeriodParams2To400


class RsiIndicator(_Indicator):
    """Relative strength index, 0-100."""

    type: Literal["rsi"]
    params: PeriodParams2To100


class RocIndicator(_Indicator):
    """Percent change over ``period``."""

    type: Literal["roc"]
    params: PeriodParams1To400


class ZscoreIndicator(_Indicator):
    """(input - mean) / std."""

    type: Literal["zscore"]
    params: PeriodParams5To400


class AtrIndicator(_Indicator):
    """Average true range. ``input`` is accepted and ignored."""

    type: Literal["atr"]
    params: PeriodParams2To100


class MacdIndicator(_Indicator):
    type: Literal["macd"]
    params: MacdParams
    output: Literal["line", "signal", "hist"]


class BBandsIndicator(_Indicator):
    type: Literal["bbands"]
    params: BBandsParams
    output: Literal["upper", "middle", "lower"]


IndicatorSpec = Annotated[
    WindowIndicator
    | RsiIndicator
    | RocIndicator
    | ZscoreIndicator
    | AtrIndicator
    | MacdIndicator
    | BBandsIndicator,
    Field(discriminator="type"),
]

INDICATOR_TYPES = (
    "sma",
    "ema",
    "rsi",
    "roc",
    "stddev",
    "zscore",
    "atr",
    "highest",
    "lowest",
    "macd",
    "bbands",
)

# ----------------------------------------------------------------------- operands


class RefOperand(_Node):
    """An indicator value, ``lag`` bars before the signal bar."""

    ref: IndicatorId
    lag: Lag = 0


class PriceOperand(_Node):
    """A price, ``lag`` bars before the signal bar."""

    price: PriceField
    lag: Lag = 0


class ConstOperand(_Node):
    const: Constant


_OPERAND_KEYS = ("ref", "price", "const")


def _operand_tag(value: Any) -> str | None:
    if isinstance(value, dict):
        present = [key for key in _OPERAND_KEYS if key in value]
        return present[0] if len(present) == 1 else None
    if isinstance(value, RefOperand):
        return "ref"
    if isinstance(value, PriceOperand):
        return "price"
    if isinstance(value, ConstOperand):
        return "const"
    return None


Operand = Annotated[
    Annotated[RefOperand, Tag("ref")]
    | Annotated[PriceOperand, Tag("price")]
    | Annotated[ConstOperand, Tag("const")],
    Discriminator(
        _operand_tag,
        custom_error_type="bad_operand",
        custom_error_message="An operand has exactly one of `ref`, `price` or `const`",
    ),
]

# --------------------------------------------------------------------- conditions


class Comparison(_Node):
    """A comparison on the signal bar, or a cross between the previous bar and it."""

    op: ComparisonOp
    left: Operand
    right: Operand


class Logical(_Node):
    op: LogicalOp
    args: list[Condition] = Field(min_length=2, max_length=6)


class Not(_Node):
    op: Literal["not"]
    arg: Condition


Condition = Annotated[Comparison | Logical | Not, Field(discriminator="op")]

Logical.model_rebuild()
Not.model_rebuild()

# --------------------------------------------------------------------------- spec


class Risk(_Node):
    """Risk exits, evaluated on closes and filled at the next open."""

    stop_loss_pct: StopLossPct | None = None
    take_profit_pct: TakeProfitPct | None = None
    max_holding_days: HoldingDays | None = None


class StrategySpec(_Node):
    """One strategy. The instrument is bound at backtest time."""

    spec_version: SpecVersion
    name: StrictStr = Field(min_length=1, max_length=80)
    description: StrictStr | None = Field(default=None, max_length=300)
    direction: Direction
    indicators: list[IndicatorSpec] = Field(min_length=1, max_length=8)
    entry: Condition
    exit: Condition
    short_entry: Condition | None = None
    short_exit: Condition | None = None
    risk: Risk | None = None
