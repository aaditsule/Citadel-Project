# PROGRESS — Status Tracker

This file is the single place for build status. The agent updates it at the end of every task. Task definitions are in `PLAN.md`; this file never redefines them.

**Status values:** Not started · In progress · Blocked · Done. A task is Done only when its "Done when" condition in `PLAN.md` holds and `make check` passes.

## Current state

| Item | State |
| --- | --- |
| Phase | Stage 2: M0, M2, M3 and M4 complete; M1 complete except M1.12, which waits for the robustness work; M5 is next |
| Next task | M5.2 (provider interface, `ReplayProvider`, call log). On the way to the first figure: M6.1 |
| Blockers | None for M3. All five source papers are in `artifacts/papers/` (git-ignored): PSR (2012), DSR (2014) and PBO (2015 revision) downloaded from davidhbailey.com; MinBTL (2014) and Hansen (2005, April 2005 version) supplied by the owner on 2026-12-15 |
| Awaiting owner | Fill the N_eff row of `PREREGISTRATION.md` §2 and add the 95% interval level and the flat-winner rule (D42) when it is finalised; review the reason-code table (`STRATEGY_SPEC.md` §4) and the description text in `schemas/strategy_spec.v1.json`, which the LLM will read; API keys for the three LLM providers. Kite: the owner reports (2026-12-15) that the API keys are in `.env` and the account is on a paid plan with historical data; the daily data was frozen and verified on 2026-12-17. Enter the manifest hash in `PREREGISTRATION.md` §3 when it is finalised, and the stocks left out of E-H in §2 (D47). Answer Q9 before M6.8 |

## Component gates

Gates are defined in `TESTING.md` §4.

| Component | Milestone | Gate passed |
| --- | --- | --- |
| Data layer | M1 | Yes, 2026-12-17 (minute bars, M1.12, are not part of the gate) |
| Strategy spec | M2 | No: recorded LLM outputs need M11.1 |
| Metrics | M3 | Yes, 2026-12-15 (T-M1…M14 pass) |
| Backtester | M4 | Yes, 2026-12-17 (T-B1…B15 pass) |
| Generators | M5 | No |
| Experiment runner | M6 | No |
| Detector | M7 | No |
| Figure pipeline | M8 | No |
| REST service | M9 | No |
| Dashboard | M10 | No |

## Paper outputs

| Output | Source | Draft (development eras) | Final (holdout) |
| --- | --- | --- | --- |
| Fig 1 | E1 | No | Not applicable (signal-free) |
| Fig 2, Table 1 | E2 | No | No |
| Fig 3, Table 2 | E3 | No | No |
| Fig 4 | E4 | No | No |
| Table 3, Fig 5 | E5 | No | No |
| Appendix | R | No | No |

## Validity checklist

From the research plan. Tick only with evidence (a test ID, a file or a commit).

- [ ] Several LLMs and seeds; spread reported
- [ ] Model version, prompt, temperature and output logged for every strategy; prompts published
- [ ] LLM pools run on signal-free data
- [ ] Failure label fixed in advance
- [ ] Results with and without costs
- [ ] Detector splits by time and instrument only
- [ ] Every trial logged
- [ ] Pre-registration committed before the holdout is touched
- [ ] Holdout used once

## Tasks

### M0 — Scaffold

| Task | Summary | Status | Date | Notes |
| --- | --- | --- | --- | --- |
| M0.1 | Create repo layout per `SDD.md` §2 | Done | 2026-12-14 | `make check` passes: ruff, mypy strict, 12 smoke tests. `web/` is left to M10.1; `cli.py` to M0.3 |
| M0.2 | Config system | Done | 2026-12-14 | All 11 example configs load; unknown key and dev era overlapping the holdout are rejected. 85 tests. Covers the config half of T-G12 and T-R4 |
| M0.3 | CLI skeleton with all commands from `API.md` Part 3 as stubs | Done | 2026-12-14 | `alpha --help` lists all 19 commands; each stub names its task and exits 1 |
| M0.4 | Logging with secret redaction | Done | 2026-12-14 | Redaction, seed derivation and deterministic IDs unit-tested |
| M0.5 | Place root documents and copy the rest to `docs/` | Done | 2026-12-14 | Already in place from the initial commit; verified |

### M1 — Data layer (FR-D1…D5, D7)

| Task | Summary | Status | Date | Notes |
| --- | --- | --- | --- | --- |
| M1.1 | `DataSource` protocol, `Instrument` model, bar schema, Parquet store | Done | 2026-12-15 | T-D9 passes for daily, minute and synthetic data |
| M1.2 | Kite HTTP client | Done | 2026-12-15 | T-D3, T-D4, T-D12 pass against hand-written responses; not yet tried against the live API |
| M1.3 | `alpha data login` with local callback listener | Done | 2026-12-16 | Owner logged in successfully on 2026-12-16; session file written |
| M1.4 | Instrument resolution; Nifty 100 list | Done | 2026-12-16 | T-D1 passes; all 104 instruments resolved against Kite's own list at the owner's fetch |
| M1.5 | Windowed, journaled, resumable fetcher | Done | 2026-12-16 | T-D2, T-D5 and the full T-D12 pass offline; first live run is M1.9 |
| M1.6 | Data checks and trading calendar | Done | 2026-12-16 | T-D6 and T-D7 pass offline; the first run on real data is part of M1.9 |
| M1.7 | Freeze, manifest, verify | Done | 2026-12-16 | T-D8 and T-D11 pass on made-up data; the real freeze is the owner's step in M1.9 |
| M1.8 | Holdout guard and token | Done | 2026-12-17 | T-D10 passes on made-up data. `alpha holdout run` itself is M6.8 |
| M1.9 | live smoke test, then full daily fetch, checks, freeze (owner) | Done | 2026-12-17 | Verified by the owner: 625 files, manifest `58c5b1c7b5ca2bc4116408111eb80f343211bda8872244d8553d770e510aed4e`. Failed checks explained in D43, D44 and D45 |
| M1.10 | corporate-action spot-check (owner) | Done | 2026-12-17 | Recorded in `artifacts/data/corporate_actions.md` and `DECISIONS.md`; D11 confirmed (D46). Rule for unadjusted demergers added (D47), T-D13 passes |
| M1.11 | Signal-free data builder, all three methods | Done | 2026-12-17 | T-Y1 to T-Y7 pass; datasets built with `alpha synth build`. `shuffle` changed by D49 and the datasets rebuilt |
| M1.12 | Minute-bar fetch | Not started | | |

### M2 — Strategy spec (FR-S1)

| Task | Summary | Status | Date | Notes |
| --- | --- | --- | --- | --- |
| M2.1 | Pydantic models and two-stage validation with reason codes | Done | 2026-12-14 | T-S1 passes on 10 valid and 61 invalid fixtures; every one of the 23 reason codes has a fixture. D33–D35 |
| M2.2 | Canonical form and hash | Done | 2026-12-14 | T-S2, T-S3, T-S4 pass; the document's example matches a hand-derived canonical string. D36 proposed |
| M2.3 | Complexity measures | Done | 2026-12-14 | T-S5 (hand counts on all ten valid fixtures) and T-S8 pass |
| M2.4 | JSON Schema export | Done | 2026-12-15 | T-S7 passes on all fixtures and on 500 mutated specs. `alpha spec validate` and `alpha spec export-schema` work. Gate still open: T-S6 belongs to M5.1 |

### M3 — Metrics (FR-M1, M2)

| Task | Summary | Status | Date | Notes |
| --- | --- | --- | --- | --- |
| M3.1 | Sharpe, moments, drawdown, turnover | Done | 2026-12-15 | T-M1 passes; every expected value is a hand calculation. D37 |
| M3.2 | Expected maximum Sharpe, bound, PSR, DSR | Done | 2026-12-15 | T-M2, T-M3, T-M4, T-M12 pass. The DSR paper's worked example reproduces (0.1132, 0.9004, and both 0.9505 variants), as does the PSR paper's (0.982, 0.913, 0.953). D40 proposed |
| M3.3 | PBO by CSCV, vectorised | Done | 2026-12-15 | T-M5, T-M6, T-M7 pass. 8.4 s for 9,000 strategies at S = 16. D38. Checked against the paper (February 2015 revision): no change needed |
| M3.4 | MinBTL | Done | 2026-12-15 | T-M8 passes: the paper's two stated figures reproduce (45 trials for five years, 7 for two years, at a target Sharpe of 1) |
| M3.5 | SPA with stationary bootstrap | Done | 2026-12-15 | T-M9 passes. Three p-values (consistent reported). 5.7 s for 9,000 strategies and 5,000 resamples. D41 proposed |
| M3.6 | N_eff, both methods | Done | 2026-12-15 | T-M10 passes for both methods. Corrected participation ratio is primary, raw also returned; clustering is average linkage cut at 0.5 (D39). 0.9 s and 9.9 s for 9,000 strategies over 1,500 days |
| M3.7 | Best-of-N curve | Done | 2026-12-15 | T-M11, T-M13, T-M14 pass. Cluster bootstrap with 95% percentile interval. 1.6 s for a pool of 50,000 and 1,000 draws. D42 |

### M4 — Backtester (FR-B1…B3)

| Task | Summary | Status | Date | Notes |
| --- | --- | --- | --- | --- |
| M4.1 | Indicators with reference tests | Done | 2026-12-17 | T-B5 and T-B6 pass, and the truncation test for every indicator. D50 confirmed |
| M4.2 | Condition evaluation to boolean arrays, including lags and crosses | Done | 2026-12-17 | T-B3 passes. T-B4 passes for signals; its part about positions comes with M4.3. D51 confirmed |
| M4.3 | Position state machine, risk exits, era handling, warm-up | Done | 2026-12-17 | T-B4, T-B11 and T-B13 pass; T-B12 passes for the status, its Sharpe part passes since M4.5. Flips changed by D54 |
| M4.4 | Cost model from component rates | Done | 2026-12-17 | T-B8 passes. T-B9 passes for the daily costs; its part about returns passes since M4.5. D55 confirmed |
| M4.5 | Return calculation with next-open fills | Done | 2026-12-17 | T-B1, T-B2, T-B14 and T-B15 pass; so do the parts of T-B9 and T-B12 left open by M4.3 and M4.4 |
| M4.6 | `run_many` with indicator cache and multiprocessing | Done | 2026-12-17 | T-B10 passes. 10,000 grid trials on one instrument in 8.4 s in one process (NFR-4 target: 10 minutes) |
| M4.7 | vectorbt cross-check harness | Done | 2026-12-17 | T-B7 passes, on the whole grid too. M5.1 should point the test at the generator's own specs |
| M4.8 | Parameter-sensitivity computation | Done | 2026-12-17 | Unit tests pass, on specs whose variants are written out. D57 confirmed |

### M5 — Generators (FR-S2…S5)

| Task | Summary | Status | Date | Notes |
| --- | --- | --- | --- | --- |
| M5.1 | Grid generator for all families | Done | 2026-12-17 | T-G1 and T-S6 pass. Pool built: `grid-main-c7c74e2525`, 9,000 strategies |
| M5.2 | Provider interface, `ReplayProvider`, call log | Not started | | |
| M5.3 | Anthropic, OpenAI and Google adapters | Not started | | |
| M5.4 | Planner, resume, budget guard, concurrency | Not started | | |
| M5.5 | Response extraction and validation | Not started | | |
| M5.6 | Prompt bank v1 | Not started | | |
| M5.7 | `alpha gen probe` | Not started | | |
| M5.8 | pin model versions (owner) | Not started | | |
| M5.9 | Free-code generator and sandbox | Not started | | |

### M6 — Experiment runner (FR-E1…E8)

| Task | Summary | Status | Date | Notes |
| --- | --- | --- | --- | --- |
| M6.1 | Run registry, deterministic run IDs, `run.json`, trial-log and returns-matrix… | Not started | | |
| M6.2 | Trial orchestration across instruments, datasets, eras, cost profiles | Not started | | |
| M6.3 | Run-level metrics stage writing `metrics/*.parquet` | Not started | | |
| M6.4 | E1 and E2 experiment modules | Not started | | |
| M6.5 | E3 module | Not started | | |
| M6.6 | E4 module | Not started | | |
| M6.7 | Robustness module | Not started | | |
| M6.8 | Holdout command and ledger | Not started | | |

### M7 — Detector (FR-X1…X3)

| Task | Summary | Status | Date | Notes |
| --- | --- | --- | --- | --- |
| M7.1 | Dataset builder | Not started | | |
| M7.2 | Time and instrument splits with guard test | Not started | | |
| M7.3 | Models, scaling, training | Not started | | |
| M7.4 | Evaluation | Not started | | |

### M8 — Figure pipeline (FR-O1)

| Task | Summary | Status | Date | Notes |
| --- | --- | --- | --- | --- |
| M8.1 | Shared matplotlib style | Not started | | |
| M8.2 | Fig 1 and Fig 2, Table 1 | Not started | | |
| M8.3 | Fig 3 and Table 2 | Not started | | |
| M8.4 | Fig 4 | Not started | | |
| M8.5 | Table 3 and Fig 5 | Not started | | |
| M8.6 | `alpha figures build` and `alpha repro` | Not started | | |

### M9 — REST service (FR-O3)

| Task | Summary | Status | Date | Notes |
| --- | --- | --- | --- | --- |
| M9.1 | App skeleton, error envelope, pagination helpers, DuckDB access | Not started | | |
| M9.2 | System, data and pool endpoints | Not started | | |
| M9.3 | Run, trial and metric endpoints | Not started | | |
| M9.4 | Detector, figure, holdout endpoints | Not started | | |
| M9.5 | `POST /runs` with subprocess execution and progress | Not started | | |
| M9.6 | Miniature fixture artifacts tree | Not started | | |

### M10 — Dashboard (FR-O4)

| Task | Summary | Status | Date | Notes |
| --- | --- | --- | --- | --- |
| M10.1 | Vite scaffold, routing, layout, theme, API client with generated types | Not started | | |
| M10.2 | Shared components | Not started | | |
| M10.3 | Overview, Data, Instrument pages | Not started | | |
| M10.4 | Pools, Pool detail, Strategy pages | Not started | | |
| M10.5 | Runs, Run detail, Trial pages | Not started | | |
| M10.6 | Experiment views E1–E5 | Not started | | |
| M10.7 | Figures, Holdout, Decisions pages | Not started | | |
| M10.8 | End-to-end flows | Not started | | |

### M11 — Pilot and scale-up

| Task | Summary | Status | Date | Notes |
| --- | --- | --- | --- | --- |
| M11.1 | LLM pilot at 500 per cell (owner) | Not started | | |
| M11.2 | Build grid pool matched in size to the pilot's valid strategies | Not started | | |
| M11.3 | Run E1 on signal-free data with both pools | Not started | | |
| M11.4 | Run E2–E4 on development eras | Not started | | |
| M11.5 | Train detector on development eras | Not started | | |
| M11.6 | scale-up size per cell (owner) | Not started | | |
| M11.7 | Scale-up generation and re-run | Not started | | |
| M11.8 | Robustness set R, including minute bars and free-code subset | Not started | | |

### M12 — Pre-registration and holdout

| Task | Summary | Status | Date | Notes |
| --- | --- | --- | --- | --- |
| M12.1 | complete `PREREGISTRATION.md` (owner) | Not started | | |
| M12.2 | Full dry run of the holdout command on fixtures | Not started | | |
| M12.3 | `alpha holdout run` (owner) | Not started | | |
| M12.4 | `alpha repro` | Not started | | |
| M12.5 | Publish prompts, manifest and archived LLM outputs alongside the paper | Not started | | |

## Open questions for the owner

| # | Question | Raised | Answer |
| --- | --- | --- | --- |
| Q1 | Confirm or change proposed decisions D11–D22 | 2026-12-09 | Confirmed 2026-12-15; conditions on D11 and D13 noted in `DECISIONS.md` |
| Q2 | Is 24 months the intended holdout length (plan says 18–24)? | 2026-12-09 | Confirmed 2026-12-16: 24 months |
| Q3 | Which Kite Connect plan is the account on, and does it include historical data? | 2026-12-09 | Answered 2026-12-15: paid plan, historical data included. How far back the data goes is still checked in M1 (D13) |
| Q4 | Budget ceiling for LLM generation across pilot and scale-up | 2026-12-09 | |
| Q5 | Does H3b's direction (LLM pool has lower N_eff than the grid) stand after the signal-free pilot? (L5) | 2026-12-12 | |
| Q6 | Confirm or change D36: indicators with equal definitions count as one in the spec hash | 2026-12-14 | Confirmed 2026-12-15 |
| Q7 | Confirm or change D40: expected maximum Sharpe floored at zero for N below about 1.28 | 2026-12-15 | Confirmed 2026-12-15 |
| Q8 | Confirm or change D41: SPA reports the consistent p-value with lower and upper beside it; flat strategies are left out | 2026-12-15 | Confirmed 2026-12-15 |
| Q9 | If the final run crashes after the ledger is written, may the same run be resumed? As designed, the holdout would be used up without a result. Suggested: allow a resume only with the same run ID, git commit and pre-registration hash, and record each one in the ledger. Needed before M6.8 | 2026-12-17 | |
| Q10 | Drop MAZDOCK's eight bars from before its listing? Suggested: yes, by a config entry giving the listing date, applied by the checks and the freeze; the raw responses stay as they are. Needed before the freeze | 2026-12-17 | Agreed 2026-12-17, as suggested (D43) |
| Q11 | Keep the eleven stock-days with zero volume as delivered? Suggested: yes, with this explanation, and freeze with `--accept-failed-checks`. Needed before the freeze | 2026-12-17 | Agreed 2026-12-17, as suggested (D43) |
| Q12 | Where a day has two different daily bars, which is kept? Suggested: the later one. Concerns four NIFTY BANK days in 2015. Needed before the freeze | 2026-12-17 | Agreed 2026-12-17, as suggested (D44) |
| Q13 | Make 2015-08-10 an exception to D44 for NIFTY BANK and keep the earlier bar? Suggested: yes, as a named exception in the config. Needs a new freeze | 2026-12-17 | Agreed 2026-12-17 (D45) |
| Q14 | Does D11 stand: spot index as the main series, futures only as robustness? Suggested: yes; the roll jumps are about +0.33% a month | 2026-12-17 | Agreed 2026-12-17, as suggested (D46) |
| Q15 | How to treat stocks whose demergers are not adjusted (CGPOWER, ADANIENT, GRASIM, MOTHERSON; perhaps SIEMENS and VEDL in the holdout period)? Suggested: list the break dates in the config and leave a stock out of any era whose in-sample or out-of-sample window contains one; no history from before a break as warm-up; frozen files unchanged. Needed before M6 | 2026-12-17 | Agreed 2026-12-17, as suggested (D47) |
| Q16 | EICHERMOT's volume before its split of 2020-08-24 is about a tenth of what it should be. Suggested: keep as delivered and state it; only volume signals are affected, for the length of their lookback | 2026-12-17 | Agreed 2026-12-17, as suggested (D48) |
| Q17 | 54 stock-days with odd opening prices, 47 before April 2013. Suggested: keep as delivered and state it as a limitation of the stock results; the indices have none | 2026-12-17 | Agreed 2026-12-17, as suggested (D48) |
| Q18 | Draw the days of `shuffle` with replacement instead of permuting them (changes D18 and T-Y1)? Suggested: yes. A permutation ties the out-of-sample days to the in-sample ones; see the discovery of this date. Needed before M6.4 | 2026-12-17 | Agreed 2026-12-17, as suggested (D49) |
| Q19 | Confirm how `gaussian` makes its open, high and low (`SDD.md` §5.6), which D18 leaves open, and that the log mean stays the one removed? Suggested: yes to both, stating the small positive drift. Needed before M6.4 | 2026-12-17 | Agreed 2026-12-17, as suggested (D49) |
| Q20 | Confirm D50, the exact indicator definitions, with `stddev` in percent? Suggested: yes. Needed before the first LLM pool, better before M4.5 | 2026-12-17 | Confirmed 2026-12-17 |
| Q21 | Confirm D51: the rule for crosses, and unknown instead of false where a value is missing? Suggested: yes. Better before M4.5 | 2026-12-17 | Confirmed 2026-12-17 |
| Q22 | What happens to a strategy in era E-A, which starts where the data starts and so has no bars for warm-up? Suggested: it stays flat until all its operands have values, those days count as flat days, and `not_applicable` is kept for a strategy that gets no value before the in-sample window ends. See the discovery of this date. Needed for M4.3 | 2026-12-17 | Agreed 2026-12-17, as suggested (D52) |
| Q23 | Allow a long/short strategy to flip at one open, when the exit of one side and the entry of the other are true on the same bar? Suggested: yes; it changes `SDD.md` §6.2. See the discovery of this date. Needed for M4.5, whose golden cases depend on it | 2026-12-17 | Agreed 2026-12-17 (D54) |
| Q24 | Confirm D53, the remaining position rules? Suggested: yes. Better before M4.5 | 2026-12-17 | Confirmed 2026-12-17 |
| Q25 | Confirm D55: the roll cost spread over the days held, today's rates for all years, and the futures premium left out and stated? Suggested: yes. Better before M4.5 | 2026-12-17 | Confirmed 2026-12-17 |
| Q26 | What exactly are the trading rules of the eight grid families? Suggested: long only; crosses for `sma_cross`, `ema_cross` and `macd_cross`; close above / below its SMA; RSI below entry / above exit; close below the lower band / above the middle band; close above the highest high / below the lowest low; ROC above / below the same threshold. Needed before M5.1 | 2026-12-17 | Agreed 2026-12-17, as suggested (D56) |
| Q27 | Confirm D57, the details of `param_sensitivity`, above all that a variant without trades counts as Sharpe 0? Suggested: yes. Needed before M6.4 | 2026-12-17 | Confirmed 2026-12-17 |

## Discoveries and deviations

Record anything that differs from the documents: a Kite behaviour, a model that ignores temperature, a tolerance that had to change, with the date and the affected document.

| Date | Finding | Affected docs | Action |
| --- | --- | --- | --- |
| 2026-12-12 | The grid in `CONFIG.md` §7 produced about 218 strategies against `target_size: 9000` | `CONFIG.md`, `STRATEGY_SPEC.md` | Grid redefined: 13,962 strategies (D23) |
| 2026-12-12 | Raw `oos_sharpe <= 0` mostly records market direction for long-biased strategies | `SDD.md`, `CONFIG.md`, `PREREGISTRATION.md`, `API.md` | Primary label now uses excess return (D24) |
| 2026-12-12 | No parameter is fitted to data, so complexity cannot itself cause overfitting in this design | `PRD.md`, `PREREGISTRATION.md`, `SDD.md` | H3 and H4 reworded; `n_params` out of primary detector features (D25, D26) |
| 2026-12-12 | Pinned models' training data will probably cover most of the holdout window; "holdout is recent" was not a mitigation | `PRD.md` §9 | Instrument-blind sub-pool added (D32) |
| 2026-12-12 | The repository is not yet under git; the holdout guard, run provenance and pre-registration depend on it | — | To do in M0.1 |
| 2026-12-14 | The repository was already under git (owner's initial commit `c0d46bd`) when M0.1 started | — | Nothing to do; the entry above is closed |
| 2026-12-14 | D23 says "all seven families"; `CONFIG.md` §7 lists eight, and eight are needed to reach 2,327 base combinations (verified by test) | `DECISIONS.md` (not edited: history) | Read D23 as eight families |
| 2026-12-14 | `CONFIG.md` §5 says validation rejects placeholder model names, but M0.2 requires the committed `llm.yaml`, which has placeholders, to load | `CONFIG.md` §5, `API.md` §1.10 | Placeholders are rejected by `LLMConfig.require_pinned()` at generation time, not at load |
| 2026-12-14 | `CONFIG.md` did not state how `extends` merges or which keys an experiment file may have | `CONFIG.md` §2 | Merge rules written down; experiment files carry only `extends`, `experiment`, `seed`, `pools` until M6 adds more |
| 2026-12-14 | `SDD.md` §2 placed seeds under `runner/`, but the synthetic-data and generator components also need seeds and IDs and must not import the runner | `SDD.md` §2, `API.md` §1.11 | `seeds.py`, `ids.py`, `log.py` are top-level modules of the package |
| 2026-12-14 | `STRATEGY_SPEC.md` did not say how depth is counted, whether unknown fields are errors, how `14.0` and `null` are treated, where `output` sits, or what the full reason-code list is | `STRATEGY_SPEC.md` §3–4, `DECISIONS.md` | Owner decided D33–D35; `output` placement and the 23 reason codes written into `STRATEGY_SPEC.md` |
| 2026-12-15 | Hansen (2005) has no worked example small enough to reproduce, and its page-17 recursion reuses the first uniform draw at each restart (a misprint, judged from the sentence below it and from Politis and Romano) | `DECISIONS.md`, `SDD.md` §7 | D41 proposed; correctness rests on a brute-force reference and simulations |
| 2026-12-15 | T-M4 asked for the expected-maximum formula to match a simulation "within sampling error", but the formula is a large-N approximation and is 2.3% above the exact value at N = 10; a tight simulation shows the gap | `TESTING.md` T-M4 | Wording corrected; the test compares the simulation with the exact integral within sampling error, and the formula with both within its measured approximation error |
| 2026-12-15 | The formula also turns negative for N below about 1.28, which matters only because N_eff can be fractional | `DECISIONS.md`, `SDD.md` §7, `API.md` §1.6 | D40 proposed: floor at zero |
| 2026-12-15 | T-M12 refers to "the wrapper" for DSR, which no document defined | `API.md` §1.6 | `dsr_from_returns` added: it takes the return series and the caller's per-period Sharpe and refuses a value that does not match the series |
| 2026-12-15 | The PSR paper's example prints its inputs to three decimals; on those inputs the third value is 0.9535 against the printed 0.953 | — | That test allows one unit of the last printed digit; the DSR example reproduces to all four printed decimals |
| 2026-12-15 | The participation ratio of D12, computed from sample correlations, is biased low when strategies outnumber days: 1,285 for 9,000 independent simulated strategies over 1,500 days. D12 also did not say which clustering to use or what to do with a flat strategy | `SDD.md` §7, `API.md` §1.6, `CONFIG.md`, `DECISIONS.md` | Owner decided D39: corrected value is primary, raw reported beside it. `PREREGISTRATION.md` still has a blank for the primary N_eff method; the owner fills it |
| 2026-12-15 | PBO was implemented from the procedure in `SDD.md` §7 without the Bailey et al. (2017) paper to hand. No expected value in the tests comes from the paper: they use hand calculation, a brute-force reference and statistical properties | `SDD.md` §7 | Closed 2026-12-15: rank, relative rank, logit and estimator match Algorithm 2.3 and section 3.1. The page-9 ranking example and the combination counts are now tests. The PBO figures of its section 6 (55%, 13%) come from unpublished random series and cannot be reproduced |
| 2026-12-15 | The PBO paper is not consistent about the middle rank: Eq. (2.2) counts rank < N/2, section 3.1 counts logits up to 0. It also prints 12,780 combinations for S = 16 where its own Eq. (2.3) gives 12,870 | `SDD.md` §7 | Kept the estimator of section 3.1, as `SDD.md` already specified; the two differ by about 1/N |
| 2026-12-15 | The trial log names `return_ann`, `skew`, `kurt`, `max_dd` and `turnover` but no document defined them | `SDD.md` §6.8 (new), `API.md` §1.6, `DECISIONS.md` | Owner decided D37 |
| 2026-12-15 | With the number check placed before the range in a field's type, pydantic enforced the range but exported it as `ge`/`le`, which are not JSON Schema keywords; a standard validator, and an LLM reading the schema, would have seen no ranges | — | Order swapped in `spec/schema.py`; ranges now export as `minimum`/`maximum`; a test guards it |
| 2026-12-15 | The exported schema is the LLM's only format guidance (D31), but `STRATEGY_SPEC.md` did not say whether it carries the rules a JSON Schema cannot express | `STRATEGY_SPEC.md` intro | Whole-spec rules and vocabulary meanings are in the schema as description text, taken from `STRATEGY_SPEC.md` §3–4; owner to review with the prompt bank (L3) |
| 2026-12-14 | The canonical-form steps in `STRATEGY_SPEC.md` §5 are circular (ids depend on argument order, argument order on ids), and canonical JSON cannot be parsed back as a spec because it has no `name` | `STRATEGY_SPEC.md` §5, `API.md` §1.3, `DECISIONS.md` | Procedure pinned down in §5; D36 proposed; `spec_from_canonical` added for the round trip in T-S4 |
| 2026-12-14 | One `uv run pytest` call hung for five minutes and was killed; the same tests pass in about a second on every later run, with and without `uv run` | — | Explained on 2026-12-15: a later run reported 15 hours of wall-clock time for 367 passing tests, so the machine had gone to sleep mid-run. Not a defect; keep the machine awake during long runs |
| 2026-12-14 | ruff 0.17 formats Python code blocks inside Markdown, which would rewrite the samples in `docs/API.md` | — | `*.md` excluded from ruff in `pyproject.toml` |
| 2026-12-15 | `API.md` named `BootstrapResult` without defining it, and no document gave the interval level or method, the output columns of the best-of-N curve, or what a subset with no eligible trial contributes | `API.md` §1.6, `SDD.md` §7, `CONFIG.md`, `DECISIONS.md` | D42; `best_of_n_winners` and `metrics.bootstrap.level` added |
| 2026-12-15 | `BROKER_Zerodha.md` §3 had the login command print the Kite login URL, which contains the API key | `BROKER_Zerodha.md` §3 | The command prints a local address that forwards to it |
| 2026-12-16 | NSE publishes only the current Nifty 100 list, so the list for the freeze date (2026-11-30) was retrieved on 2026-12-16. It shows the review in force from 2026-09-30; the next is due at the end of March 2027, and a web search found no change in between. Recently listed members (for example VAML, TMCV, ENRIN, TATACAP, HYUNDAI) will have no bars in early eras | `CONFIG.md`, D2 | Retrieval date and this reasoning are recorded in the file itself |
| 2026-12-16 | `BROKER_Zerodha.md` §6 had the fetcher write Parquet files before the freeze, which would have left holdout prices in an unguarded file that `SDD.md` §4 does not list | `BROKER_Zerodha.md` §6, `SDD.md` §4 and §11 | The fetch stores raw responses only; the freeze builds and splits the Parquet files |
| 2026-12-16 | NSE's yearly holiday circulars are not the final word: eight closures were added later (elections, 22 January 2024 and others) and Bakri Id 2023 moved by a day. Moharram 2013 is 14 November in the circular and 15 November in one public calendar package. No source was found for special Saturday sessions before 2015 | `configs/calendar/nse_holidays.csv` | Later changes are in the file with their own sources. The open points show up in `alpha data check` as days missing or unexpected in every instrument |
| 2026-12-16 | `API.md` had `run_checks(symbols)` read its configuration by itself, and `BROKER_Zerodha.md` §9 did not say how special sessions are treated or what the report may show about the holdout | `API.md` §1.1, `BROKER_Zerodha.md` §9, `CONFIG.md` | Configuration is passed in; special sessions are noted, never required; the report has dates and counts only, and no jump sizes on or after `holdout_start` |
| 2026-12-16 | **Holdout exposure, minor.** While looking for NSE's calendar files the agent downloaded NSE's public index file for 2024-12-02 and displayed its first 200 characters, which included that day's Nifty 50 open and high. That day is in the holdout | — | One index, one day; nothing was derived from it and no choice depended on it. No price files will be downloaded for such lookups. To be mentioned if the paper describes how the holdout was protected |
| 2026-12-16 | The fetcher took any manifest as covering every interval, so after a daily-only freeze the first minute fetch (M1.12) would have needed `--refetch` | `BROKER_Zerodha.md` §6 | An interval counts as frozen only if the manifest lists it. A test that had an empty `fetch_rounds` stand for a daily freeze now names the interval |
| 2026-12-16 | `API.md` gave the manifest functions without arguments and no freeze function, and no document said whether failed checks block the freeze | `API.md` §1.1, `BROKER_Zerodha.md` §6 | They block it unless accepted explicitly, and the manifest records it. This follows the rule that every failure needs a written explanation |
| 2026-12-17 | `API.md` had `load_bars_with_holdout` in the module that promises to have no path to the holdout, and `SDD.md` §11 did not say what makes a token valid or which text marks the pre-registration final | `API.md` §1.1, `SDD.md` §11 | The guard has its own module, `data/holdout.py`; a token is checked against a hash in the ledger; the status line must begin `Status: **FINAL**` |
| 2026-12-17 | First run of the data checks, on 104 instruments. 81 instruments lacked 2013-11-15 and had 2013-11-14: the Moharram holiday was moved by a day. Seven special Saturday sessions from 2010 to 2014 were not in the calendar | `configs/calendar/nse_holidays.csv` | Corrected, each day from its own source |
| 2026-12-17 | MAZDOCK has eight bars before its listing on 2020-10-12 (source: chittorgarh.com), one a month from 2017-12-04 to 2018-07-02, all failing the price check and at least the last with a closing price of zero. Left in, they would make the stock look traded since 2017 and admit it to an era it has no data for | `CONFIG.md`, D43 | Left out through `data.listed_from` |
| 2026-12-17 | Eleven stock-days have zero volume: ABB, ADANIENSOL, ADANIENT, ADANIGREEN, ADANIPORTS and ADANIPOWER on 2018-10-03; BPCL, BOSCHLTD and BRITANNIA on 2018-09-06; WIPRO on 2018-09-05; SOLARINDS on 2011-05-11. The 2018 cases are neighbours in alphabetical order, which points to gaps at the source, not to days without trading; that is an inference | D43 | Kept as delivered, with this explanation |
| 2026-12-17 | Coverage. Daily data does start in January 2010 for the indices and most stocks, as D13 assumed. NIFTY-FUT starts on 2010-10-14, BANKNIFTY-FUT on 2011-03-08 and NESTLEIND on 2010-01-08, so under the full-window rule of `SDD.md` §6.3 they do not enter era E-A. Saturday sessions and some Muhurat days have bars for only 6 to 8 instruments | — | To be kept in mind for the futures robustness runs (D11) and for M6 |
| 2026-12-17 | The first freeze stopped, before writing anything, because 4,324 daily bars carry a time other than 00:00: NIFTY BANK up to 2018-11-30, COALINDIA and ONGC from 2015-12-31 to 2018-11-30, both futures from 2017-07-03 to 2019-01-21. The data check had compared dates only and missed it | `BROKER_Zerodha.md` §9 | New note `time_of_day`; the freeze stamps the date at 00:00 |
| 2026-12-17 | For the same reason the check had missed six days with two bars. COALINDIA and ONGC on 2015-12-31: identical. NIFTY BANK on 2015-06-29, 2015-07-02, 2015-08-10 and 2015-11-11: closes 0.1% to 2.0% apart. On 2015-06-29 the first bar's return of -2.67% is the fall reported at 09:27 that morning (Business Standard), the second's -0.71% is near the Nifty's reported -0.75% at the close. On 2015-11-11 the first bar's close equals the day before, and the second is stamped in the Muhurat session | `BROKER_Zerodha.md` §9 | The check now finds repeats by day; the later bar is kept (D44) |
| 2026-12-17 | NIFTY BANK has about a hundred daily bars between 2015-06-22 and 2015-11-20 stamped at irregular times, many before the market opens. Some may be snapshots like the first bars above, even where there is only one | — | To be tested after the freeze on development data, against the Bank Nifty future and the Nifty 50 (M1.10) |
| 2026-12-17 | First freeze: 104 instruments, 325,260 development and 50,515 holdout bars, manifest `c0c57ed589fc482cd3bd566a59e50d78a34339032c3fa5875d7c08095ea84fa5`. Development data was then used to test NIFTY BANK. (a) The bars with irregular times of June to November 2015 are sound: daily returns correlate 0.992 with the Bank Nifty future, 0.987 in the year before and 0.991 in the year after. (b) D44's rule is right for 2015-06-29 and 2015-11-11 and makes no real difference on 2015-07-02, but is **wrong for 2015-08-10**. Regressed on eight bank stocks (298 days, residual s.d. 0.14%), the later bar is off by +5.9 s.d. that day and -6.5 the next; the earlier one by -0.5 and -0.2. Reuters reported the Bank Nifty down 1.37% on 2015-08-11; the earlier bar gives -1.38%, the later -2.24%. (c) A screen for one-day errors that reverse the next day, over about 3,680 development days of each index, finds only this one | D44, D45 | Exception D45; the data was frozen again on 2026-12-17 |
| 2026-12-17 | Spot-check (M1.10). Splits and bonuses are adjusted in price (nine events). Demergers are not reliably adjusted, against Zerodha's own support page: CGPOWER 2015-01-01 and 2016-03-15, ADANIENT 2015-06-03, 2018-04-05 and 2018-09-06, GRASIM 2017-07-19, MOTHERSON 2022-01-14. EICHERMOT's volume is not adjusted before its 2020 split. 54 stock-days have odd opening prices | `BROKER_Zerodha.md` §8 | D47, D48 |
| 2026-12-17 | The continuous futures are not back-adjusted; the day after expiry jumps by about +0.33% against spot | D11, `BROKER_Zerodha.md` §7 | D46 |
| 2026-12-17 | While confirming the SIEMENS and VEDL demergers by web search, the agent saw a few reported prices of these two stocks for 2025-04-07 and 2026-04-30 in the result summaries. No holdout file was read, nothing was chosen from them, and both stocks are left out of E-H | D47 | Logged |
| 2026-12-17 | M4.3 and M6.2 must call `break_in_era` and `history_start`; nothing uses them yet | `SDD.md` §6.3 | To do in M4.3 and M6.2 |
| 2026-12-17 | `shuffle` is not quite signal-free as D18 defines it. All paths of a source share the same days, so a path whose in-sample days did well has only worse days left out of sample. Measured on NIFTY 50 with 42 moving-average pairs plus holding, 3,000 paths, no costs: the best in-sample long/short strategy has a mean out-of-sample Sharpe of -0.06, -0.05 and -0.08 in E-A, E-B and E-C (standard error 0.013), against 0.00 to 0.02 when days are drawn with replacement and -0.02 to 0.00 for `sign_flip`. For long/flat strategies the mean is near zero but the winner's in-sample and out-of-sample Sharpe correlate at -0.13 to -0.19 | D18 | Changed by D49 |
| 2026-12-17 | The documents gave one file per instrument and dataset, but a dataset has several paths. Each path is now its own dataset, `synth:<synth_id>-p<path>`, which is also the cluster of D29 | `SDD.md` §4, `API.md` §1.2 | Documents corrected |
| 2026-12-17 | Era E-A has no warm-up. Its in-sample window starts on 2010-01-01 and the data on 2010-01-04. Read literally, `SDD.md` §6.3 (a lookback longer than the history before the era gives `not_applicable`) rules out every strategy in E-A, since each uses at least one indicator and every indicator needs an earlier bar. The longest possible warm-up is 519 bars. CGPOWER in E-C is also short of history, through D47 | `SDD.md` §6.3, D13 | D52 |
| 2026-12-17 | The rule that a flip takes two bars (`SDD.md` §6.2) breaks long/short strategies that enter on crosses. The cross that ends the long position is also the short entry; a bar later, when the strategy is flat, the cross is over. Such a strategy trades one side only, and the first cross of the window decides which. On NIFTY 50, 20/100-day averages: 1,101 days long, none short in sample in E-C; none long, 439 short in E-B. Written with `gt` and `lt`, the same idea holds both sides. Long-only strategies are not affected | `SDD.md` §6.2 | Changed by D54 |
| 2026-12-17 | `backtest.annualisation`, `backtest.risk_free_rate`, `backtest.index_series`, `backtest.stock_direction` and `backtest.index_direction` are in the config, but the backtester uses the decided values directly (252, 0, D11, D14). A changed value would be ignored without a word | `CONFIG.md` §4 | M6.2 must pass them on or refuse other values |
| 2026-12-17 | The size of `excess_sharpe` means little for a strategy that is almost always in the market: what is left after its average position has next to no variation. Holding NIFTY 50 in E-B with `realistic` costs gives -11.4, from a mean of -0.23% a year (the roll cost) and a volatility of 0.02%. Its sign, which the failure label uses, is sound: such a strategy has no timing and pays costs | D24, `SDD.md` §6.7 | Summaries of excess Sharpe use medians, never means; to be watched in M6.5, M7 and the figures |
| 2026-12-17 | Dividing one instrument's trials over processes saves next to nothing: 10,000 trials take 8.4 s in one process, 6.8 s in four, 8.2 s in twelve | `SDD.md` §14 | M6.2 gives each process one instrument (`backtest.workers`) and calls `run_many` with one worker |
| 2026-12-17 | The documents give the parameters of each grid family but not its entry and exit rules, its inputs or its direction | `STRATEGY_SPEC.md` §8 | Settled by D56; T-B7 uses these rules |
| 2026-12-17 | Where a family needs the same value in two indicators (`bb_revert`, `macd_cross`), §7 moves one copy at a time, so a variant can mix, say, the MACD line of one setting with the signal line of another. `n_params` counts both copies too | `STRATEGY_SPEC.md` §6, §7 | Kept as specified: an LLM spec is treated the same way. To be remembered when the two pools' sensitivity or `n_params` are compared |

## Work log

Newest first. One entry per session: what was done, what is next.

| Date | Tasks | Summary | Next |
| --- | --- | --- | --- |
| 2026-12-17 | M5.1 | `generators/grid.py` (families, full grid, draw) and `generators/pool.py` (pool files, `load_pool`, used by the LLM pools too); `alpha gen grid`. All 13,962 strategies are valid and distinct. The rules are tested against specs written by hand, and the grid strategy by strategy against the second version written for vectorbt (T-B7). Implementation choices: the pool ID covers the expanded values, so order and notation in the YAML do not matter; the draw's seed is derived from `grid.seed`; no build time is stored. D57 confirmed; gates of M1 and M4 recorded | M5.2 or M6.1 |
| 2026-12-17 | M4.8 | `backtest/sensitivity.py`: `param_sensitivities`, many specs at once with shared indicators, on bars cut off at the end of the in-sample window. Tests write the variants out by hand. About 11 ms per grid strategy. D56 recorded (grid rules), D57 proposed | Owner: Q27. Then M5.1 |
| 2026-12-17 | M4.7 | `tests/helpers/vbt_reference.py` and `tests/backtest/test_vectorbt.py`. All 13,962 grid strategies agree with vectorbt on made-up bars in both windows: positions, trades, total return with and without a flat fee. Take-profit and long/short are checked on samples. Ten bugs planted in the backtester: nine caught; the tenth, an entry and an exit on the same bar, cannot occur in these families and is covered by `test_positions.py`. New development dependency `vectorbt` 1.2.2 (D7), which brings Numba, plotly and others; nothing in `src/` uses it. It takes some seconds to load and to compile, about a minute the first time on a machine | M4.8. Owner: Q26, before M5.1 |
| 2026-12-17 | M4.6 | `run_many`, and `backtest/market.py`: `Market`, which holds one instrument's prices, indicators, windows and benchmark returns, each computed once. `run_backtest` uses it too, so there is one code path. The cache key is the canonical definition of an indicator (`indicator_key`, D36). `sma` no longer computes a deviation it does not need. Checked once against the previous commit on 1,000 grid strategies: all results identical to the last bit. Implementation choices: processes are started with `spawn` on every system; the cache has no limit and lives for one batch. No Numba, no new dependency | M4.7 |
| 2026-12-17 | M4.5 | `backtest/engine.py`: `run_backtest`, `strategy_returns`, `benchmark_returns`, `segment_stats`. Two golden cases written by hand on 30 invented bars, with formulas, committed as CSV; their Sharpe figures were computed outside the package. Details chosen and written into `SDD.md` §6.1: flip days compound their two legs; costs are subtracted; a first bar has a benchmark return of 0; returns that are not finite give `error`. D55 confirmed | M4.6 |
| 2026-12-17 | M4.4 | `backtest/costs.py`: `CostModel`. One buy and one sell per profile worked out by hand in rupees. Round trip in `realistic`: 32.3 bps for a stock, 10.0 bps for an index, plus 24 bps a year of roll cost while held. Writing it down showed that the futures premium is not charged (D55) | Owner: Q25. Then M4.5 |
| 2026-12-17 | M4.3 | Owner agreed to Q23 and Q24. D54: a flip at one open, after signal and risk exits alike; a flip counts as a trade. The tests of the two-bar rule were replaced by tests of the new one | M4.4 |
| 2026-12-17 | M4.3 | `backtest/positions.py`: `hold`, `era_positions`. Tested by hand and against a reference that goes trade by trade. A case by hand found that 100 x (1 + 10/100) is just above 110, so an exact take-profit was missed; the formula was changed, not the test. A plain Python loop, no Numba: about 2.7 ms per backtest of two windows, indicators included; speed is M4.6. D51 confirmed, D52 recorded | Owner: Q23, Q24. Then M4.4 |
| 2026-12-17 | M4.2 | `backtest/signals.py`: `compute_signals`, `signal_warmup`. Tested against a bar-by-bar reference on random and fixture specs, by hand, and for look-ahead by cutting off and shocking the future. Three planted bugs were all caught by the reference tests; the look-ahead tests alone caught one of the two that look ahead. Made-up bars moved to `tests/helpers/bars.py`. D50 confirmed | Owner: Q22, Q21. Then M4.3 |
| 2026-12-17 | M4.1 | `backtest/indicators.py`: `compute_indicator`, `warmup_bars`. Reference versions as plain loops in the tests; cases by hand; cutting off or shocking the future leaves the past bit for bit equal. One-off comparison with TA-Lib in a throwaway environment, no dependency added. The schema text for `stddev` states its unit (D50) | Owner: Q20. Then M4.2 |
| 2026-12-17 | M1.11 | Owner agreed to Q18 and Q19. D49: `shuffle` draws days with replacement; T-Y1 changed with it, and a test added that two halves of a path are uncorrelated. The builder's version is part of the dataset IDs, so all six datasets have new IDs; the old ones, never used, were deleted and rebuilt | M4.1 |
| 2026-12-17 | M1.11 | `alphaillusion.synth`: `make_path`, `build_synth`, `path_dataset`; `alpha synth build`. Choices: the mean is taken out of the gap; the first bar is kept; seeds use the instrument's name, not its position; instruments with a D47 break are refused as sources. Six datasets of 20 paths built from development data and compared with their sources: volatility and kurtosis match, drift and autocorrelation are gone, only `sign_flip` keeps volatility clusters. The CLI stub test now uses `gen grid` as its example in place of `synth build` | Owner: Q18, Q19. Then M4.1 |
| 2026-12-17 | M1.10 | Owner agreed to Q14 to Q17: D46, D47, D48. `data.price_breaks` and `data/breaks.py` added, tests first. The message asking Q15 said ADANIENT leaves two development eras; it is three. Frozen files and manifest unchanged | M1.11 |
| 2026-12-17 | M1.10 | Corporate actions, dividends, opening prices, close definition and futures rolls examined on development data. Ex-dates come from web search results, some pages opened; the record marks which. No code changed | Owner: Q14 to Q17. Then M1.11 |
| 2026-12-17 | M1.9 | Second freeze with D45, verified by the owner: 104 instruments, 325,260 development and 50,515 holdout bars, 625 files, manifest `58c5b1c7b5ca2bc4116408111eb80f343211bda8872244d8553d770e510aed4e`. The screen for one-day errors in the two indices now finds none. The single live smoke test of `BROKER_Zerodha.md` §11 was not run separately; the full fetch covered it | M1.10, M1.11 |
| 2026-12-17 | M1.9 | D45 recorded and applied through `data.keep_first_bar`; the manifest lists such days as `first_kept`. Commit `ec2d5c7` carries this message but holds only the config key and the manifest field; the rule itself, its test and the documents are in the commit after it | Owner: freeze again, verify |
| 2026-12-17 | M1.9, M1.10 | The owner froze the data; counts agree with the fetch (375,789 less 8 and 6). Accepted failures are exactly those of D43 and D44. Index bars tested on development data through `load_bars`: one faulty bar, NIFTY BANK on 2015-08-10 | Owner: Q13. Then freeze again and verify |
| 2026-12-17 | M1.9 | D44 recorded and applied in the freeze. The test that had such days refused, written while the question was open, now tests the rule. Expected failed checks: six repeated days (D44) and eleven zero-volume days (D43) | Owner: check, freeze, verify |
| 2026-12-17 | M1.9 | The second data check matched D43; the freeze then stopped on daily bars with a time of day. Checks extended (repeats by day, time of day, how repeated bars differ), freeze stamps dates. The agent ran `alpha data check` itself to find the cause; its output has dates, counts and, for development days, relative differences | Owner: Q12. Then check, freeze, verify |
| 2026-12-17 | M1.9 | D43 recorded and applied: `data.listed_from` leaves out MAZDOCK's eight rows from before its listing, in the checks and the freeze alike; the report notes them and the manifest counts them. Expected at the next check: only the eleven zero-volume days fail | Owner: check; if only those fail, freeze with `--accept-failed-checks`, then verify |
| 2026-12-17 | M1.9 | The owner ran `alpha data check`. Only `checks.json` (dates and counts) was read to review it, not the bars. Calendar corrected; the report no longer gives a jump from a zero price. Two questions about the data itself are open (Q10, Q11) | Owner: Q10 and Q11. Then check, freeze, verify |
| 2026-12-17 | M1.8 | `data/holdout.py` (`guard_state`, `issue_token`, `load_bars_with_holdout`) and `alpha holdout status`. Tests use temporary git repositories and made-up bars; no real holdout file was read. The guard's part of T-R7 (refusals, ledger written once) is tested here already. Implementation choices: the pre-registration is read and hashed from the latest commit, so line endings do not matter; a damaged ledger counts as used; a test fails if any other module uses the token, to be extended for the final run only | M1.11 |
| 2026-12-16 | M1.7 | `data/manifest.py`, `data/freeze.py`, `alpha data freeze` and `alpha data verify`. T-D8 changes one byte at the start, middle and end of every listed file. Not run on the real data. Implementation choices: the manifest has no freeze time, so the same data gives the same hash; an interrupted freeze is completed by running it again; the command refuses a `holdout_start` other than the one in `configs/base.yaml`; files of instruments no longer in the universe are deleted; daily bars only until M1.12 | Owner: check, freeze, verify. Then M1.8 |
| 2026-12-16 | M1.4, M1.9 | The owner ran `alpha data fetch`: 104 instruments, 375,789 bars, 416 responses, the planned four windows per instrument, as reported by the owner. This confirms the historical-data entitlement and the universe resolution (M1.4 done) | Owner: `alpha data check`. Then M1.7 |
| 2026-12-16 | M1.6 | `configs/calendar/nse_holidays.csv` (2010 to 2026, from the 17 yearly circulars plus later changes), `data/calendar.py`, `data/checks.py` and `alpha data check`. Not yet run on the fetched data. Implementation choices: a bar on a closed day fails like a missing one; jumps are for review and do not fail; days wrong in every instrument are listed separately as likely calendar errors; only daily bars are checked (minute bars come with M1.12); the instrument list comes from the configuration, so no Kite session is needed | M1.7 |
| 2026-12-16 | M1.5 | `data/kite_fetch.py` (`KiteFetcher`, journal, `read_raw_bars`, `KiteDataSource`) and the `alpha data fetch` command. Tests interrupt a 12-window fetch after every window, by crash and by expired session, and check that the resumed run stores the rest once; T-D12 now covers the whole fetch. Implementation choices: a window counts as fetched only if its file still has the recorded hash; gaps are computed from the days covered, so halved windows and changed limits are handled; `data.freeze_date` must be before today; minute bars skip futures. When Kite forces a window to be halved, a crash between the halves repeats at most one request. One new test first claimed that this never happens; the claim was wrong and the test was corrected before commit. Holdout length confirmed by the owner (Q2). Not yet run against Kite | M1.6; owner may run the fetch |
| 2026-12-16 | M1.3 | Manual check passed: the owner ran `alpha data login` against Kite. The file is written only after Kite returns a token, and its presence, size and time were checked without opening it. The token has not yet been used for a data request | M1.5 |
| 2026-12-16 | M1.4 | `data/kite_format.py` (`parse_candles`, `resolve_instruments`), `data/universe.py` (`load_stock_list`) and `configs/universe/nifty100_2026-11-30.csv`, downloaded from NSE's archive site. Tests use a hand-written instrument list with the traps that matter: an index typed `EQ`, the same symbol on BSE and in series BE, an expired contract. Implementation choices: the nearest live futures contract is used; any unmatched instrument is an error naming all of them; timestamps without an offset are refused; duplicate candles are kept for the fetcher to report; the stock list carries a checksum | M1.5 |
| 2026-12-15 | M1.3 | `data/kite_login.py` and the `alpha data login` command: local listener, token exchange, session file. Tests play the browser against a real listener on 127.0.0.1 and Kite through a mock transport. Implementation choices: the listener's request log is silenced, since it would print the request token; stray requests and idle browser connections are tolerated; five-minute wait; `kite.base_url` must now be an `https` address without a path, checked in the config. Not yet run against Kite | Owner: log in once. Then M1.4 |
| 2026-12-15 | M1.2 | `data/kite.py`: `KiteClient` (instrument master and candles), `RateLimiter`, `KiteSession`, `CandlePage` and an error class per documented status. Tests use a mock transport and a simulated clock. Implementation choices: calls evenly spaced rather than bursty; backoff of 1, 2, 4, 8 s with jitter from a private fixed-seed generator that never reaches a result; redirects not followed; `https` required; token expiry checked before every attempt; secrets removed by the client itself, since the logger does not know the access token. T-D12 covers the client here and must be extended to the full fetch in M1.5. The wording of Kite's "exceeds max limit" error is taken from `BROKER_Zerodha.md` and is confirmed only at the live smoke test (M1.9). New dependency: `httpx`, because `BROKER_Zerodha.md` §2 prefers plain HTTPS and its mock transport keeps tests offline | M1.3 |
| 2026-12-15 | M1.1, M3.3 | M3.3: PBO checked against the source paper, no change to results; metrics gate passed. M1.1: `data/bars.py` (schema), `data/source.py` (`Instrument`, `DataSource`), `data/store.py` (`BarStore`, `load_bars`). T-D9 runs against files that deliberately hold rows on both sides of the boundary, and was seen to fail with the filter removed. Implementation choices: `end` is inclusive, like the era windows; a range inside the holdout gives an empty frame; the boundary date comes from `configs/base.yaml` only, and a missing file is an error; duplicates are a schema error, so the fetcher (M1.5) must deduplicate before writing and report what it dropped; symbols are restricted to characters safe in file names; Parquet files are written through a temporary file with a fixed schema and zstd, and equal bars give equal bytes. `load_bars_with_holdout` is left to M1.8. New dependency: `pyarrow` (D19), untyped for mypy | M1.2 |
| 2026-12-15 | M3.7 | `metrics/bestofn.py`: `best_of_n_curve`, `best_of_n_winners` (the winner of every subset, which T-M11 and E3 need), `cluster_bootstrap`, `BootstrapResult`. The owner decided two open points (a winner flat out of sample counts as 0; 95% percentile interval), recorded with four implementation choices as D42; D41 confirmed. Tests: winners at exact rates on pools of three and four trials, N = 1 against the pool median within stated sampling error, monotone IS Sharpe, ineligible trials never chosen yet counting toward N, the cap on eight pool sizes, whole-cluster draws, seed and row-order independence, the interval against an exact two-cluster distribution. New config key `metrics.bootstrap.level`. New dependencies: `pandas` (D19; the interfaces of `API.md` take data frames) and `pandas-stubs` (dev, for mypy strict). Implementation choices: one random stream per draw, shared across N; separate stream tags for the curve and the bootstrap; clusters numbered in sorted key order. One test run hung with no output and was killed; the rerun passed and the cause was not found (the machine may have slept). 620 tests | Check M3.3 against the PBO paper; then M1.1 or M4.1 |
| 2026-12-15 | M3.5 | `metrics/spa.py`: `spa_test`, `SPAResult`, `stationary_bootstrap_indices`, from Sections 2.1 and 3 of the paper the owner supplied. Tests: a brute-force reference with explicit loops agreeing on all three p-values, the variance estimator against explicit sums and against the variance of resampled means, a hand-calculated statistic, properties of the resample indices, p-values uniform over 300 null data sets at five levels within four standard errors, a planted winner rejected, the ordering of the three p-values, and the paper's central property that adding clearly poor strategies leaves the consistent p-value unchanged. One test of mine was wrong and was removed before commit: it asserted that a single noise data set gives p > 0.05, which fails for one data set in twenty by construction (that draw gave 0.03); the 5% level was added to the 300-data-set test instead. Implementation choices: columns are rescaled before any arithmetic (the test is scale-free); autocovariances at all lags come from one Fourier transform per column; 5.7 s at full size | M3.7 |
| 2026-12-15 | M3.4 | `metrics/minbtl.py`: `min_btl` and `min_btl_upper_bound`, from Eq. (6) of the paper the owner supplied. Tests: the two figures the paper states (five years allow 45 trials and not 46; two years allow 7 and not 8, both for a target Sharpe of 1), a hand calculation, the inverse relation with the expected maximum, the bound. Owner confirmed D40. Implementation choice: `min_btl_upper_bound` is not in the original interface list; it is the second half of the same equation and costs one line | M3.5 |
| 2026-12-15 | M3.2 | `metrics/dsr.py`: `expected_max_sharpe`, `sqrt_2lnN`, `psr`, `dsr`, `dsr_from_returns`, `per_period_sharpe`. Formulas read from the papers themselves (PSR Eq. 11; DSR Eqs. 1 and 2), page images checked because text extraction drops the mathematics. Tests: the DSR paper's numerical example with page citations, the PSR paper's example, two values of the expected maximum printed in the MinBTL paper, hand calculations, the T-M3 properties, simulation against the exact integral, the unit check. Owner confirmed D11–D22 and D36; recorded in `DECISIONS.md`. Papers obtained: three downloaded, two supplied by the owner. Implementation choices: `nan` in gives `nan` out; PSR is `nan` when the variance term under the root is not positive; PSR returns exactly 0.5 at the benchmark; the normal distribution functions come from scipy | M3.4, M3.5 |
| 2026-12-15 | M3.6 | `metrics/neff.py`: `n_eff`, `participation_ratio` (`NeffResult` with corrected and raw values), `cluster_count`, `correlation_eigenvalues` (for the spectrum the REST service shows). Tests: T-M10 for both methods, two- and three-column cases worked by hand, the raw value against the eigenvalue formula of D12, average linkage told apart from single and complete linkage on a hand-built case, the bias and its repair at 2,000 strategies over 250 days, flat columns, invariances, bad input. New config key `metrics.neff.cluster_threshold`. New dependencies: `scipy` (hierarchical clustering; writing average linkage by hand would be slower and one more thing to verify; M3.2 will also need its normal distribution) and `scipy-stubs` (dev, so mypy stays strict). Implementation choices: the sum of squared correlations comes from the smaller of the N×N and T×T product matrices, so 9,000 strategies need no 9,000 × 9,000 matrix; pairwise distances for clustering are built in slabs straight into the condensed form (about 325 MB at 9,000 strategies, plus the working copy inside scipy); N_eff is `nan` when no strategy varies | M3.7, M1.1 or M5.1; M3.2 once the papers arrive |
| 2026-12-15 | M3.3 | `metrics/pbo.py`: `pbo_cscv`, `PBOResult`, `n_cscv_combinations`. Tests: two cases worked by hand, agreement with a brute-force reference (explicit loops, no shared code) on fixed and random shapes including flat and tied strategies, PBO near 0.5 on noise averaged over 40 matrices, PBO of 0 with a planted winner, invariance to scale, column order and chunk size. Implementation choices: per-block sufficient statistics and matrix products instead of indexing rows (first version took about 105 s for 9,000 strategies, final 8.4 s); whether a strategy is constant on a half is decided exactly from per-block flags and integer codes, not from a computed variance; columns are centred before the sum-of-squares arithmetic; work is chunked to bound memory | M3.6 |
| 2026-12-15 | M3.1 | `metrics/sharpe.py`: `sharpe`, `annualised_return`, `annualised_volatility`, `skewness`, `kurtosis`, `max_drawdown`, `turnover`, `exposure`, `excess_sharpe`. Pure functions; each docstring states source and units. Tests are hand calculations written out beside each assertion, plus a property test. Implementation choices: undefined statistics are `nan`; a series is tested for being constant on the data itself, because the computed standard deviation of a constant series can be a tiny non-zero number and would give an enormous Sharpe; moments are computed on deviations scaled by their largest value so tiny inputs do not underflow (the property test found a division by zero there); no risk-free parameter, since D22 sets it to zero and a caller can subtract a rate first. `exposure` and `excess_sharpe` are implemented here because `API.md` places them in `metrics`; their golden test T-B15 stays with M4.5 | M3.3 |
| 2026-12-15 | M2.4 | `spec/export.py`: `json_schema`, `export_json_schema`; `schemas/strategy_spec.v1.json` committed. `cli.py`: `alpha spec validate <file>` (prints validity, hash, complexity; exit 1 with reason codes when invalid) and `alpha spec export-schema [--out]`. Tests: the committed file equals a fresh export; the schema is valid draft 2020-12 and states the documented ranges; schema and model agree on every fixture and on generated specs with one random replacement, deletion or addition. Implementation choices: pydantic's `title` and OpenAPI `discriminator` annotations are stripped from the export and description paragraphs are unwrapped, to keep the prompt short and standard. New dev dependencies: `jsonschema`, `types-jsonschema` (independent validator for T-S7). The fixture half of M2.4 was already done in M2.1 | M3.1 |
| 2026-12-14 | M2.3 | `spec/complexity.py`: `complexity`, `numeric_slots` (the free numeric values with their schema ranges, read from the pydantic field constraints so ranges are stated once), `perturbed_values`, `perturbations`. Tests: hand counts for the ten fixtures, hand arithmetic for the perturbed values of the document's example, and a property test that every variant is valid and differs in exactly one value. Implementation choices: complexity is measured on the spec as written, not the canonical form; integer perturbation uses exact rational arithmetic (floating point turns 20 × 1.1 into just over 22, which would round to 23); non-integer results are kept to 12 significant digits; a lag may be perturbed to 0. `STRATEGY_SPEC.md` §6–7 state these details | M2.4 |
| 2026-12-14 | M2.2 | `spec/canonical.py`: `canonical_form`, `canonical_json`, `spec_hash`, `spec_from_canonical`. Tests: a canonical string derived by hand for the document's example, 12 presentation changes that must not move the hash, 18 logic changes that must, and property tests over generated specs (`tests/helpers/spec_strategies.py`, a hypothesis generator of valid specs that later backtester tests will reuse). Implementation choices: own compact serialiser so number formatting is under control; whole-number floats below 1e15 are written as integers; `tests` added to pytest's `pythonpath` so test helpers can be imported | M2.3 |
| 2026-12-14 | M2.1 | `spec/schema.py`: frozen pydantic models that hold every rule a JSON Schema can express (one model per indicator shape, conditions discriminated by `op`, operands by which key is present). `spec/validation.py`: `parse_and_validate`, the `Reason` codes, and the semantic stage. `spec/tree.py`: condition-tree walkers shared with later tasks. Fixtures under `tests/fixtures/specs/`, hand-written; invalid ones are named `<reason>__<what>.json`. The valid set already covers every indicator, output, input, operator and operand form, which M2.4 asked for. Implementation choices: reason-code names and granularity (owner to review the table in `STRATEGY_SPEC.md` §4); a spec that fails the semantic stage returns `spec=None`; duplicate JSON keys are rejected; no upper limit on indicator `id` length | M2.2 |
| 2026-12-14 | M0.3, M0.4 | `cli.py`: Typer app with every command of `API.md` Part 3 as a stub. `log.py`: console and JSON-lines handlers that redact secret values. `seeds.py`: `SeedSequence(root).spawn()` in a fixed, named order. `ids.py`: canonical JSON, SHA-256 content hash, `<name>-<10 hex>` IDs. Implementation choices: stubs exit with code 1; ID names are restricted to lower-case letters, digits, `-` and `_`; canonical JSON refuses NaN and non-JSON types. New dependencies: `typer` and `numpy` (both D19) | M2.1 |
| 2026-12-14 | M0.2 | Config system in `alphaillusion.config`: `models.py` (one frozen pydantic model per section, unknown keys forbidden), `loader.py` (`extends` deep merge, duplicate-key rejection), `resolved.py` (deterministic YAML, LF), `env.py` (secrets as `SecretStr`; never part of `Config`). Wrote `configs/base.yaml`, `costs.yaml`, `grid.yaml`, `llm.yaml` and seven experiment files. Implementation choices: model defaults mirror the `CONFIG.md` tables and a test pins `base.yaml` to them; `costs`, `grid`, `llm` have no code defaults; all experiment files use seed 20261209 (the `CONFIG.md` example) and pool names `grid-main` / `llm-pilot`, to be revisited by the owner before real runs; extra sanity rules on eras listed in `CONFIG.md` §4. `holdout_final.yaml` exists only as a stub config so the documented file set loads; nothing reads holdout data. New dependencies: `pydantic` (D19), `pyyaml` (YAML configs), `python-dotenv` (`.env` parsing without touching `os.environ`), `types-pyyaml` (dev, for mypy). `API.md` §1.10 added | M0.3 |
| 2026-12-14 | M0.1, M0.5 | Scaffold: `pyproject.toml` (hatchling, `src/` layout, Python 3.12), `uv.lock`, `Makefile` (`check`, `test-all`, `format`), `.gitignore`, `.env.example`, eleven empty component subpackages, a smoke test. Implementation choices: ruff line length 100 with rule sets E, F, W, I, UP, B, SIM, C4, PT, NPY, RUF; mypy strict on `src/`; pytest markers `slow` (out of `make check`) and `live` (never run by make). Dev dependencies only, as `TESTING.md` §1 lists: ruff, mypy, pytest, hypothesis, pytest-xdist; runtime dependencies are added by the tasks that need them. `uv` 0.13.15 and GNU make 4.4.1 were installed on the owner's machine with winget | M0.2 |
| 2026-12-12 | — | Design review with the owner before any code. Decisions D23–D32 recorded and all affected documents updated: grid size, excess-return failure label, RQ2/H3/H4 wording, scope statement (title unchanged), sign-flip signal-free method, N cap and cluster bootstrap, detector baselines, structured output off, instrument-blind leakage check. M9 and M10 moved after M11.5. Root `README.md` written. New tests: T-Y6, T-Y7, T-B15, T-M13, T-M14, T-G12, T-G13, T-X7. No commit: the folder is not a git repository yet | M0.1 |
| 2026-12-09 | — | Build documentation set written from the research plan; D3, D4, D7, D9, D10 settled; D11–D22 proposed | M0.1 |
