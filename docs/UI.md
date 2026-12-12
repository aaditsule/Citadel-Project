# UI — Research Dashboard

## 1. Purpose

A local React dashboard for inspecting the project: data quality, generated strategies, trials, overfitting metrics, the detector and the paper figures. It exists so the researcher can see what the pipeline did and catch mistakes early.

Boundaries:

- It reads from the REST service (`API.md` Part 2). It holds no business logic and computes no statistics; every number shown comes from the API.
- It is not the source of any paper figure. Paper figures come from `alpha figures build`. The dashboard shows interactive versions and the built files side by side.
- It cannot start LLM generation or the holdout run (D20).

## 2. Stack

| Concern | Choice |
| --- | --- |
| Framework | React + TypeScript, built with Vite |
| Routing | React Router |
| Server state | TanStack Query |
| Tables | TanStack Table, server-side pagination, sorting and filtering |
| Charts | Apache ECharts (canvas rendering copes with tens of thousands of points) |
| Styling | Tailwind CSS with a small set of shared components |
| API types | Generated from the service's OpenAPI document |
| Tests | Vitest + React Testing Library; Playwright for end-to-end |

Use the latest stable versions at scaffold time and pin them in the lockfile. Location: `web/`. Dev server on port 5173; API base from `VITE_API_BASE`.

## 3. Layout

- **Left sidebar:** navigation (section 4).
- **Top bar:** page title; global context selectors where the page uses them (instrument, dataset, era, cost profile); a status strip showing data manifest state (verified or not), holdout state (locked or used) and API connectivity.
- **Main area:** page content. Desktop-first, minimum width 1280 px. No mobile layout.
- Light and dark themes following the system setting.

Global context selections live in the URL query string, so any view can be bookmarked and shared.

## 4. Pages

| Route | Page | Purpose |
| --- | --- | --- |
| `/` | Overview | Project state at a glance |
| `/data` | Data | Manifest, checks, instruments |
| `/data/:symbol` | Instrument | Bars and check results for one instrument |
| `/pools` | Pools | Generated strategy pools |
| `/pools/:poolId` | Pool detail | Validity, complexity, strategy browser |
| `/pools/:poolId/strategies/:itemId` | Strategy | Spec, prompt, raw LLM output |
| `/runs` | Runs | Run list; start a development run |
| `/runs/:runId` | Run detail | Config, progress, trial log |
| `/runs/:runId/trials/:trialId` | Trial | Equity curve and statistics |
| `/experiments/e1` … `/e5` | Experiment views | Interactive versions of Fig 1–5 |
| `/figures` | Paper figures | Built figures and tables |
| `/holdout` | Holdout | Guard status and ledger |
| `/decisions` | Decisions | Decision log summary |

### 4.1 Overview

- Stat tiles: instruments, pools, valid strategies, runs, trials.
- Pipeline status: the eight components from `PLAN.md` with done / in progress / not started, read from `/summary`.
- Latest runs (five rows) with status.
- Warnings panel: unverified manifest, failed data checks, runs from a dirty git tree, model-version mismatches.

### 4.2 Data

- Manifest card: hash, freeze date, fetch time, verification state.
- Check summary: one row per check with pass and fail counts; clicking a row filters the instrument table.
- Instrument table: symbol, kind, first bar, last bar, bar count, failed checks.

**Instrument page:** candlestick chart with volume (development dates only; the holdout range is drawn as a shaded, empty band labelled "holdout — locked"); list of check failures with dates; toggle to overlay a signal-free path for comparison.

### 4.3 Pools

- Pool table: ID, generator, total items, valid items, validity rate, created.

**Pool detail:**

- Cell matrix for LLM pools: rows = model, columns = temperature, split by prompt style; each cell shows count and validity rate.
- Invalid-reason bar chart, grouped by model.
- Complexity histograms (`n_params`, `n_indicators`, `n_conditions`) with a group-by selector (model, prompt style, temperature).
- Duplicate rate: share of items whose `spec_hash` occurs more than once.
- Strategy table with filters; row click opens the strategy page.

**Strategy page:** three panels.

1. Readable rendering of the spec: indicators list, then entry and exit conditions as indented logic.
2. Raw spec JSON with copy button.
3. For LLM items: the prompt, the model and settings, and the verbatim response. For invalid items: the reason codes.

Below: a table of every trial of this `spec_hash` across runs.

### 4.4 Runs

- Run table: ID, experiment, status, started, duration, trials, git commit, dirty flag.
- "Start run" button opens a dialog listing configs under `configs/experiments/` that the API allows. `holdout_final.yaml` is listed but disabled, with the explanation "CLI only".

**Run detail:**

- Header: status, progress bar while running (poll every 2 s), resolved config in a collapsible viewer.
- IS vs OOS scatter: x = IS Sharpe, y = OOS Sharpe, colour by a chosen group; the diagonal and zero lines drawn. Uses the down-sampled `/scatter` endpoint.
- Trial table: all trial-log columns, selectable; server-side filters; CSV export of the current filter.

**Trial page:**

- Equity curve with the IS/OOS boundary marked and OOS shaded; position strip underneath.
- Statistics table, IS next to OOS, including exposure and excess Sharpe.
- Spec summary with a link to the strategy page.
- For era E-H before the holdout run: OOS panels show "locked".

### 4.5 Experiment views

Each view has a run selector (defaults to the latest completed run of that experiment) and the global context selectors.

| View | Main chart | Supporting elements |
| --- | --- | --- |
| E1 Signal-free | Best-of-N: median IS and OOS Sharpe vs N on a log x-axis with 5–95% bands; theoretical expected maximum and √(2·ln N) bound as lines | Toggle shuffle / Gaussian / sign-flip data; toggle grid / LLM pool |
| E2 Indian data | Same chart for a chosen instrument; small-multiples grid across instruments | Table 1 preview |
| E3 Grid vs LLM | Two best-of-N curves at equal N, grid and LLM, IS and OOS | Tiles: PBO, DSR (raw N), DSR (N_eff), N, N_eff for each generator; complexity histograms side by side; eigenvalue spectrum |
| E4 Model, prompt, temperature | IS–OOS gap by cell as a heat map; plain vs guardrailed paired dot plot per prompt | Validity rate and median `n_params` per cell |
| E5 Detector | ROC curves: detector vs the three single-feature baselines (DSR, IS Sharpe, trade count); reliability diagram | Coefficient bar chart; AUC with interval; split selector (time / instrument) |

### 4.6 Paper figures

Gallery of built figures and tables with build time, source run IDs and a staleness flag when a source run is newer than the figure. Each item opens the PNG, a download link for the PDF or LaTeX, and the plotted data as a table.

### 4.7 Holdout

- Large status: **Locked** or **Used on <date>**.
- Checklist: pre-registration committed; working tree clean; ledger absent.
- After use: ledger contents (timestamp, git commit, pre-registration hash, run ID) and a link to the final run.
- No buttons. The page states the CLI command.

### 4.8 Decisions

Rendered summary table from `DECISIONS.md` with status badges (decided, proposed) so open confirmations stay visible.

## 5. Shared components

| Component | Notes |
| --- | --- |
| `DataTable` | Server-side pagination, sort, filter; column chooser; CSV export |
| `ContextBar` | Instrument, dataset, era, cost profile; synced to the URL |
| `StatTile` | Label, value, optional sub-label; never colour alone to signal state |
| `BestOfNChart` | Shared by E1–E3 |
| `EquityChart` | IS/OOS boundary, position strip |
| `SpecView` | Readable spec rendering |
| `JsonViewer` | Collapsible, copyable |
| `StatusBadge` | Run and check states with text and icon |
| `EmptyState`, `ErrorState`, `LockedState` | Standard states for every data view |

## 6. Chart conventions

- IS and OOS always use the same two colours and line styles everywhere: IS solid, OOS dashed.
- Grid and LLM always use the same two colours everywhere.
- Colours come from one palette file and are distinguishable for colour-blind viewers; series are also distinguished by line style or marker.
- Axes are labelled with units ("Annualised Sharpe"). Log axes say so.
- Every chart has a "show data" toggle that reveals the plotted values as a table.
- Numbers: Sharpe to 2 decimals, probabilities to 2 decimals, counts with thousands separators.

## 7. States and errors

- Every view handles loading (skeleton), empty ("No runs yet — start one with `alpha run …`"), error (message from the API's error body, with retry) and locked.
- If the API is unreachable, a banner shows the `alpha serve` command.
- Long tables never load all rows; exports are requested from the server.

## 8. Accessibility

Keyboard-reachable navigation, tables and dialogs; visible focus; text contrast at WCAG AA; charts have a text summary and the data-table alternative from section 6.

## 9. Out of scope

Authentication, multi-user features, editing configs or specs in the browser, deleting artifacts, mobile layout, real-time streaming beyond polling.

## 10. Acceptance

- All pages render against a fixture API with realistic volumes (50,000 trials) without freezing.
- Playwright flows pass: browse data → pool → strategy → trial; start a development run and watch it complete; attempt to view holdout OOS before the run and see the locked state.
- TypeScript types are generated from OpenAPI and the build fails on drift.
