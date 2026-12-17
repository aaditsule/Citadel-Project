# PLAN — Build Plan

Work is organised into milestones that follow the component dependencies. Each task is sized for one agent session, names its inputs, and ends in a checkable result. Status lives in `PROGRESS.md`, not here.

## 1. Dependency order

```
Stage 1   M0 Scaffold
          M1 Data layer        M2 Strategy spec        M3 Metrics
              \                    /    \                  |
Stage 2        M4 Backtester -----+      M5 Generators     |
                    \                    /                 |
Stage 3              M6 Experiment runner ----------------+
                    /         |
Stage 4   M7 Detector   M8 Figures
                    \         |
Stage 5              M11.1–M11.5 Pilot and draft results
                              |
Stage 6   M9 REST service -> M10 Dashboard      (off the critical path)
          M11.6–M11.8 Scale-up and robustness
          M12 Pre-registration and holdout run
```

- M1, M2 and M3 have no dependencies on each other and can proceed in parallel.
- **M5's LLM generator should start as soon as M2 is done**, before the backtester is finished. It is the riskiest and most novel part, and it needs only the spec.
- **M9 and M10 start only after M11.5** (decided 2026-12-12). They produce no paper output, so they wait until the pilot has shown draft results. They do not block M11.6–M11.8 or M12, and can run alongside them. Milestone numbers are unchanged so that task IDs stay stable.

## 2. Milestones and tasks

Requirement IDs refer to `PRD.md`; test IDs to `TESTING.md`.

### M0 — Scaffold

| Task | Description | Done when |
| --- | --- | --- |
| M0.1 | Create repo layout per `SDD.md` §2; `pyproject.toml` with `uv`; ruff, mypy, pytest configured; `Makefile` with `check` and `test-all` | `make check` passes on an empty package |
| M0.2 | Config system: pydantic models for every key in `CONFIG.md`, `extends` merging, unknown-key errors, resolved-config writer, `.env` loading | Loads all example configs; rejects a config with an unknown key and one with a dev era overlapping the holdout |
| M0.3 | CLI skeleton with all commands from `API.md` Part 3 as stubs | `alpha --help` lists every command |
| M0.4 | Logging with secret redaction; seed utilities; deterministic ID helper | Unit tests pass |
| M0.5 | Place `README.md` and `CLAUDE.md` at the repo root; copy all other documents to `docs/` | Present in repo |

### M1 — Data layer (FR-D1…D5, D7)

| Task | Description | Done when |
| --- | --- | --- |
| M1.1 | `DataSource` protocol, `Instrument` model, bar schema, Parquet store | T-D9 |
| M1.2 | Kite HTTP client: auth header, rate limiter, retries, error mapping | T-D3, T-D4, T-D12 |
| M1.3 | `alpha data login` with local callback listener | Manual: token stored, expiry set |
| M1.4 | Instrument resolution from the instrument master; Nifty 100 list file with source and date | T-D1; universe resolves to tokens |
| M1.5 | Windowed, journaled, resumable fetcher; raw responses stored | T-D2, T-D5 |
| M1.6 | Data checks and trading calendar | T-D6, T-D7 |
| M1.7 | Freeze: dev/holdout split, manifest, verify | T-D8, T-D11 |
| M1.8 | Holdout guard and token (`SDD.md` §11) | T-D10 |
| M1.9 | **Owner action:** live smoke test, then full daily fetch, checks, freeze | Manifest verified; checks pass or explained |
| M1.10 | **Owner action:** corporate-action spot-check; continuous-futures roll measurement | Both recorded; D11 confirmed or changed |
| M1.11 | Signal-free data builder, all three methods: shuffle, Gaussian, sign-flip (FR-D6, D28) | T-Y1…Y7 |
| M1.12 | Minute-bar fetch (can wait until robustness work) | Coverage recorded in manifest |

### M2 — Strategy spec (FR-S1)

| Task | Description | Done when |
| --- | --- | --- |
| M2.1 | Pydantic models and two-stage validation with reason codes | T-S1 |
| M2.2 | Canonical form and hash | T-S2, T-S3, T-S4 |
| M2.3 | Complexity measures; perturbation generator | T-S5, T-S8 |
| M2.4 | JSON Schema export; fixture specs for every indicator, operator and reason code | T-S7 |

### M3 — Metrics (FR-M1, M2)

| Task | Description | Done when |
| --- | --- | --- |
| M3.1 | Sharpe, moments, drawdown, turnover | T-M1 |
| M3.2 | Expected maximum Sharpe, bound, PSR, DSR. Obtain the worked example from the paper | T-M2, T-M3, T-M4, T-M12 |
| M3.3 | PBO by CSCV, vectorised; brute-force reference for tests | T-M5, T-M6, T-M7 |
| M3.4 | MinBTL | T-M8 |
| M3.5 | SPA with stationary bootstrap | T-M9 |
| M3.6 | N_eff, both methods | T-M10 |
| M3.7 | Best-of-N curve with the N cap; cluster bootstrap (D29) | T-M11, T-M13, T-M14 |

If the agent cannot access a source paper to obtain a worked example, it stops and asks the owner for the PDF. It does not substitute remembered numbers.

### M4 — Backtester (FR-B1…B3)

| Task | Description | Done when |
| --- | --- | --- |
| M4.1 | Indicators with reference tests | T-B5, T-B6 |
| M4.2 | Condition evaluation to boolean arrays, including lags and crosses | T-B3, T-B4 |
| M4.3 | Position state machine, risk exits, era handling, warm-up (with the limit of D47) | T-B11, T-B12, T-B13 |
| M4.4 | Cost model from component rates; all profiles | T-B8, T-B9 |
| M4.5 | Return calculation with next-open fills; exposure and excess Sharpe (D24); golden cases by hand | T-B1, T-B2, T-B14, T-B15 |
| M4.6 | `run_many` with indicator cache and multiprocessing | T-B10; performance target measured and recorded |
| M4.7 | vectorbt cross-check harness | T-B7 |
| M4.8 | Parameter-sensitivity computation | Unit test on a fixture spec |

### M5 — Generators (FR-S2…S5)

| Task | Description | Done when |
| --- | --- | --- |
| M5.1 | Grid generator for all families, with risk overlays (D23) | T-G1, T-S6 |
| M5.2 | Provider interface, `ReplayProvider`, call log | T-G3, T-G5 |
| M5.3 | Anthropic, OpenAI and Google adapters | T-G3, T-G8 |
| M5.4 | Planner, resume, budget guard, concurrency; uniform structured-output and training-cutoff validation (D31, D32) | T-G2, T-G6, T-G7, T-G12 |
| M5.5 | Response extraction and validation; no repair loop | T-G4, T-G10 |
| M5.6 | Prompt bank v1 (draft 20 novice prompts for owner review), their instrument-blind twins (D32), guardrail text, system prompt | T-G9, T-G13; **owner approves wording** (L3) |
| M5.7 | `alpha gen probe` | Reports, per model, whether temperature and structured output are honoured |
| M5.8 | **Owner action:** pin model versions (L1) and enter training cutoffs (L6); run a 20-per-cell smoke generation | Valid specs from all providers; validity rates recorded |
| M5.9 | Free-code generator and sandbox (robustness; can wait) | T-G11 |

### M6 — Experiment runner (FR-E1…E8)

| Task | Description | Done when |
| --- | --- | --- |
| M6.1 | Run registry, deterministic run IDs, `run.json`, trial-log and returns-matrix writers | T-R2, T-R5, T-R6 |
| M6.2 | Trial orchestration across instruments, datasets, eras, cost profiles; instruments left out of eras by D47 | T-R1, T-R3, T-R4 |
| M6.3 | Run-level metrics stage writing `metrics/*.parquet` | Metrics files present and deterministic |
| M6.4 | E1 and E2 experiment modules | T-R8 on fixtures |
| M6.5 | E3 module: equal-N subsampling, best-of-N against the formula at raw N and N_eff, N_eff ratio, PBO, DSR raw and N_eff, complexity (descriptive) | Outputs for Table 2 on fixtures |
| M6.6 | E4 module: per-cell breakdown including diversity measures (D26), paired plain vs guardrailed comparison | Outputs for Fig 4 on fixtures |
| M6.7 | Robustness module | Each variant runs on fixtures |
| M6.8 | Holdout command and ledger | T-R7 |

### M7 — Detector (FR-X1…X3)

| Task | Description | Done when |
| --- | --- | --- |
| M7.1 | Dataset builder: population, features, labels (D24, D26) | T-X6, T-X7 |
| M7.2 | Time and instrument splits with guard test | T-X1, T-X2, T-X3 |
| M7.3 | Models, scaling, training | T-X4, T-X5 |
| M7.4 | Evaluation: AUC with cluster-bootstrap interval, Brier, reliability, importance; three single-feature baselines (D30) | Evaluation files written |

### M8 — Figure pipeline (FR-O1)

| Task | Description | Done when |
| --- | --- | --- |
| M8.1 | Shared matplotlib style; data-CSV convention | T-F2 |
| M8.2 | Fig 1 and Fig 2, Table 1 | Built from fixture runs |
| M8.3 | Fig 3 and Table 2 | Built from fixture runs |
| M8.4 | Fig 4 | Built from fixture runs |
| M8.5 | Table 3 and Fig 5 | Built from fixture detector |
| M8.6 | `alpha figures build` and `alpha repro` | T-F1, T-F3, T-F4 |

### M9 — REST service (FR-O3)

Starts after M11.5 (§1). Not on the critical path.

| Task | Description | Done when |
| --- | --- | --- |
| M9.1 | App skeleton, error envelope, pagination helpers, DuckDB access | T-A6, T-A7 |
| M9.2 | System, data and pool endpoints | T-A1 (subset), T-A3 |
| M9.3 | Run, trial and metric endpoints | T-A1, T-A2, T-A4 |
| M9.4 | Detector, figure, holdout endpoints | T-A1 complete |
| M9.5 | `POST /runs` with subprocess execution and progress | T-A5 |
| M9.6 | Miniature fixture artifacts tree | Used by API and UI tests |

### M10 — Dashboard (FR-O4)

Starts after M11.5 and M9 (§1). Not on the critical path.

| Task | Description | Done when |
| --- | --- | --- |
| M10.1 | Vite scaffold, routing, layout, theme, API client with generated types | T-U6 |
| M10.2 | Shared components (`UI.md` §5) | T-U1 for components |
| M10.3 | Overview, Data, Instrument pages | T-U1 |
| M10.4 | Pools, Pool detail, Strategy pages | T-U1 |
| M10.5 | Runs, Run detail, Trial pages; start-run dialog | T-U2, T-U4, T-U7 |
| M10.6 | Experiment views E1–E5 | T-U1 |
| M10.7 | Figures, Holdout, Decisions pages | T-U5 |
| M10.8 | End-to-end flows | T-U3, T-U4, T-U5 |

### M11 — Pilot and scale-up

| Task | Description | Done when |
| --- | --- | --- |
| M11.1 | **Owner action:** LLM pilot at 500 per cell, plus the instrument-blind sub-pool at 500 per model (D32) | Pools stored; cost and validity rates recorded |
| M11.2 | Build grid pool matched in size to the pilot's valid strategies | Pools ready for E3 |
| M11.3 | Run E1 on signal-free data with both pools | Fig 1 draft; RQ1 sanity check holds; N_eff of both pools recorded so the owner can settle L5 |
| M11.4 | Run E2–E4 on development eras | Draft figures and tables |
| M11.5 | Train detector on development eras | Draft Table 3 and Fig 5 (validation era only) |
| M11.6 | **Owner decision:** scale-up size per cell (L2) | Recorded in `DECISIONS.md` |
| M11.7 | Scale-up generation and re-run | Final development results |
| M11.8 | Robustness set R, including minute bars, free-code subset, sign-flip data and the named-versus-blind prompt comparison | Appendix outputs |

Start drafting the paper's introduction and RQ1 section as soon as M11.3 produces Fig 1.

### M12 — Pre-registration and holdout

| Task | Description | Done when |
| --- | --- | --- |
| M12.1 | **Owner action:** complete `PREREGISTRATION.md`; commit with a dated tag | Marked final; committed |
| M12.2 | Full dry run of the holdout command on fixtures | Passes |
| M12.3 | **Owner action:** `alpha holdout run` | Ledger written; final run stored |
| M12.4 | `alpha repro`; build final figures and tables | All outputs rebuilt from stored artifacts |
| M12.5 | Publish prompts, manifest and archived LLM outputs alongside the paper | Replication package assembled |

## 3. Critical path

M0 → M2 → M5 (LLM generator on signal-free data) and M0 → M1 → M4 → M6 → M11 → M12. M9 and M10 are not on it.

The earliest scientific result is Fig 1 (M11.3), which needs M1.11, M2, M3, M4, M5.1 and M6.4 but **not** real market data or the detector. Aim for it first.

## 4. Owner actions

Tasks the agent cannot do alone because they need credentials, money, a browser login or a research judgement:

M1.3, M1.9, M1.10, M5.6 (approval), M5.8, M11.1, M11.6, M12.1, M12.3, plus confirming the proposed decisions D11–D22 and settling L5 after M11.3.

## 5. Working method for the agent

1. Pick the first unblocked task in `PROGRESS.md`.
2. Read the documents the task references.
3. Write tests first where a test ID is listed.
4. Implement; run `make check`.
5. Update `PROGRESS.md`: status, date, one-line note, anything discovered.
6. If a decision is needed that is not in `DECISIONS.md`, stop and ask; do not decide silently.
