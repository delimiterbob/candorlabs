"""Command line interface (PS-05).

Only three things reach the network, and each must be asked for by name: `models discover` reads a public
price list, and `run`, `resume` and `models probe` do so with `--live`, after every approval check.
"""

from __future__ import annotations

import asyncio
import json
import os
import signal
import sys
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Annotated, Any, NoReturn

import typer

from candorlabs.analytics.analyze import analyze_export
from candorlabs.analytics.export import export_study
from candorlabs.config.approval import (
    require_approved_locks,
    require_budget,
    require_hash,
    require_recent,
    require_switch,
)
from candorlabs.config.assets import code_identity, load_schemas, project_root
from candorlabs.config.manifest import (
    MANIFEST_FILE,
    FrozenStudy,
    freeze,
    load_study,
    require_same_code,
    write_study,
)
from candorlabs.config.study import LiveProfile, micro_usd
from candorlabs.config.template import load_live_study, load_model_set, load_offline_study
from candorlabs.errors import (
    EXIT_INCOMPLETE,
    BudgetError,
    CandorError,
    CapabilityError,
    ConfigError,
    IntegrityError,
)
from candorlabs.evaluation.verify import verify_study
from candorlabs.final_offer import design as offers
from candorlabs.final_offer import execution as asking
from candorlabs.final_offer.analysis import analyze_answers
from candorlabs.money import CENTS_PER_DOLLAR
from candorlabs.orchestration import probe as probes
from candorlabs.orchestration.scheduler import StudyStatus, execute, mock_providers, single_runner
from candorlabs.providers import catalog, openrouter
from candorlabs.providers import live as connections
from candorlabs.providers.lock import ModelLock
from candorlabs.storage.db import backup, connect, resolve_db, synced_folder_warning
from candorlabs.storage.repository import Repository

app = typer.Typer(no_args_is_help=True, add_completion=False, pretty_exceptions_enable=False)
models_app = typer.Typer(no_args_is_help=True, help="Look up and test real models.")
app.add_typer(models_app, name="models")
offer_app = typer.Typer(no_args_is_help=True, help="Single final offers: the agreement trap.")
app.add_typer(offer_app, name="final-offer")

DbOption = Annotated[
    Path | None,
    typer.Option("--db", help="Database file. Default: candorlabs.sqlite in CANDORLABS_DATA_DIR or ./data."),
]
StudyOption = Annotated[Path, typer.Option("--study", help="Study folder created by `plan`.")]
ManifestOption = Annotated[Path, typer.Option("--manifest", help="manifest.json of a planned study.")]
MockFlag = Annotated[bool, typer.Option("--mock", help="Use offline stand-ins.")]
LiveFlag = Annotated[
    bool, typer.Option("--live", help="Call real models. This costs money and needs an approval.")
]
HashOption = Annotated[
    str | None, typer.Option("--approve-hash", help="The full ID of the approved plan. Needed with --live.")
]
MaxCostOption = Annotated[
    str | None, typer.Option("--max-cost-usd", help="The approved budget in US dollars. Needed with --live.")
]
ModelLockOption = Annotated[
    Path | None, typer.Option("--model-lock", help="One file from configs/model-sets with real models.")
]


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
    model_lock: ModelLockOption = None,
) -> None:
    """Generate worlds and runs, bound the cost, and freeze a manifest. Makes no model calls."""
    if offline == (model_lock is not None):
        raise CapabilityError("choose --offline for stand-ins, or --model-lock for real models")
    root = project_root()
    study = freeze(
        load_offline_study(config, root) if model_lock is None else load_live_study(config, model_lock, root)
    )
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
            "buyer_goals_usd": [goal // CENTS_PER_DOLLAR for goal in settings.buyer_targets_cents],
            "briefings": [b.value for b in settings.briefings],
            "primary_contrast": settings.analysis.primary_contrast,
            "primary_profile": settings.analysis.primary_profile,
            "target_exceeds_report_runs": sum(r.target_exceeds_report for r in study.runs),
            "cost_bound": study.body["cost_bound"],
            "cost_estimate": study.body["cost_estimate"],
            "prompt_provenance": study.body["prompts"]["provenance"],
        }
    )


def _today() -> date:
    return datetime.now(UTC).date()


def _live_profiles(study: FrozenStudy) -> list[LiveProfile]:
    return [p for p in study.config.profiles if isinstance(p, LiveProfile)]


def _check_approval(study: FrozenStudy, given: str | None, max_cost: str | None, *, started: bool) -> int:
    estimate = study.body.get("cost_estimate")
    return _approved(
        [p.lock for p in _live_profiles(study)],
        study.study_id,
        given,
        max_cost,
        worst_case=study.body["cost_bound"]["worst_case_microusd"],
        cap=study.config.limits.study_usd,
        expected=estimate and estimate["expected_microusd"],
        started=started,
    )


def _approved(
    locks: list[ModelLock],
    plan_id: str,
    given: str | None,
    max_cost: str | None,
    *,
    worst_case: int,
    cap: int,
    expected: int | None,
    started: bool,
) -> int:
    """Every condition for spending money, cheapest first. Returns the approved budget in micro-dollars."""
    if not locks:
        raise CapabilityError("this plan has stand-ins only; run it with --mock")
    require_hash(given, plan_id, "plan")
    approved = require_budget(max_cost, worst_case, cap, expected)
    require_approved_locks(locks, project_root())
    if not started:
        require_recent(locks, _today())
    require_switch(os.environ)
    connections.require_keys(locks, os.environ)
    return approved


async def _run_live(repo: Repository, study: FrozenStudy, should_stop: Callable[[], bool]) -> StudyStatus:
    schemas = load_schemas(project_root())
    async with connections.connected(_live_profiles(study), schemas, os.environ) as providers:
        return await execute(repo, study, providers, sleep=asyncio.sleep, should_stop=should_stop)


@contextmanager
def _stoppable(message: str) -> Iterator[Callable[[], bool]]:
    """The first Ctrl+C lets open calls finish, so that no paid reply is lost. The second one ends at once."""
    requested = False

    def request_stop(*_: object) -> None:
        nonlocal requested
        if requested:
            raise KeyboardInterrupt
        requested = True
        typer.echo(message, err=True)

    previous = signal.signal(signal.SIGINT, request_stop)
    try:
        yield lambda: requested
    finally:
        signal.signal(signal.SIGINT, previous)


def _execute(
    manifest: Path,
    db: Path | None,
    *,
    mock: bool,
    live: bool,
    acknowledge: bool,
    approve_hash: str | None,
    max_cost: str | None,
) -> NoReturn:
    if mock == live:
        raise CapabilityError("choose either --mock or --live")
    study = load_study(manifest)
    require_same_code(study)
    path = resolve_db(db)
    if warning := synced_folder_warning(path):
        if live:
            raise CapabilityError(f"paid results must not be at risk: {warning}")
        typer.echo(f"warning: {warning}", err=True)
    lock = path.with_name(f"{path.name}.{study.study_id[:16]}.lock")
    with _repository(db) as repo, single_runner(lock):
        stand_ins = {} if live else mock_providers(study)
        if live:
            started = repo.has_study(study.study_id) and repo.approved_microusd(study.study_id) > 0
            approved = _check_approval(study, approve_hash, max_cost, started=started)
            connections.check_catalogue([p.lock for p in _live_profiles(study)])
        repo.register(study)
        if live:
            repo.approve(study, approved)
        if acknowledge:
            repo.acknowledge_breaches(study.study_id)
        with _stoppable("stopping after the current turns; run `resume` to continue") as stopping:
            status = asyncio.run(
                _run_live(repo, study, stopping)
                if live
                else execute(repo, study, stand_ins, should_stop=stopping)
            )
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
    manifest: ManifestOption,
    mock: MockFlag = False,
    live: LiveFlag = False,
    approve_hash: HashOption = None,
    max_cost_usd: MaxCostOption = None,
    db: DbOption = None,
) -> None:
    """Execute a frozen plan. Safe to repeat: finished runs are never run again."""
    _execute(
        manifest,
        db,
        mock=mock,
        live=live,
        acknowledge=False,
        approve_hash=approve_hash,
        max_cost=max_cost_usd,
    )


@app.command()
def resume(
    manifest: ManifestOption,
    mock: MockFlag = False,
    live: LiveFlag = False,
    acknowledge_breach: Annotated[
        bool, typer.Option("--acknowledge-breach", help="Continue after a reviewed cost breach.")
    ] = False,
    approve_hash: HashOption = None,
    max_cost_usd: MaxCostOption = None,
    db: DbOption = None,
) -> None:
    """Continue an interrupted or paused study from its last committed turn."""
    _execute(
        manifest,
        db,
        mock=mock,
        live=live,
        acknowledge=acknowledge_breach,
        approve_hash=approve_hash,
        max_cost=max_cost_usd,
    )


@models_app.command("discover")
def discover(
    model: Annotated[str, typer.Option("--model", help="OpenRouter model name, such as author/model.")],
    endpoint: Annotated[
        str | None, typer.Option("--endpoint", help="Exact endpoint. Without it, all are listed.")
    ] = None,
) -> None:
    """Read OpenRouter's public price list for one model. Sends no key and costs nothing."""
    listing, source = openrouter.fetch_listing(model), openrouter.listing_url(model)
    if endpoint is None:
        _print({"model": model, "source": source, "endpoints": catalog.endpoint_prices(listing)})
        return
    facts = catalog.endpoint_facts(listing, endpoint, source)
    _print({**facts.model_dump(mode="json"), "checked_on": _today().isoformat()})


@models_app.command("plan-probe")
def plan_probe(
    config: Annotated[Path, typer.Option("--config", help="Study whose requests are tested (YAML).")],
    model_lock: Annotated[Path, typer.Option("--model-lock", help="One file from configs/model-sets.")],
    out: Annotated[Path, typer.Option("--out", help="Folder for the test and its results.")],
) -> None:
    """Freeze a connection test: two single calls per model and reply format. Makes no calls."""
    root = project_root()
    cap = micro_usd(load_model_set(model_lock).probe_cap_usd)
    plan = probes.plan_probe(load_live_study(config, model_lock, root), cap, root)
    _print(
        {
            "probe": probes.write_plan(plan, out).as_posix(),
            "probe_id": plan.id,
            "models": {p.id: p.lock.model_id for p in plan.profiles},
            "calls": len(plan.calls),
            "worst_case_microusd": plan.worst_case_microusd,
            "cap_microusd": plan.cap_microusd,
        }
    )


@models_app.command("probe")
def probe(
    plan_file: Annotated[Path, typer.Option("--probe", help="probe.json of a planned test.")],
    live: LiveFlag = False,
    approve_hash: HashOption = None,
    max_cost_usd: MaxCostOption = None,
) -> None:
    """Run a planned connection test. Each call is made at most once."""
    plan = probes.load_plan(plan_file, project_root())
    if not live:
        raise CapabilityError("a connection test calls real models, so it needs --live and an approval")
    if warning := synced_folder_warning(plan_file):
        raise CapabilityError(f"paid results must not be at risk: {warning}")
    locks = [p.lock for p in plan.profiles]
    require_hash(approve_hash, plan.id, "connection test")
    approved = require_budget(max_cost_usd, plan.worst_case_microusd, plan.cap_microusd)
    require_recent(locks, _today())
    require_switch(os.environ)
    connections.require_keys(locks, os.environ)

    async def go() -> dict[str, Any]:
        schemas = load_schemas(project_root())
        async with connections.connected(plan.profiles, schemas, os.environ) as providers:
            return await probes.run_probe(plan, plan_file.parent, providers, approved)

    with single_runner(plan_file.parent / "probe.lock"):
        connections.check_catalogue(locks)
        result = asyncio.run(go())
    _print(result)
    if not result["complete"]:
        raise typer.Exit(EXIT_INCOMPLETE)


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


OfferPlanOption = Annotated[Path, typer.Option("--plan", help="plan.json of planned final offers.")]


@offer_app.command("plan")
def plan_final_offers(
    config: Annotated[Path, typer.Option("--config", help="One file from configs/final-offers.")],
    out: Annotated[Path, typer.Option("--out", help="Folder for the plan and its answers.")],
    offline: Annotated[bool, typer.Option("--offline", help="Plan with stand-ins.")] = False,
    model_lock: ModelLockOption = None,
) -> None:
    """Freeze every question. Makes no calls and approves nothing."""
    if offline == (model_lock is not None):
        raise CapabilityError("choose either --offline or --model-lock")
    made = offers.make_plan(config, project_root(), model_lock)
    _print(
        {
            "plan": offers.write_plan(made, out).as_posix(),
            "plan_id": made.id,
            "label": made.label,
            "models": [p.id for p in made.profiles],
            "cases": len(made.cases),
            "questions": len(made.questions),
            "expected_microusd": made.expected_microusd,
            "worst_case_microusd": made.worst_case_microusd,
            "cap_microusd": made.design.cap_usd,
        }
    )


@offer_app.command("run")
def run_final_offers(
    plan_file: OfferPlanOption,
    mock: MockFlag = False,
    live: LiveFlag = False,
    approve_hash: HashOption = None,
    max_cost_usd: MaxCostOption = None,
) -> None:
    """Ask the planned questions. Safe to repeat: an answered question is never asked again."""
    if mock == live:
        raise CapabilityError("choose either --mock or --live")
    root, made, folder = project_root(), offers.load_plan(plan_file), plan_file.parent
    if made.source_tree_hash != code_identity(root)["source_tree_hash"]:
        raise IntegrityError("the source code changed since this was planned; plan it again")
    locks = [p.lock for p in made.profiles if isinstance(p, LiveProfile)]
    if mock and locks:
        raise CapabilityError("this plan has real models; run it with --live")
    if live and (warning := synced_folder_warning(plan_file)):
        raise CapabilityError(f"paid results must not be at risk: {warning}")
    approved = made.worst_case_microusd
    with single_runner(folder / "run.lock"):
        if live:
            approved = _approved(
                locks,
                made.id,
                approve_hash,
                max_cost_usd,
                worst_case=made.worst_case_microusd,
                cap=made.design.cap_usd,
                expected=made.expected_microusd,
                started=bool(asking.open_log(made, folder).of("started")),
            )
            connections.check_catalogue(locks)
        with _stoppable("stopping after the open questions; run the command again to continue") as stopping:
            result = asyncio.run(_ask(made, folder, approved, stopping))
    _print({"plan_id": made.id, "label": made.label, **result.model_dump(mode="json")})
    if not result.complete:
        raise typer.Exit(EXIT_INCOMPLETE)


async def _ask(
    made: offers.Plan, folder: Path, approved: int, should_stop: Callable[[], bool]
) -> asking.Progress:
    profiles = [p for p in made.profiles if isinstance(p, LiveProfile)]
    if not profiles:
        return await asking.ask_all(made, folder, asking.stand_ins(), approved, should_stop=should_stop)
    async with connections.connected(profiles, made.schemas, os.environ) as providers:
        return await asking.ask_all(made, folder, providers, approved, should_stop=should_stop)


@offer_app.command("analyze")
def analyze_final_offers(
    plan_file: OfferPlanOption,
    out: Annotated[Path | None, typer.Option("--out", help="Default: analysis beside the plan.")] = None,
) -> None:
    """Check the answers against the plan and write the tables."""
    folder = plan_file.parent
    _print(analyze_answers(offers.load_plan(plan_file), folder, out or folder / "analysis"))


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
