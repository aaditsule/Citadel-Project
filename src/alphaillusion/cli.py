"""The ``alpha`` command line (docs/API.md Part 3).

Every command exists so that ``alpha --help`` is the full reference. A command whose
component is not built yet reports the task that will implement it and exits non-zero.
"""

from __future__ import annotations

from pathlib import Path
from typing import Annotated, NoReturn

import typer

BASE_CONFIG = Path("configs/base.yaml")
GRID_CONFIG = Path("configs/grid.yaml")

ConfigOption = Annotated[
    Path | None, typer.Option("--config", help="Config file; defaults to the command's own.")
]


def _group(help_text: str) -> typer.Typer:
    return typer.Typer(help=help_text, no_args_is_help=True)


app = typer.Typer(
    help="Research pipeline for the paper 'The Alpha Illusion'. Not a trading system.",
    no_args_is_help=True,
)
data_app = _group("Fetch, check and freeze market data.")
synth_app = _group("Signal-free synthetic data.")
spec_app = _group("Strategy spec tools.")
gen_app = _group("Build strategy pools.")
detector_app = _group("Train and evaluate the overfitting detector.")
holdout_app = _group("Holdout guard and the single final run.")
figures_app = _group("Paper figures and tables.")

app.add_typer(data_app, name="data")
app.add_typer(synth_app, name="synth")
app.add_typer(spec_app, name="spec")
app.add_typer(gen_app, name="gen")
app.add_typer(detector_app, name="detector")
app.add_typer(holdout_app, name="holdout")
app.add_typer(figures_app, name="figures")


def _not_implemented(task: str) -> NoReturn:
    typer.echo(f"Not implemented yet: planned for task {task} (docs/PLAN.md).", err=True)
    raise typer.Exit(code=1)


# --------------------------------------------------------------------------- data


@data_app.command("login")
def data_login(config: ConfigOption = None) -> None:
    """Kite browser login; stores the day's access token. Owner only."""
    from alphaillusion.config import ConfigError, load_config, load_env
    from alphaillusion.data.kite import KiteError
    from alphaillusion.data.kite_login import login

    try:
        kite = load_config(config if config is not None else BASE_CONFIG).kite
        session = login(kite, load_env(), say=typer.echo)
    except (ConfigError, KiteError) as exc:
        typer.echo(f"Login failed: {exc}", err=True)
        raise typer.Exit(code=1) from exc
    typer.echo(f"Logged in. The session ends at {session.expires_at:%Y-%m-%d %H:%M} IST.")


@data_app.command("fetch")
def data_fetch(
    interval: Annotated[str, typer.Option(help="day or minute.")] = "day",
    refetch: Annotated[bool, typer.Option("--refetch", help="Fetch again what is stored.")] = False,
    config: ConfigOption = None,
) -> None:
    """Fetch bars; resumable. Owner only."""
    from alphaillusion.config import ConfigError, load_config, load_env
    from alphaillusion.data.kite import KiteClient, KiteError
    from alphaillusion.data.kite_fetch import KiteFetcher
    from alphaillusion.data.kite_login import load_session
    from alphaillusion.data.universe import StockListError
    from alphaillusion.log import setup_logging

    if interval not in ("day", "minute"):
        raise typer.BadParameter("use day or minute", param_hint="--interval")
    try:
        settings = load_config(config if config is not None else BASE_CONFIG)
        env = load_env()
        if env.kite_api_key is None:
            raise ConfigError("KITE_API_KEY is not set in .env")
        session = load_session(env.artifacts_dir)
        setup_logging([*env.secret_values(), session.access_token.get_secret_value()])
        with KiteClient(settings.kite, api_key=env.kite_api_key, session=session) as client:
            fetcher = KiteFetcher(
                client, settings.data, settings.kite, env.artifacts_dir / "data", say=typer.echo
            )
            report = fetcher.run("day" if interval == "day" else "minute", refetch=refetch)
    except (ConfigError, KiteError, StockListError) as exc:
        typer.echo(f"Fetch stopped: {exc}", err=True)
        typer.echo(
            "What is stored is kept; the same command without --refetch continues.", err=True
        )
        raise typer.Exit(code=1) from exc
    typer.echo(
        f"Done: {report.instruments} instruments, {report.bars:,} bars, "
        f"{report.requests_stored} responses stored by this run."
    )
    if report.without_bars:
        typer.echo(f"No bars at all for: {', '.join(report.without_bars)}")


@data_app.command("check")
def data_check(config: ConfigOption = None) -> None:
    """Run data checks."""
    from alphaillusion.config import ConfigError, load_config, load_env
    from alphaillusion.data.calendar import CalendarError
    from alphaillusion.data.checks import describe, run_checks, write_report
    from alphaillusion.data.kite import KiteError
    from alphaillusion.data.universe import StockListError

    try:
        settings = load_config(config if config is not None else BASE_CONFIG)
        data_dir = load_env().artifacts_dir / "data"
        report = run_checks(settings.data, data_dir, settings.splits.holdout_start)
    except (ConfigError, CalendarError, KiteError, StockListError) as exc:
        typer.echo(f"Checks could not run: {exc}", err=True)
        raise typer.Exit(code=1) from exc
    path = write_report(report, data_dir)
    for line in describe(report):
        typer.echo(line)
    typer.echo(f"Details: {path}")
    if not report.passed:
        raise typer.Exit(code=1)


@data_app.command("freeze")
def data_freeze(
    accept_failed_checks: Annotated[
        bool,
        typer.Option(
            "--accept-failed-checks", help="Freeze although a data check fails; explain each."
        ),
    ] = False,
    config: ConfigOption = None,
) -> None:
    """Split dev/holdout, write hash manifest."""
    from alphaillusion.config import ConfigError, load_config
    from alphaillusion.data import store
    from alphaillusion.data.calendar import CalendarError
    from alphaillusion.data.checks import write_report
    from alphaillusion.data.freeze import FreezeError, freeze_data
    from alphaillusion.data.kite import KiteError
    from alphaillusion.data.manifest import ManifestError, manifest_hash
    from alphaillusion.data.universe import StockListError

    try:
        settings = load_config(config if config is not None else BASE_CONFIG)
        target = store.default_store()
        if settings.splits.holdout_start != target.holdout_start:
            raise FreezeError(f"splits.holdout_start must be the one of {BASE_CONFIG}")
        manifest, report = freeze_data(
            settings.data, target, accept_failed_checks=accept_failed_checks
        )
    except (
        ConfigError,
        CalendarError,
        FreezeError,
        KiteError,
        ManifestError,
        StockListError,
    ) as exc:
        typer.echo(f"Not frozen: {exc}", err=True)
        raise typer.Exit(code=1) from exc
    data_dir = target.artifacts_dir / "data"
    write_report(report, data_dir)
    dev = sum(i.dev_bars for i in manifest.instruments)
    holdout = sum(i.holdout_bars for i in manifest.instruments)
    typer.echo(
        f"Frozen: {len(manifest.instruments)} instruments, {dev:,} development bars, "
        f"{holdout:,} holdout bars from {manifest.holdout_start}."
    )
    if not manifest.checks_passed:
        typer.echo("Some data checks fail; the manifest says so.")
    if manifest.history:
        typer.echo(f"This replaces an earlier freeze ({len(manifest.history)} in the history).")
    typer.echo(f"Manifest SHA-256: {manifest_hash(data_dir)}")


@data_app.command("verify")
def data_verify() -> None:
    """Recompute and compare hashes; the holdout boundary is that of configs/base.yaml."""
    from alphaillusion.config import ConfigError
    from alphaillusion.data import store
    from alphaillusion.data.manifest import (
        ManifestError,
        load_manifest,
        manifest_hash,
        verify_manifest,
    )

    try:
        target = store.default_store()
        data_dir = target.artifacts_dir / "data"
        mismatches = verify_manifest(data_dir, target.holdout_start)
        count = len(load_manifest(data_dir).files)
        digest = manifest_hash(data_dir)
    except (ConfigError, ManifestError) as exc:
        typer.echo(f"Not verified: {exc}", err=True)
        raise typer.Exit(code=1) from exc
    for mismatch in mismatches:
        typer.echo(f"{mismatch.problem}: {mismatch.path}")
    if mismatches:
        typer.echo(f"Not verified: {len(mismatches)} problems.")
        raise typer.Exit(code=1)
    typer.echo(f"Verified: {count} files. Manifest SHA-256: {digest}")


# -------------------------------------------------------------------------- synth


@synth_app.command("build")
def synth_build(config: ConfigOption = None) -> None:
    """Build signal-free datasets."""
    from alphaillusion.config import ConfigError, load_config
    from alphaillusion.synth import build_synth

    try:
        settings = load_config(config if config is not None else BASE_CONFIG)
        synth = settings.synth
        broken = sorted(set(synth.instruments) & set(settings.data.price_breaks))
        if broken:
            raise ConfigError(f"prices with unadjusted breaks (D47): {', '.join(broken)}")
        for method in synth.methods:
            for symbol in synth.instruments:
                synth_id = build_synth(method, symbol, synth.n_paths, synth.seed)
                typer.echo(f"{synth_id}  {method}, {symbol}, {synth.n_paths} paths")
    except (ConfigError, OSError, ValueError) as exc:
        typer.echo(f"Not built: {exc}", err=True)
        raise typer.Exit(code=1) from exc


# --------------------------------------------------------------------------- spec


@spec_app.command("validate")
def spec_validate(file: Annotated[Path, typer.Argument(help="Strategy spec JSON file.")]) -> None:
    """Validate a spec; print hash and complexity."""
    from alphaillusion.spec import complexity, parse_and_validate, spec_hash

    try:
        text = file.read_text(encoding="utf-8")
    except OSError as exc:
        typer.echo(f"Cannot read {file}: {exc}", err=True)
        raise typer.Exit(code=1) from exc
    result = parse_and_validate(text)
    if result.spec is None:
        typer.echo("invalid")
        for reason in result.reasons:
            typer.echo(f"  {reason}")
        raise typer.Exit(code=1)
    typer.echo("valid")
    typer.echo(f"  spec_hash     {spec_hash(result.spec)}")
    for measure, value in complexity(result.spec).model_dump().items():
        typer.echo(f"  {measure:<13} {value}")


@spec_app.command("export-schema")
def spec_export_schema(
    out: Annotated[
        Path | None,
        typer.Option("--out", help="Output file; default schemas/strategy_spec.v1.json."),
    ] = None,
) -> None:
    """Write schemas/strategy_spec.v1.json."""
    from alphaillusion.spec.export import DEFAULT_SCHEMA_PATH, export_json_schema

    path = out if out is not None else DEFAULT_SCHEMA_PATH
    export_json_schema(path)
    typer.echo(f"Wrote {path}")


# ---------------------------------------------------------------------------- gen


@gen_app.command("grid")
def gen_grid(config: ConfigOption = None) -> None:
    """Build the grid pool."""
    from alphaillusion.config import ConfigError, load_config
    from alphaillusion.generators import generate_grid_pool, load_pool

    try:
        grid = load_config(config if config is not None else GRID_CONFIG).grid
        if grid is None:
            raise ConfigError("the config has no grid section")
        pool_id = generate_grid_pool(grid)
        size = len(load_pool(pool_id))
    except (ConfigError, OSError, ValueError) as exc:
        typer.echo(f"Not built: {exc}", err=True)
        raise typer.Exit(code=1) from exc
    typer.echo(f"{pool_id}  {size:,} strategies drawn from {grid.full_size():,} combinations")


@gen_app.command("probe")
def gen_probe(config: ConfigOption = None) -> None:
    """One call per model and temperature to confirm settings are accepted. Owner only."""
    _not_implemented("M5.7")


@gen_app.command("llm")
def gen_llm(
    dry_run: Annotated[
        bool, typer.Option("--dry-run", help="Print the plan and cost estimate; call nothing.")
    ] = False,
    config: ConfigOption = None,
) -> None:
    """Build or resume the LLM pool. Owner only without --dry-run."""
    _not_implemented("M5.4")


# ---------------------------------------------------------------------------- run


@app.command("run")
def run(
    experiment: Annotated[Path, typer.Argument(help="Experiment YAML under configs/experiments/.")],
    force: Annotated[bool, typer.Option("--force", help="Re-run an identical config.")] = False,
) -> None:
    """Run a development experiment."""
    _not_implemented("M6.2")


# ----------------------------------------------------------------------- detector


@detector_app.command("train")
def detector_train(config: ConfigOption = None) -> None:
    """Train the detector."""
    _not_implemented("M7.3")


@detector_app.command("eval")
def detector_eval(config: ConfigOption = None) -> None:
    """Evaluate the detector."""
    _not_implemented("M7.4")


# ------------------------------------------------------------------------ holdout


@holdout_app.command("status")
def holdout_status() -> None:
    """Show guard state."""
    from alphaillusion.config import ConfigError, load_env
    from alphaillusion.data.holdout import HoldoutError, guard_state

    try:
        state = guard_state(Path("."), load_env().artifacts_dir)
    except (ConfigError, HoldoutError) as exc:
        typer.echo(f"Holdout status unknown: {exc}", err=True)
        raise typer.Exit(code=1) from exc
    if state.ledger is None:
        typer.echo("Holdout: locked, not used.")
    else:
        used = state.ledger
        typer.echo(f"Holdout: used on {used.used_at:%Y-%m-%d %H:%M} UTC by run {used.run_id}.")
        typer.echo(f"  git commit               {used.git_commit}")
        typer.echo(f"  pre-registration SHA-256 {used.prereg_sha256}")
    if state.obstacles:
        typer.echo("The final run would be refused:")
        for text in state.obstacles:
            typer.echo(f"  - {text}")
    else:
        typer.echo("Every condition for the final run is met.")


@holdout_app.command("run")
def holdout_run(config: ConfigOption = None) -> None:
    """The single final run; asks for typed confirmation. Owner only."""
    _not_implemented("M6.8")


# ------------------------------------------------------------------------ figures


@figures_app.command("build")
def figures_build(
    fig_id: Annotated[str | None, typer.Argument(help="fig1..fig5 or table1..table3.")] = None,
) -> None:
    """Build paper figures and tables."""
    _not_implemented("M8.6")


# ---------------------------------------------------------------------- top level


@app.command("repro")
def repro() -> None:
    """Verify manifest, then rebuild all metrics, figures and tables from stored trial logs."""
    _not_implemented("M8.6")


@app.command("serve")
def serve(config: ConfigOption = None) -> None:
    """Start the REST service."""
    _not_implemented("M9.1")
