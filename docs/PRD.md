# PRD — Product Requirements


## 1. Purpose

Build the research software that produces every figure and table in one paper:

> *The Alpha Illusion: LLM-Assisted Strategy Search and Backtest Overfitting in Indian Equity Markets.*

**Main claim to test.** When an LLM generates trading strategies from plain-English prompts, the best in-sample results are a statistical mirage, and the illusion grows with the number of strategies generated. DSR and PBO detect it.

**Supporting claim.** A simple, interpretable model on cheap in-sample features flags which "winning" strategies will fail out of sample.

**Scope of the claim (D27).** The paper studies LLMs as blind strategy generators: the model never sees prices or backtest results and does not revise its output. Iterative refinement is not studied, and the paper says so as a limitation.

The product is a reproducible experiment pipeline plus a dashboard to inspect it. It is not a trading system.

## 2. Users

| User | Needs |
| --- | --- |
| Researcher (owner) | Run experiments, inspect trials, trust the numbers, rebuild all paper outputs with one command |
| AI coding agent | Unambiguous specs, task-sized work, automated acceptance checks |
| Reviewer / replicator | Published prompts, pinned model versions, data hash manifest, deterministic re-runs |

## 3. Research questions and required outputs

| RQ | Question | Output |
| --- | --- | --- |
| RQ1 | How does best in-sample Sharpe inflate with the number of strategies searched, on signal-free and Indian data? | Fig 1, Fig 2, Table 1 |
| RQ2 (headline) | At equal N, is best-of-N inflation smaller in the LLM pool than in a brute-force grid pool, and does N_eff explain the difference? (D25) | Fig 3, Table 2 |
| RQ3 | How do model, prompt style and temperature affect pool diversity and overfitting; does a guardrailed prompt reduce the IS–OOS gap? (D26) | Fig 4 |
| RQ4 | Can a simple model on in-sample features flag failures and beat single-feature baselines: DSR, IS Sharpe, trade count? (D30) | Table 3, Fig 5 |
| R | Robustness: cost levels, minute bars, other LLMs, other split dates, alternative labels, sign-flip data, instrument-blind prompts, free-code subset | Appendix |

## 4. Functional requirements

IDs are referenced from `PLAN.md` and `TESTING.md`.

### Data

- **FR-D1** Fetch daily bars for Nifty 50, Bank Nifty, current Nifty 100 constituents and continuous index futures through a `DataSource` interface; Zerodha Kite Connect is the first adapter.
- **FR-D2** Fetch once, cache as Parquet, write a SHA-256 manifest. Re-fetching must be an explicit, logged action.
- **FR-D3** Run data checks: missing days, duplicate bars, zero-volume bars, OHLC consistency.
- **FR-D4** Support a manual corporate-action spot-check on 5–10 known splits and bonuses, with results recorded.
- **FR-D5** Freeze the most recent 24 months as holdout, physically separated and guarded.
- **FR-D6** Generate signal-free datasets matched to each real instrument.
- **FR-D7** Fetch minute bars for the robustness section only.

### Strategies

- **FR-S1** One JSON strategy spec, validated by one schema, emitted by both generators.
- **FR-S2** Grid generator: parameter grids over standard strategy families.
- **FR-S3** LLM generator: a bank of novice-style prompts sent to each pinned model at several temperatures; every response logged verbatim.
- **FR-S4** Two prompt styles: plain and guardrailed (told about multiple testing).
- **FR-S5** Free-Python-code generation for a small robustness subset, executed in a sandbox.

### Backtesting and metrics

- **FR-B1** One vectorised backtester for all strategies, with identical costs, fills and splits.
- **FR-B2** Indian transaction costs, switchable on and off, at several levels.
- **FR-B3** No look-ahead: signals at close of day *t* are filled no earlier than the open of *t+1*.
- **FR-M1** Sharpe, DSR, PBO (CSCV), MinBTL, SPA, N_eff, best-of-N curves.
- **FR-M2** Metrics reproduce worked examples from their source papers.

### Experiments

- **FR-E1…E5, FR-ER** Experiments E1–E5 and robustness set R as defined in `SDD.md` §8.
- **FR-E6** Every trial is logged with: IS Sharpe, OOS Sharpe, number of parameters, trade count, model, prompt, temperature, and the fields in `SDD.md` §5.
- **FR-E7** Same config and seed give identical results.
- **FR-E8** The holdout is evaluated by a single run, after a dated pre-registration document is committed.

### Detector

- **FR-X1** Train an interpretable classifier on in-sample features to predict OOS failure.
- **FR-X2** Split by time and by instrument only; never randomly.
- **FR-X3** Compare with three single-feature baselines (DSR, IS Sharpe, IS trade count; D30): AUC, calibration, feature importance.

### Outputs and interfaces

- **FR-O1** One command rebuilds every paper figure and table from the trial logs.
- **FR-O2** CLI for every pipeline step.
- **FR-O3** Local REST service exposing data, pools, runs, trials, metrics and figures.
- **FR-O4** React dashboard for inspection (`UI.md`). The dashboard is never the source of a paper figure.

## 5. Non-functional requirements

| ID | Requirement |
| --- | --- |
| NFR-1 Reproducibility | Deterministic runs; resolved config, git commit, data manifest hash and seeds stored with every run |
| NFR-2 Auditability | Every LLM call stored: provider, exact model version, prompt, parameters, raw response, timestamp |
| NFR-3 Holdout integrity | Holdout unreadable by code paths other than the final run; use recorded in a ledger |
| NFR-4 Performance | 10,000 daily-bar trials on one instrument in under 10 minutes on a laptop (target, not a gate) |
| NFR-5 Cost control | LLM spend capped by config; generation resumable without re-paying for completed calls |
| NFR-6 Portability | Runs locally on macOS and Linux; no cloud dependency except the LLM and broker APIs |
| NFR-7 Security | Secrets only in `.env`; never in configs, logs, artifacts or the repo |
| NFR-8 Replaceable data vendor | Swapping Zerodha for another source requires only a new adapter |

## 6. Out of scope

- Live or paper trading, order placement, portfolio management.
- F&O options (no expired-contract history).
- Iterative AI refinement loops: the LLM generates strategies; it does not see backtest results and revise. The paper states this as a limitation of its claim (D27).
- Simulated user search policies and a user study (possible later version).
- Open-weight models (D1).
- Multi-user access, authentication, cloud deployment.

## 7. Success criteria

1. `alpha repro` rebuilds Fig 1–5 and Tables 1–3 from frozen artifacts with no manual steps.
2. All acceptance gates in `TESTING.md` pass.
3. Every validity check in §8 is demonstrably implemented.
4. A replicator with the repo, the data manifest and the archived LLM outputs can reproduce all results without calling an LLM.

## 8. Validity checks built into the product

| Check | Where enforced |
| --- | --- |
| Several LLMs, seeds and temperatures; spread reported | LLM sampling design, `CONFIG.md` |
| Pin and log everything; publish prompts | LLM call log, prompt bank in repo |
| Training-data leakage control | Same pools backtested on signal-free data; instrument-blind prompt sub-pool (D32) |
| Dependence-aware uncertainty | Cluster bootstrap by (instrument, era); best-of-N capped at a tenth of pool size (D29) |
| Failure label fixed in advance | `PREREGISTRATION.md`, config |
| Costs on and off | Cost profiles |
| No random splits | Detector split code and tests |
| Log every trial | Trial log is written before any selection |
| Pre-registered analysis plan | Holdout guard refuses to run without it |
| Holdout used once | Holdout ledger |

## 9. Risks

| Risk | Impact | Mitigation |
| --- | --- | --- |
| LLMs produce few valid specs | Small pools, biased sample | Build the LLM generator early on signal-free data; report validity rate as a result |
| A pinned model is retired mid-project | Cannot extend a pool | Archive all outputs; generation and backtesting are decoupled |
| A model ignores or rejects the temperature setting | A design factor collapses | Probe each model at pilot; record and report |
| Survivorship bias in stock universe | Inflated stock results | Index-level headline; stated limitation (D4) |
| Corporate-action adjustment wrong | Spurious returns | Manual spot-check (FR-D4) |
| Continuous futures show roll jumps | Spurious returns | See D11 in `DECISIONS.md` |
| LLM knowledge covers the OOS window, probably including most of the holdout | Leakage looks like skill | Signal-free control; instrument-blind prompt sub-pool; training cutoffs recorded (D32) |
| Raw OOS Sharpe reflects market direction, not strategy skill | Failure label is mostly noise | Primary label uses excess return over exposure-matched buy-and-hold (D24) |
| Dense grid has low N_eff | Grid-versus-LLM comparison depends on grid design | N_eff reported for both pools; grid design fixed in advance (D23) |
