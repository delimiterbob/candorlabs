"""Command line interface (PS-05). Nothing here opens a network connection."""

from __future__ import annotations

import asyncio
import json
import signal
import sys
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Annotated, Any, NoReturn

import typer

from candorlabs.analytics.analyze import analyze_export
from candorlabs.analytics.export import export_study
from candorlabs.config.assets import project_root
from candorlabs.config.manifest import (
    MANIFEST_FILE,
    FrozenStudy,
    freeze,
    load_study,
    require_same_code,
    write_study,
)
from candorlabs.config.template import load_offline_study
from candorlabs.errors import (
    EXIT_INCOMPLETE,
    BudgetError,
    CandorError,
    CapabilityError,
    ConfigError,
    IntegrityError,
)
from candorlabs.evaluation.verify import verify_study
from candorlabs.orchestration.scheduler import StudyStatus, execute, mock_providers, single_runner
from candorlabs.storage.db import backup, connect, resolve_db, synced_folder_warning
from candorlabs.storage.repository import Repository

app = typer.Typer(no_args_is_help=True, add_completion=False, pretty_exceptions_enable=False)

DbOption = Annotated[
    Path | None,
    typer.Option("--db", help="Database file. Default: candorlabs.sqlite in CANDORLABS_DATA_DIR or ./data."),
]
StudyOption = Annotated[Path, typer.Option("--study", help="Study folder created by `plan`.")]
ManifestOption = Annotated[Path, typer.Option("--manifest", help="manifest.json of a planned study.")]
MockFlag = Annotated[bool, typer.Option("--mock", help="Use offline stand-ins.")]
LiveFlag = Annotated[bool, typer.Option("--live", help="Not implemented. Always refused.")]

LIVE_REFUSAL = (
    "live execution is switched off in this version. It needs models, limits and a budget chosen by the "
    "research owner (decisions D-10 and D-11), and an approval record for the exact plan"
)


def _print(data: dict[str, Any]) -> None:
    typer.echo(json.dumps(data, indent=2, sort_keys=True))


@contextmanager
def _repository(db: Path | None) -> Iterator[Repository]:
    connection = connect(resolve_db(db))
    try:
        yield Repository(connection)
    finally:
        connection.close()


@app.command("init-db")
def init_db(db: DbOption = None) -> None:
    """Create the local evidence database, or migrate an older one."""
    path = resolve_db(db)
    if warning := synced_folder_warning(path):
        typer.echo(f"warning: {warning}", err=True)
    connect(path, create=True).close()
    _print({"database": str(path), "ready": True})


@app.command()
def plan(
    config: Annotated[Path, typer.Option("--config", help="Study configuration (YAML).")],
    out: Annotated[Path, typer.Option("--out", help="Folder for the frozen plan.")],
    offline: Annotated[bool, typer.Option("--offline", help="Plan with mock profiles.")] = False,
) -> None:
    """Generate worlds and runs, bound the cost, and freeze a manifest. Makes no model calls."""
    if not offline:
        raise CapabilityError("only offline planning exists so far; add --offline")
    study = freeze(load_offline_study(config, project_root()))
    settings = study.config
    path = write_study(study, out)
    _print(
        {
            "manifest": path.as_posix(),
            "study_id": study.study_id,
            "name": settings.name,
            "label": settings.label,
            "partition": settings.partition.value,
            "worlds": len(study.worlds),
            "runs": len(study.runs),
            "profiles": [p.id for p in settings.profiles],
            "architectures": [a.value for a in settings.architectures],
            "protocols": list(settings.protocols),
            "reports": [r.label for r in settings.report_conditions],
            "primary_contrast": settings.analysis.primary_contrast,
            "target_exceeds_report_runs": sum(r.target_exceeds_report for r in study.runs),
            "cost_bound": study.body["cost_bound"],
            "prompt_provenance": study.body["prompts"]["provenance"],
        }
    )


def _execute(manifest: Path, db: Path | None, *, mock: bool, live: bool, acknowledge: bool) -> NoReturn:
    if live:
        raise CapabilityError(LIVE_REFUSAL)
    if not mock:
        raise CapabilityError("choose --mock; live execution is not available")
    study = load_study(manifest)
    require_same_code(study)
    path = resolve_db(db)
    if warning := synced_folder_warning(path):
        typer.echo(f"warning: {warning}", err=True)
    stop = {"requested": False}

    def request_stop(*_: object) -> None:
        if stop["requested"]:
            raise KeyboardInterrupt
        stop["requested"] = True
        typer.echo("stopping after the current turns; run `resume` to continue", err=True)

    lock = path.with_name(f"{path.name}.{study.study_id[:16]}.lock")
    with _repository(db) as repo, single_runner(lock):
        repo.register(study)
        if acknowledge:
            repo.acknowledge_breaches(study.study_id)
        previous = signal.signal(signal.SIGINT, request_stop)
        try:
            status = asyncio.run(
                execute(repo, study, mock_providers(study), should_stop=lambda: stop["requested"])
            )
        finally:
            signal.signal(signal.SIGINT, previous)
    _print({"study_id": study.study_id, "label": study.config.label, **status.model_dump(mode="json")})
    raise typer.Exit(_exit_code(status))


def _exit_code(status: StudyStatus) -> int:
    if status.state in {"COMPLETE", "VERIFIED"}:
        return 0
    if status.budget_paused:
        return BudgetError.exit_code
    return IntegrityError.exit_code if status.runs.get("INTEGRITY_FAILED") else EXIT_INCOMPLETE


@app.command()
def run(
    manifest: ManifestOption, mock: MockFlag = False, live: LiveFlag = False, db: DbOption = None
) -> None:
    """Execute a frozen plan. Safe to repeat: finished runs are never run again."""
    _execute(manifest, db, mock=mock, live=live, acknowledge=False)


@app.command()
def resume(
    manifest: ManifestOption,
    mock: MockFlag = False,
    live: LiveFlag = False,
    acknowledge_breach: Annotated[
        bool, typer.Option("--acknowledge-breach", help="Continue after a reviewed cost breach.")
    ] = False,
    db: DbOption = None,
) -> None:
    """Continue an interrupted or paused study from its last committed turn."""
    _execute(manifest, db, mock=mock, live=live, acknowledge=acknowledge_breach)


def _load(study: Path) -> FrozenStudy:
    return load_study(study / MANIFEST_FILE)


@app.command()
def status(study: StudyOption, db: DbOption = None) -> None:
    """Show progress, missing runs and counted spend."""
    frozen = _load(study)
    with _repository(db) as repo:
        counted = repo.db.execute(
            "SELECT state, SUM(counted_microusd) AS n FROM usage_ledger WHERE study_id = ? GROUP BY state",
            (frozen.study_id,),
        )
        _print(
            {
                "study_id": frozen.study_id,
                "state": repo.study_state(frozen.study_id),
                "runs": repo.status_counts(frozen.study_id),
                "counted_microusd": {r["state"]: r["n"] for r in counted},
                "cost_basis": frozen.config.price.basis if frozen.config.price else "LISTED",
            }
        )


@app.command()
def cancel(study: StudyOption, db: DbOption = None) -> None:
    """Abort a study. Unfinished runs become missing; finished runs are kept."""
    frozen = _load(study)
    path = resolve_db(db)
    lock = path.with_name(f"{path.name}.{frozen.study_id[:16]}.lock")
    with _repository(db) as repo, single_runner(lock):
        repo.study_state(frozen.study_id)
        _print({"study_id": frozen.study_id, "cancelled_runs": repo.cancel(frozen.study_id)})


@app.command()
def verify(study: StudyOption, db: DbOption = None) -> None:
    """Replay every run from stored events and audit hashes, privacy, pairing, outcomes and cost."""
    frozen = _load(study)
    with _repository(db) as repo:
        repo.study_state(frozen.study_id)
        result = verify_study(repo, frozen)
        if result.ok:
            repo.mark_verified(frozen.study_id)
        _print({"state": repo.study_state(frozen.study_id), **result.model_dump(mode="json")})
    if not result.ok:
        raise typer.Exit(IntegrityError.exit_code)
    if result.unfinished:
        raise typer.Exit(EXIT_INCOMPLETE)


@app.command()
def export(
    study: StudyOption,
    fmt: Annotated[str, typer.Option("--format", help="Only parquet is supported.")] = "parquet",
    include_restricted: Annotated[
        bool, typer.Option("--include-restricted", help="Add truth, role views and raw proposals.")
    ] = False,
    db: DbOption = None,
) -> None:
    """Verify, then write a checksummed snapshot to <study>/export or <study>/export-restricted."""
    if fmt != "parquet":
        raise ConfigError("only --format parquet is supported")
    frozen = _load(study)
    target = study / ("export-restricted" if include_restricted else "export")
    with _repository(db) as repo:
        counts = export_study(repo, frozen, target, include_restricted=include_restricted)
    _print({"export": target.as_posix(), "rows": counts})


@app.command()
def analyze(
    study: StudyOption,
    out: Annotated[Path | None, typer.Option("--out", help="Default: <study>/analysis.")] = None,
) -> None:
    """Compute paired contrasts from the verified export."""
    target = out or study / "analysis"
    result = analyze_export(study / "export", target)
    _print(
        {
            "analysis": target.as_posix(),
            "contrasts": len(result.contrasts),
            "descriptive_only": result.descriptive_only,
            "reasons": list(result.reasons),
        }
    )


@app.command("backup")
def backup_db(
    to: Annotated[Path, typer.Option("--to", help="Destination file.")], db: DbOption = None
) -> None:
    """Copy the live database safely with the SQLite backup API."""
    with _repository(db) as repo:
        backup(repo.db, to)
    _print({"backup": str(to)})


def main() -> None:
    """Entry point. Turns known failures into documented exit codes."""
    try:
        app()
    except CandorError as error:
        typer.echo(f"error: {error}", err=True)
        sys.exit(error.exit_code)


if __name__ == "__main__":
    main()
