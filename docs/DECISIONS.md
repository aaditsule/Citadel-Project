# DECISIONS — Decision Log

Each entry records one decision, its status and its reason. **Decided** entries are binding for the build. **Proposed** entries were introduced while writing these build documents; the build proceeds on them, but each needs the owner's confirmation and each is isolated behind config so reversing it is cheap.

To change a decision: add a new dated entry that supersedes the old one. Do not edit history.

## Summary

| ID | Decision | Status | Outcome |
| --- | --- | --- | --- |
| D1 | Which LLMs | Decided | Closed API models only (Claude, GPT, Gemini) |
| D2 | Stock universe | Decided | Nifty 100 |
| D3 | Bar frequency | Decided 2026-12-09 | Daily main; minute as robustness |
| D4 | Survivorship bias | Decided 2026-12-09 | Index-level headline; stock results with stated limitation |
| D5 | — | Not used | The plan's numbering skips D5; the ID stays reserved |
| D6 | LLM output format | Decided | JSON strategy spec primary; free-code subset as robustness |
| D7 | Backtester | Decided 2026-12-09 | Own vectorised engine, cross-checked against vectorbt |
| D8 | Guardrail intervention | Decided | Included |
| D9 | OOS failure label | Decided 2026-12-09 | Both; primary OOS Sharpe ≤ 0, robustness OOS < 50% of IS |
| D10 | LLM sampling design | Decided 2026-12-09 | Pilot at 500 strategies per cell, then scale |
| D11 | Index return series | Confirmed 2026-12-15 | Spot index returns with futures costs; continuous futures as robustness |
| D12 | N_eff estimator | Confirmed 2026-12-15 | Eigenvalue participation ratio primary; clustering as robustness |
| D13 | Era and holdout dates | Confirmed 2026-12-15 | Three development eras + one holdout era (24 months) |
| D14 | Execution model | Confirmed 2026-12-15 | Signal at close *t*, fill at open *t+1*; stocks long/flat, index long/short |
| D15 | Generation decoupled from data | Confirmed 2026-12-15 | LLM never sees prices; one pool is backtested on real and signal-free data |
| D16 | No repair of invalid LLM output | Confirmed 2026-12-15 | Invalid specs are logged and counted, never retried with feedback |
| D17 | Detector population and model | Confirmed 2026-12-15 | Top 5% by IS Sharpe per group; L2 logistic regression |
| D18 | Signal-free construction | Confirmed 2026-12-15 | Demeaned day-shuffle of real bars primary; Gaussian as second; amended by D49 |
| D19 | Tech stack | Confirmed 2026-12-15 | Python + FastAPI + Parquet/DuckDB; React + TypeScript + Vite |
| D20 | Dashboard write access | Confirmed 2026-12-15 | Dashboard may start development runs; LLM generation and holdout are CLI-only |
| D21 | Minimum trade count for winners | Confirmed 2026-12-15 | ≥ 10 IS trades to be eligible as "best of N" |
| D22 | Risk-free rate | Confirmed 2026-12-15 | 0 in Sharpe calculations |
| D23 | Grid size | Decided 2026-12-12 | Denser grid with risk overlays: 13,962 strategies; pool is a random draw of 9,000 |
| D24 | Failure label (supersedes D9) | Decided 2026-12-12 | Primary: OOS excess Sharpe ≤ 0 against exposure-matched buy-and-hold; D9's two labels become robustness |
| D25 | RQ2 and H3 wording | Decided 2026-12-12 | Directional: inflation tracks N_eff (H3a); LLM pool has lower N_eff than grid (H3b) |
| D26 | Role of complexity | Decided 2026-12-12 | Not a hypothesis and not a primary detector feature; H4 is about pool diversity |
| D27 | Scope statement | Decided 2026-12-12 | Title unchanged; paper states it studies blind generation, not iterative refinement |
| D28 | Third signal-free method (extends D18) | Decided 2026-12-12 | `sign_flip` added; shuffle stays primary |
| D29 | Uncertainty and best-of-N cap | Decided 2026-12-12 | N capped at one tenth of pool size; cluster bootstrap by (instrument, era) |
| D30 | Detector baselines (extends D17) | Decided 2026-12-12 | IS-Sharpe-only and trade-count-only added to DSR-only |
| D31 | Structured output | Decided 2026-12-12 | Off for all providers in the main pool |
| D32 | Leakage check | Decided 2026-12-12 | Instrument-blind prompt sub-pool, 500 per model; training cutoffs recorded |
| D33 | Condition depth | Decided 2026-12-14 | A lone comparison has depth 1; the limit of 4 counts nodes on the longest path |
| D34 | Unknown fields in a spec | Decided 2026-12-14 | Invalid, reason `unknown_field` |
| D35 | Number and null leniency in a spec | Decided 2026-12-14 | Whole-number floats accepted as integers; explicit null means absent |
| D37 | Definitions of summary statistics | Decided 2026-12-15 | Return: mean × 252; skew and kurtosis: population moments; drawdown: compounded, positive; turnover: annualised one-way |
| D38 | PBO details | Decided 2026-12-15 | Earliest leftover rows dropped; a flat strategy has Sharpe 0 on that half |
| D39 | N_eff details | Decided 2026-12-15 | Bias-corrected participation ratio is primary, raw value reported; flat strategies left out; clustering is average linkage cut at correlation 0.5 |
| D41 | SPA details | Proposed 2026-12-15; confirmed 2026-12-15 | Consistent p-value is the one reported, lower and upper beside it; flat strategies left out; a restart draws a fresh day |
| D42 | Best-of-N and cluster-bootstrap details | Decided 2026-12-15 | Winner flat out of sample counts as OOS Sharpe 0; 95% percentile intervals; subsets with no eligible trial left out and counted |
| D43 | Anomalies in the fetched data | Decided 2026-12-17 | MAZDOCK's rows before its listing are left out; eleven zero-volume stock-days are kept as delivered |
| D44 | Several daily bars for one day | Decided 2026-12-17 | The latest one is kept |
| D45 | Exception to D44 | Decided 2026-12-17 | NIFTY BANK on 2015-08-10: the earlier bar is kept |
| D46 | Outcome of the roll measurement (D11) | Decided 2026-12-17 | D11 stands: spot index first, continuous futures as robustness |
| D47 | Demergers that are not adjusted | Decided 2026-12-17 | Break dates in `data.price_breaks`; the stock is left out of eras that contain one |
| D48 | EICHERMOT's volume and odd opening prices | Decided 2026-12-17 | Kept as delivered; limitations stated |
| D49 | Signal-free details (amends D18) | Decided 2026-12-17 | `shuffle` draws days with replacement; Gaussian bars by a random walk within the day; the log mean is removed |
| D50 | Indicator definitions | Proposed 2026-12-17; confirmed 2026-12-17 | Usual charting conventions; `stddev` in percent |
| D51 | Crosses and missing values in conditions | Proposed 2026-12-17; confirmed 2026-12-17 | Touching counts as the near side of a cross; a comparison without a value is unknown, not false |
| D52 | Eras without warm-up history | Decided 2026-12-17 | The strategy stays flat until every operand has a value; those days count |
| D53 | Position rules left open | Proposed 2026-12-17; confirmed 2026-12-17 | Two entries at once cancel; status is decided in sample; details below |
| D54 | Flips | Decided 2026-12-17 | A position may be reversed at one open |
| D56 | Trading rules of the grid families | Decided 2026-12-17 | Textbook rules, long only; table in `STRATEGY_SPEC.md` §8 |
| D57 | Details of `param_sensitivity` | Proposed 2026-12-17; confirmed 2026-12-17 | `ddof = 1`; a variant without trades counts as Sharpe 0; inapplicable variants left out |
| D55 | Roll cost and what the costs leave out | Proposed 2026-12-17; confirmed 2026-12-17 | Monthly roll cost spread over 21 trading days; today's rates for all years; futures premium not charged, stated |
| D40 | Expected maximum Sharpe at very small N | Proposed 2026-12-15; confirmed 2026-12-15 | Floored at zero; exactly zero for one trial; fractional N allowed |
| D36 | Indicator identity in the spec hash | Proposed 2026-12-14; confirmed 2026-12-15 | Indicators with equal definitions are one indicator; `atr` input ignored |

## Decided

### D1 — Closed API models only
Claude, GPT and Gemini families. **Why:** these are what retail no-code tools actually use. **Consequence:** API models change or retire, so exact model versions are pinned in config and every output is archived. Exact version strings are chosen at pilot time and recorded here.

### D2 — Nifty 100
Current constituents as of the data freeze date; the constituent list is stored in the data manifest.

### D3 — Daily main, minute robustness
All headline results use daily bars. Minute bars appear only in robustness set R, and the 3 Aug 2026 session change is handled there (see `BROKER_Zerodha.md` §8).

### D4 — Index-level headline
Nifty 50 and Bank Nifty carry the headline figures because an index has no survivorship problem. Stock-level results are reported with the limitation stated. Rebuilding past membership from NSE archives is left as optional future work.

### D6 — Spec primary, free code as robustness
See `STRATEGY_SPEC.md`. Free-code strategies run in a sandbox and appear only in the appendix.

### D7 — Own backtester, cross-checked
**Why:** full control over costs, fills and no-look-ahead guarantees; vectorbt provides an independent check. vectorbt is a test dependency only.

### D8 — Guardrailed prompt included
Each novice prompt has a guardrailed twin that adds a paragraph on multiple testing and overfitting. Nothing else differs.

### D9 — Failure labels
Primary: `oos_sharpe <= 0`. Robustness: `oos_sharpe < 0.5 * is_sharpe`. Both are fixed in `PREREGISTRATION.md` before the holdout run.

### D10 — Pilot at 500 per cell
Cell = model × prompt style × temperature. Starting design: 3 models × 2 styles × 3 temperatures (0.2, 0.7, 1.0) = 18 cells, 9,000 strategies in the pilot. Scale-up size is set after the pilot shows validity rates and N_eff.

## Proposed — confirm or change

### D11 — Index return series
An index cannot be traded directly. **Proposal:** compute signals and returns on the spot index series and charge the index-futures cost profile. Run the same experiments on Kite continuous futures as robustness.
**Why:** Kite's continuous data concatenates contracts, so roll dates may show price jumps that are not tradable returns. Spot avoids this. **Cost of being wrong:** low; it is one config switch (`backtest.index_series`).
**To verify during M1:** measure jumps on roll dates in the continuous series.

### D12 — N_eff estimator
**Proposal:** participation ratio of the eigenvalues of the strategy-return correlation matrix, `N_eff = (Σλ)² / Σλ²`. Report a clustering-based count as robustness.
**Why:** closed form, deterministic, no tuning parameter. **Alternative:** clustering-first (López de Prado's ONC), which gives integer clusters but depends on a clustering choice.

### D13 — Eras and holdout
**Proposal** (assuming the data freeze is end of November 2026):

| Era | In-sample | Out-of-sample | Use |
| --- | --- | --- | --- |
| E-A | 2010-01-01 → 2015-12-31 | 2016-01-01 → 2017-12-31 | Development |
| E-B | 2014-01-01 → 2019-12-31 | 2020-01-01 → 2021-12-31 | Development |
| E-C | 2017-01-01 → 2022-12-31 | 2023-01-01 → 2024-11-30 | Development; detector validation |
| E-H | 2019-01-01 → 2024-11-30 | 2024-12-01 → 2026-11-30 | **Holdout, used once** |

**Why multiple eras:** the detector needs a time-based train/test split (train on E-A and E-B, validate on E-C, test on E-H). The paper's final numbers come from E-H only.
**Open point:** 24 months is the upper end of the plan's 18–24 month range; shorten by changing `splits.holdout_start`.

### D14 — Execution model
Signal computed on the close of day *t*; position changes at the open of *t+1*. Stocks are long or flat because the cash segment does not allow overnight shorts. Index strategies may be long, short or flat (futures).

### D15 — Generation decoupled from data
The LLM receives the prompt, the instrument class and the spec schema. It never receives prices. The same pool is then backtested on real and signal-free data.
**Why:** this makes the leakage control exact: identical strategies, and any alpha on signal-free data is overfitting by definition. It also means pools can be re-backtested after a model retires.

### D16 — No repair loop
An LLM response that fails schema validation is logged as invalid and counted. It is not sent back for correction.
**Why:** a repair loop is a form of iterative refinement, which is out of scope, and the validity rate is itself a reportable result. One transport-level retry (timeout, rate limit) is allowed because it carries no feedback.

### D17 — Detector population and model
Population: strategies in the top 5% by IS Sharpe within each (pool, instrument, era). Model: L2-regularised logistic regression on standardised features; a depth-3 decision tree as a second interpretable model. Baseline: logistic regression on DSR alone.

### D18 — Signal-free construction
Primary: take an instrument's real daily bars, convert each day to relative form (gap, high, low, close relative to open), subtract the mean close-to-close log return, shuffle the days with a seeded permutation, and rebuild a price path. This keeps the real return distribution and daily bar shapes while destroying serial structure and drift. Second: Gaussian i.i.d. returns at matched volatility, for Fig 1's comparison with the theoretical bound.

### D19 — Tech stack
Python 3.12 with `uv`; pandas, NumPy, PyArrow, DuckDB, pydantic, Typer, FastAPI, scikit-learn, matplotlib. Frontend: React, TypeScript, Vite, TanStack Query and Table, Apache ECharts, Tailwind. Versions are the latest stable at scaffold time, pinned by lockfiles.

### D20 — Dashboard write access
The REST service can start development runs from named configs. It cannot start LLM generation (costs money) or the holdout run (irreversible). Those are CLI-only.

### D21 — Minimum trade count
A strategy needs at least 10 in-sample trades to be eligible as a best-of-N winner. It still counts toward N.
**Why:** a one-trade strategy can show an extreme Sharpe that no user would trust. **Risk:** any filter is a researcher degree of freedom, so it is pre-registered and reported with and without.

### D22 — Risk-free rate
Zero. Strategies are frequently flat, and the claim concerns relative inflation of Sharpe, not its level. A non-zero rate is a config switch.

## Decided 2026-12-12 — design review

These entries follow a review of the method before any code or pool existed. Where an entry supersedes or extends an earlier one, the earlier text is left as history.

### D23 — Grid size
The grid in the first draft of `CONFIG.md` §7 produced about 218 strategies against a target of 9,000. **Decision:** denser parameter steps in all seven families give 2,327 base combinations; each is crossed with 6 risk overlays (stop-loss none / 5% / 10% × max holding none / 20 days), giving 13,962 strategies. The grid pool is a seeded random draw of 9,000 from these, without replacement. Ranges are in `CONFIG.md` §7.
**Why:** a 218-strategy grid gives a best-of-N curve too short to compare with the LLM pool. **Consequence:** neighbouring grid points are highly correlated, so the grid's N_eff is well below its raw N. That is reported, not hidden, and it bears directly on D25. **Alternative rejected:** keep the natural grid and cap the equal-N comparison at its size.

### D24 — Failure label (supersedes D9)
**Primary:** `oos_excess_sharpe <= 0`. **Robustness:** `oos_sharpe <= 0` and `oos_sharpe < 0.5 * is_sharpe` (D9's two labels).
Definition, for a window W (IS or OOS): `exposure` = mean of the daily position (−1, 0, +1) over W; benchmark return `b_t` = the instrument's close-to-close simple return, no costs; excess return `e_t = r_t − exposure · b_t`, where `r_t` is the strategy's net daily return; `excess_sharpe = mean(e) / std(e, ddof=1) · √252`. It is null wherever Sharpe is null.
**Why:** with a zero risk-free rate (D22) and long-biased strategies, raw OOS Sharpe ≤ 0 mostly records whether the market rose in that window. The excess measure asks whether the strategy's timing added anything over holding the same average position.
**Not changed:** best-of-N winners are still selected on raw IS Sharpe, because that is the number a novice user sees.

### D25 — RQ2 and H3 wording
RQ2 becomes: *At equal N, is best-of-N inflation smaller in the LLM pool than in the grid pool, and does N_eff explain the difference?*
H3 splits in two. **H3a (mechanism):** in each pool, best-of-N IS Sharpe on signal-free data follows the expected-maximum formula evaluated at N_eff, not at raw N. **H3b (direction):** at equal raw N the LLM pool has lower N_eff than the grid pool.
**Why:** the earlier wording ("more, less, or differently") could not be falsified. **Open:** H3b is a research bet; the dense grid of D23 also has low N_eff. The direction may be revisited after the signal-free pilot and before `PREREGISTRATION.md` is final (L5).

### D26 — Role of complexity
No parameter in this design is fitted to data; overfitting arises only from choosing the best of N. A strategy with many parameters drawn blind is no more overfit than one with few. **Decision:** "higher complexity" is removed from H3. H4 becomes: the guardrailed prompt changes pool diversity (N_eff per raw N, duplicate rate, dispersion of trial Sharpes) and, through it, the best-of-N IS–OOS gap. `n_params` leaves the detector's primary feature set; a secondary model that adds the complexity measures is reported under robustness. Complexity measures are still computed, logged and reported descriptively.

### D27 — Scope statement
The paper's title is unchanged. The paper states, as scope and as a limitation, that it studies LLMs as blind strategy generators: the model never sees prices or backtest results and does not revise (D15, D16). Iterative refinement, where LLM-specific overfitting may be larger, is not studied.

### D28 — Third signal-free method (extends D18)
Add `sign_flip`: convert each day to relative form and subtract the mean close-to-close log return as in D18, keep the days in their original order, and mirror each day with an independent seeded random sign. Mirroring negates the day's gap and open-to-close log moves and swaps the roles of high and low. This keeps the sequence of absolute returns, and so volatility clustering, while removing directional predictability and drift.
**Why:** the shuffle also destroys volatility clustering, so a real-versus-shuffle difference could reflect that and not signal. **Limitation:** sign-flipping makes the return distribution symmetric. Shuffle stays primary; `sign_flip` appears in E1 as a second view and in robustness.

### D29 — Uncertainty and best-of-N cap
1. Best-of-N curves use only N up to one tenth of the pool being drawn from (`selection.max_n_fraction`). Above that, subsets overlap so heavily that the band narrows artificially.
2. Intervals for the IS–OOS gap (H2) and for detector AUC (H5) come from a cluster bootstrap that resamples whole (instrument, era) clusters; on signal-free data the cluster is the synthetic path. Rows within a cluster are not independent.
3. Index-level headline results rest on two correlated instruments, so they are reported as point values without intervals and labelled descriptive. Inferential claims rest on the signal-free paths and on the stock cross-section.

### D30 — Detector baselines (extends D17)
Baselines are three single-feature logistic regressions: DSR alone, IS Sharpe alone, IS trade count alone. H5 becomes: the detector's AUC exceeds that of the best of the three.

### D31 — Structured output
Structured-output modes are off for all three providers in the main pool. The schema is given in the system prompt only, and the response is parsed from text. Config validation rejects a pool whose models differ in this setting.
**Why:** providers differ in what their structured-output modes accept (the condition tree is recursive), and constrained decoding changes both validity rates and the distribution of strategies, which would confound the model factor.

### D32 — Leakage check
Each prompt in the bank gets an instrument-blind twin in which market and instrument names are replaced by generic terms; nothing else differs. A sub-pool of 500 strategies per model is generated from the blind twins at the plain style and temperature 0.7 (1,500 calls). It is compared with the matching named cell on best-of-N OOS results, in the holdout era in particular. Each pinned model's stated training cutoff is entered in config from the provider's documentation and stored in the pool.
**Why:** models pinned at pilot time will probably have training data covering most of the holdout window, and the signal-free control does not measure leakage on real data. **Alternative considered:** a model with a cutoff before December 2024, which is a cleaner test but may be retired by the pilot; it can be added if one is available.

## Decided 2026-12-14 — strategy spec validation

Settled with the owner at the start of M2.1, before any pool exists. Each fixes a point `STRATEGY_SPEC.md` left open that changes which specs are valid.

### D33 — Condition depth
Depth is the number of nodes on the longest path from the root of a condition tree down to a comparison. A lone comparison has depth 1; `and(a, b)` of two comparisons has depth 2. The maximum of 4 therefore allows three levels of `and`/`or`/`not` above a comparison. The same count is the `depth` complexity measure.

### D34 — Unknown fields
A spec with any field the schema does not define is invalid, with reason `unknown_field`, at every level (top level, indicator, params, condition, operand, risk). **Why:** the vocabulary is closed, the model is shown the schema, and a stray field may carry intent the backtest would silently ignore. **Consequence:** models that add stray keys get a lower validity rate; that is a reportable result, not a defect.

### D35 — Number and null leniency
A whole-number float (`14.0`) is accepted where an integer is expected, as standard JSON Schema does. An explicit `null` for an optional field (`description`, `risk`, `short_entry`, `short_exit`, and the three risk members) means the field is absent. Strings (`"14"`), booleans and fractional values (`14.5`) are rejected for integer fields. **Why:** these are differences of notation, not of strategy.

## Decided 2026-12-15 — summary statistics

### D37 — Definitions of summary statistics
The trial log names these columns but no document defined them. Settled with the owner at the start of M3.1.

1. **Annualised return** (`*_return_ann`): arithmetic mean daily return × 252. It is the numerator of the annualised Sharpe ratio, so Sharpe = annualised return / annualised volatility. It is not a compound growth rate. **Alternative rejected:** CAGR, which would break that identity.
2. **Skewness and kurtosis** (`is_skew`, `is_kurt`): from population moments, `m3 / m2^1.5` and `m4 / m2^2` with moments divided by *n*. Kurtosis is raw (normal = 3). These are the inputs to PSR and DSR. **Alternative rejected:** bias-corrected sample estimators.
3. **Maximum drawdown** (`*_max_dd`): the largest peak-to-trough fall of the compounded equity curve, which starts at 1, reported as a positive fraction (0.25 = a 25% fall; 0 if the curve never falls).
4. **Turnover** (`is_turnover`): mean absolute daily change in position × 252, the window starting flat. An entry or an exit counts 1 and a long-to-short flip counts 2, so ten round trips a year give 20. A position still open at the end of the window is not counted as closed.

Annualised volatility (`*_vol_ann`) is the sample standard deviation (`ddof = 1`) × √252, as in the Sharpe ratio (`SDD.md` §6.6).

### D38 — PBO details
Settled with the owner at the start of M3.3; `SDD.md` §7 gives the CSCV procedure but not these points.

1. **Rows that do not divide.** When the number of rows is not a multiple of the number of blocks S, the earliest `T mod S` rows are dropped so that all blocks are equal, as the published procedure assumes. The count dropped is reported in the result. **Alternatives rejected:** dropping the latest rows; blocks of unequal length.
2. **A strategy with no variation on a half** (typically one that is flat throughout it) has Sharpe 0 there. It is chosen in-sample only if every other strategy is negative, and out of sample it ranks above losers and below winners. **Alternatives rejected:** ranking it lowest, which treats inactivity as the worst loss; refusing such inputs, which would remove many sparse strategies from the calculation.

Fixed in the same task as implementation details, stated here because they touch the number: tied out-of-sample Sharpes share their average rank; a tie for in-sample best goes to the lowest column index; the relative rank is `rank / (N + 1)` with rank 1 the worst; PBO is the share of logits ≤ 0 (`SDD.md` §7).

## Proposed 2026-12-14 — confirm or change

### D36 — Indicator identity in the spec hash
`STRATEGY_SPEC.md` §5 renames indicator ids in order of first use and sorts `and`/`or` arguments by their canonical string. Each step depends on the other, so the procedure as written does not give one answer. **Proposal:** identify an indicator by its definition (type, input, params, output) and not by its id. Arguments are sorted with refs written as definitions; ids are assigned afterwards. Two consequences follow: a spec that declares the same indicator twice under two ids hashes the same as one that declares it once, and an `atr` hashes the same whatever `input` it carries, because `atr` ignores it.
**Why:** `spec_hash` is meant to identify a strategy's logic, and both cases are the same logic. It is also the only reading found under which the hash is invariant to id renaming and argument order in every case (T-S2). **Effect on results:** the duplicate rate (D26) counts such pairs as duplicates. **Alternative:** treat each id as its own indicator; the hash then depends on argument order in rare cases with repeated definitions. **Cost of being wrong:** low until the first LLM pool is hashed; after that, a change means re-hashing the pool.

## Decided 2026-12-15 — N_eff

### D39 — N_eff details
Settled with the owner at the start of M3.6. Refines D12, which stays as written.

1. **Finite-sample correction.** D12's participation ratio equals `N² / (N + Σ_{i≠j} r_ij²)`. From sample correlations it is biased low: independent series have `E[r²] = 1/(T − 1)`, so the value is near `N / (1 + (N − 1)/(T − 1))`, about 1,290 for 9,000 independent strategies over 1,500 days. The primary N_eff replaces each off-diagonal `r²` by its adjusted value `1 − (1 − r²)(T − 1)/(T − 2)` (adjusted R-squared), which averages zero for independent series and is 1 for identical ones. Individual adjusted values may be negative; only their total is floored at zero, so N_eff never exceeds N. The uncorrected value is computed and reported beside it. **Why:** H3a evaluates the expected-maximum formula at N_eff; without the correction N_eff would mostly measure the ratio of days to strategies. **Limits:** the adjustment is exact in expectation only at zero correlation and approximate elsewhere; the floor at zero leaves a small downward bias when N is far above T. **Alternatives rejected:** raw value as primary; raw value only.
2. **Flat strategies.** A strategy whose return never changes in the window has no defined correlation. It is left out of both estimators and the number left out is reported. **Alternatives rejected:** counting each as one independent trial; refusing such inputs.
3. **Clustering method.** Average-linkage hierarchical clustering on the distance `1 − r`; clusters merge while their average correlation is at least `metrics.neff.cluster_threshold`, default 0.5; N_eff is the number of clusters. It is deterministic. Unlike the participation ratio it uses the sign of the correlation, so a strategy and its mirror image count as two. **Alternatives rejected:** a threshold of 0.8; the ONC algorithm of López de Prado and Lewis that D12 mentions, which needs random initialisation and the source paper.

## Confirmed 2026-12-15

The owner confirmed D11 to D22 and D36 as proposed, after reading a one-line recommendation for each. They are binding from this date. Two carry conditions that were stated with the recommendation and stay open:

- **D11** rests on the roll-date jumps in Kite's continuous futures series, which M1 measures. If the jumps turn out to be negligible the decision is revisited.
- **D13** fixes the structure (three development eras and one holdout era). Its dates assume that Kite serves daily data from 2010 and that the data freeze is the end of November 2026; both are checked in M1, and the holdout length is still open question Q2 in `PROGRESS.md`.

## Proposed 2026-12-15 — confirm or change

### D40 — Expected maximum Sharpe at very small N
The expected-maximum formula of Bailey and López de Prado (2014), Eq. (1), is an approximation for large N. It is used here with N_eff, which need not be an integer and could in principle be close to 1. **Proposal:** accept any N of at least 1, fractional values included; return exactly zero for N = 1 (one trial's expected Sharpe under the null); floor the result at zero, because the formula turns negative below N of about 1.28 (−0.32 at N = 1.1) while the expected maximum of zero-mean trials cannot be negative. N below 1 is an error.
**Why:** without the floor, a pool whose N_eff is just above 1 would get a negative rejection threshold and a DSR above its PSR against zero. **Effect on results:** none unless a pool's N_eff is below about 1.28, which would mean the pool is in effect one strategy. **Alternative:** refuse N below 2. **Known accuracy:** against the exact expected maximum the formula is 2.3% high at N = 10, 0.9% at 100, 0.4% at 1,000 and 0.2% at 10,000; this is the paper's formula and is used as published.

D40 was confirmed by the owner on 2026-12-15, as proposed. It also governs MinBTL: one trial, or an effective number of trials below about 1.28, gives a minimum length of zero.

### D41 — SPA details
Hansen (2005) leaves a few points to the implementer, and `SDD.md` §7 says only "stationary bootstrap, benchmark zero". **Proposal:**

1. **Which p-value.** The paper defines three: consistent (SPA_c), lower (SPA_l) and upper (SPA_u). The consistent one is the paper's recommended test and is the one reported as "the SPA p-value"; the other two are stored beside it. A wide gap between lower and upper shows that the pool contains clearly poor strategies.
2. **Variance of each mean.** The paper's recommended closed-form estimator (its page 18), not the one computed from the resamples.
3. **Flat strategies.** A strategy whose return never changes, or whose variance estimate is not positive, violates the paper's Assumption 1 (positive variance) and has no t-statistic. It is left out and counted, as in D39. It cannot beat a zero benchmark, so nothing is lost. **Alternative:** refuse such inputs.
4. **Restart draw.** The paper's recursion on its page 17 reuses the first uniform draw at every restart, which reads as a misprint; its own sentence below the formula and Politis and Romano (1994) say each restart picks a day uniformly. Each restart here draws a fresh day.
5. **Counting.** The p-value is the share of resamples whose statistic is strictly greater than the observed one, as printed.

**Effect on results:** points 1 and 3 could change a reported number; 2, 4 and 5 follow the paper. **Check available:** the paper has no worked example small enough to reproduce (its tables are simulation frequencies and an inflation data set), so correctness rests on a brute-force reference written from the paper, hand calculations and the null and planted-winner simulations of T-M9.

D41 was confirmed by the owner on 2026-12-15, as proposed.

## Decided 2026-12-15 — best-of-N and cluster bootstrap

### D42 — Best-of-N and cluster-bootstrap details
`SDD.md` §7 and D29 leave these points open. Points 1 and 2 were put to the owner and decided on 2026-12-15; points 3 to 6 are implementation choices recorded here because they are visible in output.

1. **Winner that never trades out of sample.** Its OOS Sharpe and OOS excess Sharpe are undefined. It enters the median and band as 0, the same rule as D38, and the number of such winners is reported beside each point of the curve (`n_flat_oos`). **Why:** a winner that sits flat earned nothing; leaving it out would drop inactive winners from the comparison. **Alternative rejected:** leave it out and report the count.
2. **Confidence level and method of the cluster bootstrap.** 95% percentile interval: from the 2.5th to the 97.5th percentile of the statistic over the draws. The level is the config key `metrics.bootstrap.level` and applies to every cluster-bootstrap interval, the detector's AUC intervals included. **Alternatives rejected:** 90%; bias-corrected (BCa), whose correction is unstable with only a handful of clusters.
3. **Subset with no eligible trial.** It has no winner; it is left out of the percentiles and counted (`n_no_winner`). Ineligible trials still take a place in the subset (D21), and the cap of D29 counts the whole pool, eligible or not.
4. **Ties.** Among eligible trials with equal IS Sharpe the earlier row of the trial log wins.
5. **Nested subsets.** Draw *b* uses one random ordering of the pool and takes its first N entries for every N. Each subset is still a uniform random subset of its size, so each point of the curve has the same distribution as with independent subsets; the points share randomness across N, which makes the curve smooth and a draw's winning IS Sharpe non-decreasing in N.
6. **Percentiles and undefined draws.** Percentiles interpolate linearly between order statistics. A bootstrap draw on which the statistic is undefined is left out of the interval and counted. Fewer than two clusters is an error, in line with D29's rule that index-level results carry no interval.

**To carry into `PREREGISTRATION.md` §2 by the owner:** the 95% level beside "Interval method", and the rule of point 1.

## Confirmed 2026-12-16 — holdout length

The owner confirmed the holdout length of D13: 24 months, 2024-12-01 to 2026-11-30. This closes the open point of D13. It was settled before any market data was fetched.

## Decided 2026-12-17 — anomalies in the fetched data

### D43 — Rows before a listing, and zero-volume days
Both points come from the first run of the data checks and were decided by the owner before the freeze.

1. **MAZDOCK before its listing.** Kite returned eight rows, one a month from 2017-12-04 to 2018-07-02, for a stock listed on 2020-10-12 (chittorgarh.com, read 2026-12-17). All fail the price check. They are left out of the bar files through `data.listed_from`; the raw responses keep them. **Why:** they are not trades, and they would make the stock look traded since 2017 and admit it to an era it has no data for. **Alternative rejected:** keep them and accept the failed checks.
2. **Zero-volume days.** Kept as delivered: ABB, ADANIENSOL, ADANIENT, ADANIGREEN, ADANIPORTS and ADANIPOWER on 2018-10-03; BPCL, BOSCHLTD and BRITANNIA on 2018-09-06; WIPRO on 2018-09-05; SOLARINDS on 2011-05-11. **Explanation:** the 2018 cases are neighbours in alphabetical order, which suggests gaps at the source and not days without trading; this is an inference. For SOLARINDS no cause is known. **Why keep them:** any replacement volume would be invented. **Effect:** volume-based indicators see a zero on these days. This is the written explanation under which the freeze may run with `--accept-failed-checks`; it covers these eleven stock-days and nothing else.

### D44 — Several daily bars for one day
Where the source has several daily bars for one day, the one with the latest timestamp is kept. Decided by the owner on 2026-12-17, before the freeze.

It concerns six days. COALINDIA and ONGC on 2015-12-31 have two identical bars. NIFTY BANK has two different ones on four days; returns of the close from the day before are:

| Day | Earlier bar | Later bar |
| --- | --- | --- |
| 2015-06-29 | -2.67% | -0.71% |
| 2015-07-02 | -0.09% | +0.02% |
| 2015-08-10 | -0.10% | +0.77% |
| 2015-11-11 | 0.00% | +0.71% |

**Why:** on 2015-06-29 the earlier bar shows the fall reported at 09:27 that morning (Business Standard), while the later one is near the Nifty's reported close of -0.75%; on 2015-11-11 only the later one includes the Muhurat session. For the other two days there is no outside evidence, and the rule rests on the same pattern. This is also the written explanation for these six days under which the freeze may run with `--accept-failed-checks`. **To verify in M1.10:** the four NIFTY BANK days, and the other bars with irregular times from June to November 2015, against the Bank Nifty future and the Nifty 50.

### D45 — Exception to D44: NIFTY BANK on 2015-08-10
The earlier of the two bars is kept on this day, through `data.keep_first_bar`. Decided by the owner on 2026-12-17, after the first freeze and before any strategy was run. D44 otherwise stands.

**Why:** the check announced in D44 was done on development data. Daily NIFTY BANK returns from January 2015 to March 2016 were regressed on eight bank stocks (298 days, residual standard deviation 0.14%):

| | 2015-08-10 | 2015-08-11 |
| --- | --- | --- |
| Implied by the stocks | -0.03% | -1.35% |
| With the earlier bar | -0.10% | -1.38% |
| With the later bar | +0.77% | -2.24% |

The Bank Nifty future gives the same picture, and Reuters reported the index down 1.37% on 2015-08-11 (figure from a search result; the article was not opened). On 2015-06-29 and 2015-11-11 the same test confirms the later bar; on 2015-07-02 the two bars differ by 0.1% and it cannot tell. A screen of about 3,680 development days of both indices for one-day errors that reverse the next day finds no other case.

## Measured 2026-12-17 — futures rolls (condition on D11)

Kite's continuous series is a plain concatenation of contracts, not back-adjusted. Measured on development data as the daily change of log(future / spot), in percent; expiry is taken as the last Thursday of the month, or the trading day before it if that is a holiday.

| Day after expiry | Expiries | Median | Mean | Median size | 90th percentile of size |
| --- | --- | --- | --- | --- | --- |
| NIFTY-FUT | 169 | +0.335 | +0.317 | 0.357 | 0.703 |
| BANKNIFTY-FUT | 164 | +0.323 | +0.312 | 0.380 | 0.834 |

On the other days around expiry the median size is 0.06 to 0.11. The jumps add up to about 3.8% a year, a gain that a long position would not have earned. They are not negligible, so the condition for revisiting D11 is not met. The outcome is D46.

## Decided 2026-12-17 — after the corporate-action spot-check

Decided by the owner before any strategy was run. The evidence is in `artifacts/data/corporate_actions.md`.

### D46 — D11 stands
Spot index returns stay the main series; continuous futures are robustness only. **Why:** the roll jumps measured above are not negligible. **Open:** how the futures runs treat roll days; to be decided before they are used.

### D47 — Demergers that are not adjusted
The days are listed in `data.price_breaks`. An instrument is left out of every era whose in-sample or out-of-sample window contains one of its breaks, and indicators use no bars up to and including the last break before an era. The frozen files are unchanged.

| Stock | Breaks | Left out of |
| --- | --- | --- |
| ADANIENT | 2015-06-03, 2018-04-05, 2018-09-06 | E-A, E-B, E-C |
| CGPOWER | 2015-01-01, 2016-03-15 | E-A, E-B |
| GRASIM | 2017-07-19 | E-A, E-B, E-C |
| MOTHERSON | 2022-01-14 | E-C, E-H |
| SIEMENS | 2025-04-07 | E-H |
| VEDL | 2026-04-30 | E-H |

**Why:** the jumps are not returns anyone earned, and a correction factor would be an invented number. **Alternatives rejected:** adjusting the prices; dropping the stocks altogether. SIEMENS and VEDL were flagged by the data check, which shows only the date in the holdout period; that both days are ex-dates of demergers comes from news reports (Business Standard 125040700442; Zerodha support, "vedanta-demergers"). **Limit:** the list rests on the 20% jump check and on the events looked up; a smaller unadjusted demerger may remain, above all in the holdout period, whose prices were not looked at.

### D48 — EICHERMOT's volume and odd opening prices
Both are kept as delivered and stated as limitations of the stock results. EICHERMOT's volume before 2020-08-24 is not adjusted for its 10:1 split, so volume signals are distorted while their lookback spans that day. On 54 stock-days, 47 of them before April 2013, the open lies more than 12% from the previous close and the price comes back the same day; orders fill at the open, so these days can create false gains or losses. The two indices have no such day. **Why:** any replacement value would be invented.

## Decided 2026-12-17 — signal-free data

### D49 — Shuffle with replacement (amends D18), and what the methods leave open
Decided by the owner before any strategy was run on these data.

1. **`shuffle` draws days with replacement.** D18 permuted them. **Why:** every permuted path holds the same days, so one whose in-sample days did well has only worse days left out of sample. In a test on NIFTY 50 (42 moving-average pairs plus holding, 3,000 paths, no costs) this gave the best in-sample long/short strategy a mean out-of-sample Sharpe of -0.05 to -0.08 (standard error 0.013); with replacement it was 0.00 to 0.02. H1 says this number stays near zero, so the data must not push it down. **Cost:** a path no longer has exactly the source's returns; about 63% of the days appear, some several times.
2. **`gaussian` bars** follow a random walk within the day, as described in `SDD.md` §5.6.
3. **The log mean is the one removed**, in all methods, as D18 says. The mean simple return stays at about half the variance, so holding the index keeps an annual Sharpe of about +0.08 (NIFTY 50) and +0.12 (NIFTY BANK). To be stated in the paper.

## Proposed 2026-12-17 — indicator definitions and conditions

D50 and D51 were confirmed by the owner on 2026-12-17.

### D50 — Exact definitions of the indicators
`STRATEGY_SPEC.md` named the indicators but left open how averages start, which standard deviation is used and in what unit `stddev` is. **Proposal:** the table in `STRATEGY_SPEC.md` §3. It follows the usual charting conventions (Wilder's smoothing for `rsi` and `atr`, the population standard deviation for Bollinger bands). `zscore` uses the same deviation as `bbands`, so a z-score of 2 is the upper band at k = 2. `stddev` uses `ddof = 1`, as the project does for volatility (D37).
**Checked:** on 600 random bars, `sma`, `ema`, `rsi`, `roc`, `atr` and `bbands` agree with TA-Lib to 1e-10 from the first value on. `macd` differs at the start, because TA-Lib starts the fast average later, and agrees to 1e-11 after 300 bars.
**The one real choice is the unit of `stddev`:** percent, like `roc` and the risk members. The LLM compares it with constants and was not told the unit; a threshold of 1.5 against a fraction would never be reached. The schema's description now says "in percent, not annualised". **Alternative:** fractions (0.015).

### D51 — Crosses and missing values in conditions
`STRATEGY_SPEC.md` left two points open. **Proposal:**

1. **Crosses.** `cross_above` is true when left was at or below right on the previous bar and is above it on the signal bar; `cross_below` is the mirror image. **Why:** the usual charting rule. **Alternative:** require strictly below before, which misses a cross that pauses exactly on the line.
2. **Missing values.** Where an operand has no value (warm-up, division by zero) the comparison is unknown. `not` of unknown is unknown; `and` is false if any argument is false, `or` is true if any is true, otherwise unknown carries through. A signal is given only where the whole condition is true. **Why:** if unknown were simply false, `not (close < sma200)` would be true, and would buy, on every day before the average exists.

## Decided 2026-12-17 — warm-up

### D52 — Eras without warm-up history
Where the bars before an era are too few for a strategy's warm-up, it stays flat until every one of its operands has a value. Those days count as flat days. It is `not_applicable` only if no bar of the in-sample window or before has a value for every operand. **Why:** era E-A starts where the data starts, so the earlier rule of `SDD.md` §6.3 would have made every strategy in E-A `not_applicable`; someone with data from 2010 would see the same flat start. **Cost:** in E-A a slow strategy loses in-sample time, up to 519 of about 1,490 days. **Alternative rejected:** start E-A about two years later.

## Proposed 2026-12-17 — positions

### D53 — Position rules left open by `SDD.md` §6.1 and §6.2
1. **Both entries at once.** If the long and the short entry are true on the same bar while flat, neither is taken.
2. **Windows.** Each window starts flat on its first day, so its first possible fill is the open of its second day, from a signal of its first. A signal from the day before the window is not used. A position open on the last day ends with the window and is not charged an exit, in line with D37 and T-B14.
3. **Risk exits** are checked from the close of the entry day on. Reaching the level exactly counts. `max_holding_days` is the number of days held.
4. **Trades** are entries.
5. **Status.** `no_trades` means no trade in sample, whatever happens out of sample. **Why:** selection happens in sample, and the status must not change when the holdout run adds out-of-sample results.

D53 was confirmed by the owner on 2026-12-17.

### D54 — Flips happen at one open
Decided by the owner on 2026-12-17, before any experiment was run; replaces the rule of `SDD.md` §6.2 that a flip takes two bars. When a position closes, by its exit condition or by a risk exit, and the other side wants to enter on that same bar, the new position is opened at the same open. The side that was closed cannot be re-entered on that bar. A flip is an entry, so it counts as a trade, and it trades twice the notional. **Why:** for a strategy that enters on crosses, the cross that ends the long position is also the short entry, and a bar later it is over. Under the old rule such a strategy held one side only, decided by the first cross of the window (on NIFTY 50, 20/100-day averages: no short day in E-C, no long day in E-B).

## Proposed 2026-12-17 — costs

### D55 — Roll cost, and what the costs leave out
Confirmed by the owner on 2026-12-17.

`CONFIG.md` §6 gives a roll cost "per month, applied while a position is held" without saying when it is charged. **Proposal:**

1. **Roll cost.** 2 bps a month become 2/21 bps on every trading day with a position, long or short. **Why:** the spot series has no roll dates, and a share per day treats short and long holding periods alike. It does not change with the slippage multiplier of `low` and `high`. **Alternative:** the full amount on each expiry day.
2. **Today's rates for all years.** The charges checked on 2026-12-09 are applied from 2010 on. Taxes and fees were different in the past. To be stated in the paper.
3. **Futures premium.** Index strategies earn the spot return (D11). A real long futures position earns less by the premium at which the next contract is bought; the roll jumps measured above put it at about 3.8% a year, a short position earns that much more, and the 2 bps a month do not cover it. This goes with the zero risk-free rate (D22): neither financing nor interest is counted. It favours strategies that are mostly long in raw Sharpe; the excess Sharpe behind the primary label (D24) compares with a benchmark that has the same error. To be stated in the paper.

## Decided 2026-12-17 — grid rules

### D56 — Trading rules of the grid families
Confirmed by the owner on 2026-12-17, before any grid result existed. The documents gave each family's parameters but not its rules. **Decision:** the table in `STRATEGY_SPEC.md` §8: the textbook form of each family, `long_only`, with no constant that is not a parameter.

1. **Long only.** Stocks ignore short conditions anyway (D14), so the grid behaves alike on stocks and indices. **Cost:** on an index an LLM strategy may go short and a grid strategy may not. To be stated in the paper.
2. **Crosses only in the three cross families.** After a risk exit they wait for a new cross; the others may enter again a bar later if their condition still holds.
3. **`roc_mom` leaves at its entry threshold.** **Alternative:** at zero, which holds longer and adds a constant.
4. **`bb_revert` leaves at the middle band.** **Alternative:** the upper band.

## Proposed 2026-12-17 — parameter sensitivity

### D57 — Details of `param_sensitivity`
Confirmed by the owner on 2026-12-17.

`SDD.md` §6.4 defines it as the standard deviation of the in-sample Sharpe ratio across the perturbed variants and leaves some cases open. **Proposal:**

1. The sample standard deviation (`ddof = 1`), as for volatility (D37). The strategy itself is not one of the variants.
2. **A variant that never trades counts as Sharpe 0.** **Why:** it would have earned nothing, as in D42; and a strategy that stops trading when a value moves by a tenth is sensitive to it. **Alternative:** leave it out, which hides that.
3. A variant that is not applicable, because its lookback has become longer than the history, is left out.
4. There is no value if the strategy itself is not `ok`, or if fewer than two variants are left.
5. Each cost profile has its own value, computed with its costs.

**Checked:** the spread among variants does not see a strategy whose variants are all equally worse than itself. On 961 grid strategies and made-up bars this hardly matters: the root mean square distance to the strategy's own Sharpe ranks them almost alike (rank correlation 0.96) and is more than twice as large for 0.8% of them.

## Decisions to make later

| ID | Question | Needed by |
| --- | --- | --- |
| L1 | Exact model version strings for the three providers | M4 pilot |
| L2 | Scale-up size per cell after the pilot | End of M4 |
| L3 | Number and wording of novice prompts in the bank | M4 |
| L4 | Target venue and formatting | Before figure pipeline finalises styles |
| L5 | Whether H3b's direction (D25) stands after the signal-free pilot | Before `PREREGISTRATION.md` is final |
| L6 | Stated training cutoff of each pinned model (D32) | M4 pilot, with L1 |
