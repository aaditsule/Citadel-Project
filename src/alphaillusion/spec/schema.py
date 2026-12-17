"""The strategy spec: pydantic models that are the schema's source of truth.

Reference: docs/STRATEGY_SPEC.md sections 2 and 3. These models carry every rule that
a JSON Schema can express (types, ranges, enums, required fields, no unknown fields),
so the exported schema and the models accept the same documents. Rules that need the
whole spec (refs resolve, depth, counts) are in ``validation.py``.

**The class docstrings and field descriptions in this module are prompt text.** They
are exported into ``schemas/strategy_spec.v1.json``, which is what the LLM is shown
(docs/STRATEGY_SPEC.md section 9). Changing one changes the prompt; after the first
LLM pool exists they are frozen with the spec.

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

# In each alias below the Field comes before _Number. In that order the range attaches
# to the int/float schema and is exported as JSON Schema `minimum`/`maximum`; the other
# way round pydantic still enforces it but exports it under non-standard keys.

Period1To400 = Annotated[int, Field(ge=1, le=400), _Number]
Period2To100 = Annotated[int, Field(ge=2, le=100), _Number]
Period2To400 = Annotated[int, Field(ge=2, le=400), _Number]
Period3To400 = Annotated[int, Field(ge=3, le=400), _Number]
Period5To400 = Annotated[int, Field(ge=5, le=400), _Number]
BandWidth = Annotated[float, Field(ge=0.5, le=4.0), _Number]
Lag = Annotated[int, Field(ge=0, le=20), _Number]
Constant = Annotated[float, Field(allow_inf_nan=False), _Number]
StopLossPct = Annotated[float, Field(ge=0.5, le=50), _Number]
TakeProfitPct = Annotated[float, Field(ge=0.5, le=200), _Number]
HoldingDays = Annotated[int, Field(ge=1, le=250), _Number]
SpecVersion = Annotated[int, Field(ge=SPEC_VERSION, le=SPEC_VERSION), _Number]
IndicatorId = Annotated[StrictStr, Field(min_length=1)]

_ID = "Name of this indicator. Conditions refer to it with `ref`. Must be unique."
_INPUT = "Series the indicator is computed on. `volume` is not available for index instruments."
_LAG = "Number of bars before the signal bar to read the value from. 0 is the signal bar."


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
    """`fast` must be less than `slow`."""

    fast: Period2To100
    slow: Period3To400
    signal: Period2To100


class BBandsParams(_Node):
    period: Period5To400
    k: BandWidth = Field(description="Band width in standard deviations.")


class _Indicator(_Node):
    id: IndicatorId = Field(description=_ID)
    input: InputField = Field(default="close", description=_INPUT)


class WindowIndicator(_Indicator):
    """`sma`, `ema`: moving average of `input`. `stddev`: rolling standard deviation of
    daily returns in percent, not annualised. `highest`, `lowest`: rolling maximum /
    minimum of `input` over the previous `period` bars, excluding the current bar."""

    type: Literal["sma", "ema", "stddev", "highest", "lowest"]
    params: PeriodParams2To400


class RsiIndicator(_Indicator):
    """Relative strength index, from 0 to 100."""

    type: Literal["rsi"]
    params: PeriodParams2To100


class RocIndicator(_Indicator):
    """Rate of change: percent change of `input` over `period` bars."""

    type: Literal["roc"]
    params: PeriodParams1To400


class ZscoreIndicator(_Indicator):
    """Z-score: (input - rolling mean) / rolling standard deviation."""

    type: Literal["zscore"]
    params: PeriodParams5To400


class AtrIndicator(_Indicator):
    """Average true range. `input` is ignored."""

    type: Literal["atr"]
    params: PeriodParams2To100


class MacdIndicator(_Indicator):
    """MACD. `output` selects the component: the MACD line, its signal line, or the
    histogram (line minus signal)."""

    type: Literal["macd"]
    params: MacdParams
    output: Literal["line", "signal", "hist"]


class BBandsIndicator(_Indicator):
    """Bollinger bands. `output` selects the component: the upper band, the middle
    band (the moving average), or the lower band."""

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
    """The value of an indicator."""

    ref: IndicatorId = Field(description="The `id` of an indicator in `indicators`.")
    lag: Lag = Field(default=0, description=_LAG)


class PriceOperand(_Node):
    """A price of the instrument."""

    price: PriceField
    lag: Lag = Field(default=0, description=_LAG)


class ConstOperand(_Node):
    """A constant number."""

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
    """Compares two operands. `gt`, `lt`, `ge`, `le`: left is greater than, less than,
    at least, at most right on the signal bar. `cross_above`, `cross_below`: left
    crosses above / below right between the previous bar and the signal bar. The two
    operands must not both be constants."""

    op: ComparisonOp
    left: Operand
    right: Operand


class Logical(_Node):
    """True when all (`and`) or any (`or`) of 2 to 6 conditions are true."""

    op: LogicalOp
    args: list[Condition] = Field(min_length=2, max_length=6)


class Not(_Node):
    """True when the condition is false."""

    op: Literal["not"]
    arg: Condition


Condition = Annotated[Comparison | Logical | Not, Field(discriminator="op")]

Logical.model_rebuild()
Not.model_rebuild()

# --------------------------------------------------------------------------- spec


class Risk(_Node):
    """Optional exits. Each is checked on the close and may be null."""

    stop_loss_pct: StopLossPct | None = Field(
        default=None,
        description="Exit when the close is this many percent against the entry price.",
    )
    take_profit_pct: TakeProfitPct | None = Field(
        default=None,
        description="Exit when the close is this many percent in favour of the entry price.",
    )
    max_holding_days: HoldingDays | None = Field(
        default=None, description="Exit after this many bars in the position."
    )


class StrategySpec(_Node):
    """One trading strategy on daily bars for a single instrument.

    Rules beyond the field types: every indicator must be used by at least one
    condition; every `ref` must be the `id` of an indicator; indicator ids are unique.
    `short_entry` and `short_exit` are both required when `direction` is `long_short`
    and must both be absent when it is `long_only`. All conditions together contain at
    most 12 comparisons. A condition is nested at most 4 levels deep, counting the
    comparison itself as one level. No field other than those defined here is allowed.
    """

    spec_version: SpecVersion = Field(description="Always 1.")
    name: StrictStr = Field(min_length=1, max_length=80, description="Short name.")
    description: StrictStr | None = Field(
        default=None, max_length=300, description="Optional plain-language summary."
    )
    direction: Direction = Field(
        description="`long_only`: long or flat. `long_short`: long, short or flat."
    )
    indicators: list[IndicatorSpec] = Field(min_length=1, max_length=8)
    entry: Condition = Field(description="Condition to open a long position.")
    exit: Condition = Field(description="Condition to close a long position.")
    short_entry: Condition | None = Field(
        default=None, description="Condition to open a short position."
    )
    short_exit: Condition | None = Field(
        default=None, description="Condition to close a short position."
    )
    risk: Risk | None = None
