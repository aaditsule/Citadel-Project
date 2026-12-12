# CLAUDE.md

## 1. Project in one paragraph

Research software for one paper, *The Alpha Illusion*: it tests whether LLM-generated trading strategies overfit backtests on Indian market data, and whether DSR, PBO and a simple detector catch it. Two generators (parameter grid, LLM) emit one JSON strategy spec; one backtester runs every spec; every trial is logged; metrics, a detector, a figure pipeline, a REST service and a React dashboard read the trial log. It is not a trading system. Correctness and reproducibility matter more than speed or features.

## 2. Every session

**Start**

1. Read `docs/PROGRESS.md` for the current state and the next task.
2. Read that task's row in `docs/PLAN.md` and the documents it points to.
3. Check `docs/DECISIONS.md` for anything relevant.

**Work**

4. Do the task, tests first where a test ID is listed.

**End**

5. `make check` passes.
6. Update `docs/PROGRESS.md`: task status, date, notes, work-log entry, discoveries.
7. Commit with a message that names the task ID, e.g. `M4.3: position state machine and risk exits`.

## 3. Where to look

| Need | Document |
| --- | --- |
| Document map and glossary | `README.md` |
| Scope, requirements, non-goals | `docs/PRD.md` |
| What is decided; what is only proposed | `docs/DECISIONS.md` |
| Architecture, data model, algorithms | `docs/SDD.md` |
| Strategy JSON format, hashing, complexity | `docs/STRATEGY_SPEC.md` |
| Config keys, cost profiles, secrets | `docs/CONFIG.md` |
| Kite Connect auth, limits, fetcher | `docs/BROKER_Zerodha.md` |
| Python interfaces, REST endpoints, CLI | `docs/API.md` |
| Dashboard pages and components | `docs/UI.md` |
| Test IDs and acceptance gates | `docs/TESTING.md` |
| Tasks and dependency order | `docs/PLAN.md` |
| Holdout analysis plan | `docs/PREREGISTRATION.md` |

Read only what the task needs. Do not load every document up front.

## 4. Hard rules

These are never traded off against convenience.

1. **Holdout.** Never read `artifacts/data/holdout/`, never call `load_bars_with_holdout`, never run `alpha holdout run`, and never weaken the guard. Only the owner runs the holdout.
2. **No look-ahead.** Any signal at day *t* uses data up to the close of *t* and is filled at the open of *t+1*. New indicators need the truncation test.
3. **Log every trial.** Nothing is filtered before the trial log.
4. **Determinism.** Randomness only through seeds derived from the run's root seed. No global random state, no wall-clock values in results, no unordered iteration that affects output.
5. **No live external calls in tests.** No Zerodha or LLM calls from any test. Use recorded fixtures and `ReplayProvider`.
6. **No owner-only commands.** Do not run `alpha gen llm` without `--dry-run`, `alpha gen probe`, `alpha data login` or `alpha data fetch`. They cost money or need the owner's credentials and browser.
7. **No order placement.** The Zerodha adapter is data-only.
8. **Secrets.** Never read, print, log or commit `.env` or any secret, and never write secrets to artifacts.
9. **No invented numbers.** Expected values in tests come from hand calculation or a cited source. If a source paper is needed and not available, stop and ask for it.
10. **No silent decisions.** If something is not specified and the choice could affect results, stop and ask. If it is purely an implementation detail, choose, and note it in the work log.
11. **Do not fix a failing test by loosening or deleting it.**
12. **Real data stays out of the repo.** Only synthetic or hand-written fixtures are committed. `artifacts/` is never committed.

## 5. Stop and ask the user when

- The task is marked as an owner action in `docs/PLAN.md`.
- A choice not covered by `docs/DECISIONS.md` could change results.
- A proposed decision (D11–D22) proves unworkable.
- A source paper's worked example cannot be reproduced after careful checking.
- Kite or an LLM API behaves differently from `docs/BROKER_Zerodha.md` or `docs/CONFIG.md`.
- A change would alter the strategy spec after an LLM pool exists.
- Anything touches the holdout, the pre-registration or the cost assumptions.

## 6. Commands

```bash
make check                 # ruff, mypy, fast tests; run before every commit
make test-all              # full offline suite
uv run alpha --help        # CLI reference
uv run alpha serve         # REST service on 127.0.0.1:8000
cd web && npm run dev      # dashboard on localhost:5173
uv run pytest tests/path/test_x.py::test_name   # one test
```

## 7. Layout

```
src/alphaillusion/   config data synth spec backtest metrics generators runner detector figures api cli.py
tests/               fixtures are synthetic or hand-written only
web/                 React + TypeScript + Vite dashboard
configs/  prompts/  schemas/  docs/
artifacts/           git-ignored outputs; never commit
```

## 8. Code conventions

- Python 3.12, `uv`, `src/` layout, type hints everywhere, mypy clean on `src/`.
- pydantic models at boundaries (config, spec, API); NumPy arrays inside numerical code.
- `metrics/` and `backtest/` are pure functions: no file access, no logging of data, no hidden state.
- Each metric function's docstring cites its source and states its units (annualised or not).
- Public interfaces follow `docs/API.md`. Change the document in the same commit as the code.
- No new dependency without a note in the work log explaining why.
- Frontend: TypeScript strict mode; API types generated from OpenAPI, never hand-written; no statistics computed in the browser.

## 9. Documentation upkeep

When code and documents disagree, that is a bug in one of them. Fix it in the same commit and record it under "Discoveries and deviations" in `docs/PROGRESS.md`. Decisions are appended to `docs/DECISIONS.md`, never rewritten.
