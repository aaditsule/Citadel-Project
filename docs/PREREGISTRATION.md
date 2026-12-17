# PREREGISTRATION — Analysis Plan (Template)

Status: **DRAFT — not final** · Finalised on: ______ · Git tag: ______

The research plan requires a dated analysis plan in the repo, written before the holdout is touched. `alpha holdout run` refuses to run until the status line above reads `FINAL` and this file is committed. Fill it in after development results (eras E-A to E-C) are stable and before any holdout evaluation.

Everything below is fixed once this is final. Deviations are reported in the paper as deviations.

## 1. Hypotheses

| ID | Hypothesis | Test | Supports the claim if |
| --- | --- | --- | --- |
| H1 | On signal-free data, best-of-N IS Sharpe rises with N while the winner's OOS Sharpe stays near zero | Best-of-N curves vs expected maximum | ______ |
| H2 | On Indian data in the holdout era, best-of-N winners' OOS Sharpe is far below their IS Sharpe | Median IS–OOS gap, in raw and excess-return terms (D24), with cluster-bootstrap interval on the stock cross-section; index values as points (D29) | ______ |
| H3a | In each pool, best-of-N IS Sharpe on signal-free data follows the expected-maximum formula at N_eff, not at raw N | Observed median versus formula at N_eff and at raw N | ______ |
| H3b | At equal raw N, the LLM pool has lower N_eff than the grid pool | N_eff ratio | ______ |
| H4 | The guardrailed prompt changes pool diversity (N_eff per raw N, duplicate rate, dispersion of trial Sharpes) and reduces the IS–OOS gap relative to the plain prompt | Paired comparison by prompt | ______ |
| H5 | The detector's AUC on the holdout era exceeds that of the best of three single-feature baselines: DSR, IS Sharpe, IS trade count | AUC difference with cluster-bootstrap interval | ______ |

State each "supports the claim if" as a numeric criterion before finalising. H3b's direction may be revisited after the signal-free pilot and before this file is final (D25, L5). Complexity measures are reported descriptively and are not a hypothesis (D26).

## 2. Fixed definitions

| Item | Value |
| --- | --- |
| Holdout era | E-H: IS ______ to ______, OOS ______ to ______ |
| Instruments in headline results | ______ |
| Primary failure label | `oos_excess_sharpe <= 0` (D24) |
| Robustness failure labels | `oos_sharpe <= 0`; `oos_sharpe < 0.5 * is_sharpe` |
| Selection of winners | Highest raw IS Sharpe among eligible trials |
| Primary cost profile | `realistic` |
| Winner eligibility | `is_trades >= ______` |
| Detector population | Top ______% by IS Sharpe per (pool, instrument, era) |
| Detector features | ______ (complexity measures excluded from the primary set, D26) |
| Detector model | ______ with hyperparameters ______, chosen on era E-C |
| Detector baselines | DSR only; IS Sharpe only; IS trade count only (D30) |
| N values reported | ______ (none above one tenth of pool size, D29) |
| Interval method | Cluster bootstrap by (instrument, era); synthetic path on signal-free data (D29) |
| Signal-free methods | Primary `shuffle`; also `gaussian`, `sign_flip` (D28); `shuffle` draws days with replacement (D49) |
| PBO blocks | ______ |
| N_eff method (primary) | ______ |
| Multiple-comparison handling across H1–H5 | ______ |

## 3. Frozen inputs

| Input | Identifier |
| --- | --- |
| Data manifest hash | ______ |
| LLM pool ID(s) | ______ |
| Instrument-blind LLM pool ID (D32) | ______ |
| Stated training cutoff of each pinned model | ______ |
| Grid pool ID | ______ |
| Pinned models | ______ |
| Prompt bank version | ______ |
| Strategy spec version | ______ |
| Config hash of `holdout_final.yaml` (resolved) | ______ |
| Git commit of the code | ______ |

## 4. What will be reported regardless of outcome

- All five hypotheses, including any that fail.
- Results with costs on and off.
- Results with and without the eligibility filter.
- Validity rates and invalid-reason mix per model.
- Spread across models, temperatures and seeds.

## 5. Planned robustness analyses

List each analysis and note that these are secondary. Already fixed by decision: the two robustness failure labels (D24); the detector with complexity features added (D26); best-of-N on `sign_flip` data (D28); named versus instrument-blind prompt pools (D32). Others: ______

## 6. Known limitations at the time of registration

Survivorship bias in the stock universe; LLM knowledge may cover part of the sample, including the holdout window; closed models cannot be re-queried once retired; blind generation only, no iterative refinement (D27); index-level results rest on two correlated instruments (D29); ______

## 7. Pre-holdout checklist

- [ ] All component gates in `TESTING.md` §4 passed, except REST service and Dashboard, which do not gate the holdout run (`PLAN.md` §1)
- [ ] `alpha data verify` clean
- [ ] Development results reviewed; no further changes to code affecting results are planned
- [ ] Sections 1–3 complete, with no blanks
- [ ] Holdout dry run on fixtures passed
- [ ] Working tree clean; this file committed and tagged
- [ ] Status line changed to `FINAL`

## 8. Deviations (filled in after the holdout run, if any)

| Date | Deviation | Reason |
| --- | --- | --- |
| | | |
