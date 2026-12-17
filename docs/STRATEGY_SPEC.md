# STRATEGY_SPEC — The Strategy Specification

Both generators emit this JSON format. One schema validates both. One backtester runs both. That shared path is what makes the grid-vs-LLM comparison fair.

The schema's source of truth is the pydantic model in `alphaillusion/spec/schema.py`; a JSON Schema file is exported from it to `schemas/strategy_spec.v1.json` and is what the LLM is shown.

The exported file is JSON Schema draft 2020-12, written by `alpha spec export-schema` and committed; a test fails if it is out of date. Two things about it matter for the experiment:

- **It expresses the schema stage only.** A JSON Schema cannot state that refs resolve or that a tree is at most 4 deep. Those whole-spec rules (section 4, semantic stage) are written into the schema as `description` text, so the model is told them, but only `parse_and_validate` enforces them.
- **Its descriptions are prompt text.** They come from the class docstrings and field descriptions in `schema.py`: what each indicator and operator means, and the whole-spec rules. Changing one changes what the LLM reads, so they are reviewed with the prompt bank (L3) and frozen with the spec (section 11).

## 1. Design constraints

- **Closed vocabulary.** A fixed list of indicators and operators. No free expressions, no code.
- **No look-ahead by construction.** Every operand refers to data at or before the signal bar.
- **Daily bars, one instrument.** A spec describes logic; the instrument is bound at backtest time.
- **Countable complexity.** The number of free parameters is computed mechanically from the spec.

## 2. Structure

```json
{
  "spec_version": 1,
  "name": "RSI dip with trend filter",
  "description": "Buy oversold dips while above the 200-day average.",
  "direction": "long_only",
  "indicators": [
    { "id": "rsi14",  "type": "rsi", "input": "close", "params": { "period": 14 } },
    { "id": "sma200", "type": "sma", "input": "close", "params": { "period": 200 } }
  ],
  "entry": {
    "op": "and",
    "args": [
      { "op": "lt", "left": { "ref": "rsi14" }, "right": { "const": 30 } },
      { "op": "gt", "left": { "price": "close" }, "right": { "ref": "sma200" } }
    ]
  },
  "exit": {
    "op": "gt", "left": { "ref": "rsi14" }, "right": { "const": 55 }
  },
  "risk": { "stop_loss_pct": 5.0, "take_profit_pct": null, "max_holding_days": 20 }
}
```

## 3. Fields

| Field | Type | Required | Rules |
| --- | --- | --- | --- |
| `spec_version` | int | yes | Must equal `1` |
| `name` | string | yes | 1–80 characters |
| `description` | string | no | ≤ 300 characters; never parsed |
| `direction` | enum | yes | `long_only` or `long_short` |
| `indicators` | array | yes | 1–8 items; unique `id`s |
| `entry` | condition | yes | Long entry condition |
| `exit` | condition | yes | Long exit condition |
| `short_entry`, `short_exit` | condition | only if `long_short` | Required for `long_short`, forbidden otherwise |
| `risk` | object | no | All members optional and nullable |

### Indicators

| `type` | `params` | Output |
| --- | --- | --- |
| `sma`, `ema` | `period` 2–400 | Moving average of `input` |
| `rsi` | `period` 2–100 | 0–100 |
| `roc` | `period` 1–400 | Percent change over `period` |
| `stddev` | `period` 2–400 | Rolling standard deviation of daily returns in percent, not annualised |
| `zscore` | `period` 5–400 | (input − mean) / std |
| `atr` | `period` 2–100 | Average true range |
| `highest`, `lowest` | `period` 2–400 | Rolling max / min of `input` over the **previous** `period` bars, excluding the current bar |
| `macd` | `fast` 2–100, `slow` 3–400, `signal` 2–100; `fast < slow` | Component selected by `output`: `line`, `signal`, `hist` |
| `bbands` | `period` 5–400, `k` 0.5–4.0 | Component selected by `output`: `upper`, `middle`, `lower` |

`output` is a member of the indicator object, beside `params`: `{ "id": "m", "type": "macd", "params": { "fast": 12, "slow": 26, "signal": 9 }, "output": "hist" }`. It is required for `macd` and `bbands` and is an unknown field on every other type. An indicator `id` is any non-empty string.

`input` is one of `open`, `high`, `low`, `close`, `volume`; default `close`. `atr` ignores `input`. `volume` is invalid for index instruments, which have no volume; such specs are valid but are marked `not_applicable` for indices at backtest time.

Exact definitions (D50), implemented in `alphaillusion/backtest/indicators.py`. *x* is the input, *n* the period:

| `type` | Definition | Bars without a value at the start |
| --- | --- | --- |
| `sma` | Mean of the last *n* values | *n* − 1 |
| `ema` | Starts at the mean of the first *n* values, then moves by 2/(*n*+1) of the distance to *x* | *n* − 1 |
| `rsi` | 100·U/(U+D), where U and D are Wilder averages of the upward and downward changes: the mean of the first *n* changes, then moving by 1/*n* of the distance. 50 if nothing has moved | *n* |
| `roc` | 100·(*x*/*x* of *n* bars before − 1) | *n* |
| `stddev` | Sample standard deviation (`ddof = 1`) of the last *n* values of `roc` with period 1 | *n* |
| `zscore` | (*x* − mean)/standard deviation of the last *n* values, population (`ddof = 0`) | *n* − 1 |
| `atr` | Wilder average of the true range, which starts at the second bar | *n* |
| `highest`, `lowest` | Over the *n* bars before the current one | *n* |
| `macd` | `line` = EMA(fast) − EMA(slow); `signal` = EMA of the line; `hist` = line − signal | slow − 1 for `line`, slow + signal − 2 for the others |
| `bbands` | Mean ± *k* population standard deviations (`ddof = 0`) | *n* − 1 |

A division by zero (a `zscore` of a window that did not move, a `roc` from zero volume) gives no value.

### Conditions

A condition is either a comparison or a logical node.

| `op` | Shape | Meaning |
| --- | --- | --- |
| `gt`, `lt`, `ge`, `le` | `left`, `right` operands | Comparison on the signal bar |
| `cross_above`, `cross_below` | `left`, `right` operands | Left crosses right between the previous bar and the signal bar |
| `and`, `or` | `args`: 2–6 conditions | Logical combination |
| `not` | `arg`: one condition | Negation |

`cross_above` is true when left ≤ right on the previous bar and left > right on the signal bar; `cross_below` when left ≥ right and then left < right. A comparison with an operand that has no value is unknown, which is neither true nor false: `not` keeps it unknown, `and` is false as soon as one argument is false, `or` is true as soon as one is true. A signal needs the whole condition to be true (D51).

Maximum nesting depth: 4, where depth is the number of nodes on the longest path from the root of a condition tree to a comparison: a lone comparison has depth 1, and `and` of two comparisons has depth 2 (D33). Maximum comparisons per spec: 12, counted across all of its condition trees.

### Operands

| Form | Meaning |
| --- | --- |
| `{ "ref": "<indicator id>" }` | Indicator value |
| `{ "price": "open" \| "high" \| "low" \| "close" }` | Price on the signal bar |
| `{ "const": <number> }` | Constant |

Any operand except `const` may carry `"lag": k` with k in 0–20, meaning the value *k* bars before the signal bar. A comparison of two `const` operands is invalid.

### Risk

| Member | Range | Behaviour |
| --- | --- | --- |
| `stop_loss_pct` | 0.5–50 | Exit when the close is this far against the entry price |
| `take_profit_pct` | 0.5–200 | Exit when the close is this far in favour |
| `max_holding_days` | 1–250 | Exit after this many bars in the position |

Risk exits are evaluated on closes and filled at the next open, like every other signal.

### Strictness

- A field the schema does not define makes the spec invalid, at every level (D34).
- Numbers must be JSON numbers: `"14"` and `true` are rejected. A whole-number float such as `14.0` is accepted where an integer is expected; `14.5` is not (D35).
- An explicit `null` for an optional field (`description`, `risk`, `short_entry`, `short_exit`, any risk member) means the field is absent (D35).
- `NaN` and `Infinity` are not JSON, and a JSON object that repeats a key is rejected.

## 4. Validation

Validation is two-stage. Both stages run for both generators.

1. **Schema:** types, ranges, enums, required fields.
2. **Semantic:** every `ref` resolves; no unused indicators; `fast < slow`; depth and count limits; `long_short` has both short conditions.

Result is `valid` or `invalid` with a list of machine-readable reason codes. Reason codes are logged because the mix of failure reasons per model is a reportable result.

The semantic stage runs only on a spec that passed the schema stage. Within a stage every reason that applies is reported, once each, in alphabetical order.

| Stage | Code | Meaning |
| --- | --- | --- |
| Parse | `not_json` | The text is not one JSON value (prose around it, truncated, `NaN`, empty) |
| Parse | `duplicate_key` | A JSON object repeats a key |
| Parse | `not_object` | Valid JSON, but not an object |
| Schema | `missing_field` | A required field is absent, including a condition without `op` |
| Schema | `unknown_field` | A field the schema does not define (D34), including `lag` on a `const` |
| Schema | `wrong_type` | A value of the wrong JSON type, or a fractional value for an integer |
| Schema | `bad_spec_version` | `spec_version` is not `1` |
| Schema | `bad_enum_value` | `direction`, `input`, `price` or `output` outside its list |
| Schema | `unknown_indicator_type` | Indicator `type` outside the vocabulary |
| Schema | `unknown_op` | Condition `op` outside the vocabulary |
| Schema | `bad_operand` | An operand without exactly one of `ref`, `price`, `const` |
| Schema | `param_out_of_range` | An indicator parameter, `lag` or risk member outside its range |
| Schema | `bad_array_length` | `indicators` not 1–8 items, or `and`/`or` `args` not 2–6 |
| Schema | `bad_string_length` | `name`, `description` or an indicator `id` outside its length |
| Semantic | `duplicate_indicator_id` | Two indicators share an `id` |
| Semantic | `unknown_ref` | A `ref` names no indicator |
| Semantic | `unused_indicator` | An indicator no condition refers to |
| Semantic | `macd_fast_not_below_slow` | `macd` with `fast >= slow` |
| Semantic | `const_comparison` | A comparison of two `const` operands |
| Semantic | `depth_exceeded` | A condition tree deeper than 4 (D33) |
| Semantic | `too_many_comparisons` | More than 12 comparisons in the spec |
| Semantic | `missing_short_condition` | `long_short` without both `short_entry` and `short_exit` |
| Semantic | `unexpected_short_condition` | `long_only` with a short condition |

Changing this list changes a reported result; after the first LLM pool it is frozen with the spec (section 11).

## 5. Canonical form and hash

`spec_hash` identifies a strategy's logic.

1. Drop `name` and `description`.
2. Rename indicator ids to `i0, i1, …` in order of first use; update refs.
3. Sort `args` of `and`/`or` by their canonical JSON string.
4. Serialise with sorted keys, no whitespace, numbers in shortest round-trip form.
5. `spec_hash` = first 16 hex characters of SHA-256 of that string.

Steps 2 and 3 depend on each other (the sort order depends on the ids, and first use depends on the sort order), so the implementation fixes the detail as follows:

- An indicator is reduced to its **definition**: `type`, `input`, `params` and, for `macd` and `bbands`, `output`. `atr` ignores its input, so its input is written as `close`. Indicators with equal definitions are one indicator (D36).
- `args` are sorted, innermost first, by the canonical JSON string of each argument written with every `ref` replaced by the definition it points to. The order therefore depends on no id.
- The sorted trees are then walked in the order `entry`, `exit`, `short_entry`, `short_exit`, depth first and left before right, and definitions are named `i0, i1, …` at first use. `indicators` lists them in that order.
- Left out of the canonical form: a `lag` of 0, null risk members, a `risk` with no members, absent short conditions. `input` is always written.
- Numbers: a whole-number value is written as an integer (`30.0` and `30` both give `30`); any other value uses the shortest decimal text that reads back to the same float.
- The string is hashed as UTF-8.

The canonical form is not normalised further: `gt(a, b)` and `lt(b, a)`, or a doubled `not`, hash differently.

Canonical JSON has no `name`, so it is not itself a valid spec. `spec_from_canonical` rebuilds a spec from it under the fixed name `canonical`; that spec has the same hash.

Two LLM outputs with the same `spec_hash` are the same strategy. Duplicates stay in the pool and the trial log, since a user would see them, and are flagged by the shared hash.

## 6. Complexity measures

Computed by `alphaillusion/spec/complexity.py` and stored per strategy.

| Measure | Definition |
| --- | --- |
| `n_params` | Count of free numeric values: every indicator parameter, every `const`, every non-zero `lag`, every non-null risk member |
| `n_indicators` | Length of `indicators` |
| `n_conditions` | Count of comparison nodes across all condition trees |
| `depth` | Maximum nesting depth of any condition tree |

`n_params` is the "number of parameters" in the plan and the paper.

The measures are taken on the spec as written, not on its canonical form: an indicator declared twice counts twice. A `const` of 0 counts; a `lag` of 0 and a null risk member do not. `depth` follows D33.

## 7. Parameter perturbation

For the `param_sensitivity` feature, each free numeric value is moved by −10% and +10% in turn (integers rounded away from the original, clipped to the valid range), one at a time. Perturbed specs that fail validation are skipped. See `SDD.md` §6.4.

In detail:

- The free numeric values are exactly those counted by `n_params`, taken in a fixed order: indicator parameters in listed order, then the condition trees (`entry`, `exit`, `short_entry`, `short_exit`; left operand before right), then the risk members. For each, the lower value comes first.
- An integer *v* becomes ⌊0.9·*v*⌋ and ⌈1.1·*v*⌉, so it always moves by at least 1: 14 gives 12 and 16; 20 gives 18 and 22. A non-integer *v* becomes 0.9·*v* and 1.1·*v*: 30 gives 27 and 33.
- After clipping, a value equal to the original is dropped. This happens for a `const` of 0 and for a value already at the edge of its range (a period of 2 has no lower variant).
- A non-zero `lag` is perturbed like any integer and may reach 0.
- A variant that fails validation, such as a `macd` whose fast period reaches its slow period, is dropped. Every remaining variant differs from the original in exactly one value.
- The percentage is `backtest.perturbation_pct`.


## 8. Grid families

The grid generator emits specs from these families. Parameter ranges live in `configs/grid.yaml`.

| Family | Free parameters | `entry` | `exit` |
| --- | --- | --- | --- |
| `sma_cross`, `ema_cross` | fast, slow | fast average `cross_above` slow | fast `cross_below` slow |
| `price_vs_ma` | period | close `gt` its SMA | close `lt` its SMA |
| `rsi_revert` | period, entry level, exit level | RSI `lt` entry level | RSI `gt` exit level |
| `bb_revert` | period, k | close `lt` lower band | close `gt` middle band |
| `donchian` | entry lookback, exit lookback | close `gt` `highest` of `high` over the entry lookback | close `lt` `lowest` of `low` over the exit lookback |
| `roc_mom` | period, threshold | ROC `gt` threshold | ROC `lt` the same threshold |
| `macd_cross` | fast, slow, signal | `line` `cross_above` `signal` | `line` `cross_below` `signal` |

All are `long_only`, and every `input` not named above is `close` (D56).

Every base combination is crossed with a risk overlay (D23): `stop_loss_pct` in {none, 5, 10} and `max_holding_days` in {none, 20}. A non-null overlay member counts toward `n_params` like any other risk member.

## 9. What the LLM is told

The LLM generator's system message contains: the task ("return one strategy as JSON matching this schema"), the exported JSON Schema, and one neutral formatting example that is not a sensible strategy, so it cannot anchor the model. The user message is the novice prompt. Provider structured-output modes are not used (D31); the schema in the system message is the only format guidance. The exact text is versioned in `prompts/` and published with the paper.

## 10. Free-code subset (robustness only)

For D6's robustness subset, the model returns a Python function `signals(df) -> pd.Series` of target positions in {−1, 0, 1}. It runs in a subprocess with no network, a CPU and memory limit, and a whitelist of imports (`numpy`, `pandas`). A look-ahead test (truncate the future, confirm past signals do not change) rejects offending code. `n_params` for free code is the count of numeric literals in the function body, excluding 0 and 1.

## 11. Versioning

Any change to vocabulary, ranges or canonicalisation bumps `spec_version` and invalidates stored hashes. After the first LLM pool is generated the spec is frozen for the paper.
