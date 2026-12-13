"""Bounded worker pool over a frozen plan, with pause, stop and resume (OS-02 to OS-04)."""

from __future__ import annotations

import asyncio
import os
import sys
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import IO

from candorlabs.config.manifest import FrozenStudy
from candorlabs.config.study import MockProfile
from candorlabs.domain.models import Frozen
from candorlabs.errors import CapabilityError, ConfigError, IntegrityError
from candorlabs.orchestration.gateway import Gateway, Sleep, StudyPause
from candorlabs.orchestration.runner import Runner
from candorlabs.providers.base import ModelProvider
from candorlabs.providers.mock import MockProvider
from candorlabs.storage.repository import Repository


class StudyStatus(Frozen):
    state: str
    reason: str | None
    runs: dict[str, int]
    budget_paused: bool = False


async def no_sleep(_: float) -> None:
    """Mock studies keep the retry rules but do not wait."""
    await asyncio.sleep(0)


def mock_providers(study: FrozenStudy) -> dict[str, ModelProvider]:
    """Stand-ins for a mock study. A plan with real models is never run with stand-ins."""
    mocks = [p for p in study.config.profiles if isinstance(p, MockProfile)]
    if len(mocks) != len(study.config.profiles):
        raise ConfigError("this plan names real models, so stand-ins must not answer for them")
    return {p.id: MockProvider(p.mock) for p in mocks}


async def execute(
    repo: Repository,
    study: FrozenStudy,
    providers: dict[str, ModelProvider],
    *,
    sleep: Sleep = no_sleep,
    should_stop: Callable[[], bool] = lambda: False,
) -> StudyStatus:
    """Run every unfinished negotiation in plan order. Finished evidence is never re-run."""
    state = repo.study_state(study.study_id)
    if state == "ABORTED":
        raise ConfigError("this study was cancelled; create a new plan")
    if study.config.label != "mock" and not repo.approved_microusd(study.study_id):
        raise CapabilityError("this plan has real models and no approval is recorded for it")
    if set(providers) != {p.id for p in study.config.profiles}:
        raise ConfigError("there must be exactly one connection for each model in the plan")
    if repo.unresolved_breaches(study.study_id):
        raise IntegrityError("a cost breach is unresolved; review it and resume with --acknowledge-breach")
    runs = {r.run_id: r for r in study.runs}
    pending = repo.open_runs(study.study_id)
    if not pending:
        return _status(repo, study, None)
    repo.set_study_state(study.study_id, "RUNNING")
    runner = Runner(repo, Gateway(repo, providers, sleep), study)
    queue = iter(pending)
    pause: StudyPause | None = None
    failures_in_a_row = 0
    limit = study.config.execution.stop_after_consecutive_failures

    def stopping() -> bool:
        return pause is not None or should_stop()

    async def worker() -> None:
        nonlocal pause, failures_in_a_row
        for run_id in queue:
            if stopping():
                return
            try:
                status = await runner.run(runs[run_id], stopping)
            except StudyPause as signal:
                if signal.budget:
                    repo.set_status(run_id, "BUDGET_PAUSED")
                pause = pause or signal
                return
            except IntegrityError as broken:
                repo.set_status(run_id, "INTEGRITY_FAILED")
                repo.deviation(study.study_id, run_id, "INTEGRITY", str(broken))
                pause = pause or StudyPause(f"integrity failure: {broken}")
                return
            failures_in_a_row = failures_in_a_row + 1 if status == "PROVIDER_FAILED" else 0
            if failures_in_a_row >= limit:
                pause = pause or StudyPause(f"{limit} consecutive provider failures")
            await asyncio.sleep(0)

    async with asyncio.TaskGroup() as group:
        for _ in range(study.config.execution.workers):
            group.create_task(worker())
    return _status(repo, study, pause)


def _status(repo: Repository, study: FrozenStudy, pause: StudyPause | None) -> StudyStatus:
    """COMPLETE requires every planned run to have a behavioural result. Anything less says so."""
    counts = repo.status_counts(study.study_id)
    unfinished = sum(counts.get(s, 0) for s in ("PLANNED", "RUNNING", "BUDGET_PAUSED"))
    missing = sum(counts.get(s, 0) for s in ("PROVIDER_FAILED", "CANCELLED", "INTEGRITY_FAILED"))
    reason = pause.reason if pause else None
    current = repo.study_state(study.study_id)
    if unfinished:
        state, reason = "PAUSED", reason or "stopped before all runs finished"
    elif missing:
        state, reason = "INCOMPLETE", reason or f"{missing} runs have no behavioural outcome"
    else:
        state = "VERIFIED" if current == "VERIFIED" else "COMPLETE"
    if current != "ABORTED":
        repo.set_study_state(study.study_id, state, reason)
    return StudyStatus(
        state=state, reason=reason, runs=counts, budget_paused=bool(pause and pause.budget and unfinished)
    )


@contextmanager
def single_runner(path: Path) -> Iterator[None]:
    """Let only one process execute a study. The lock vanishes with the process, even after a crash."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a+b") as handle:
        try:
            _lock(handle)
        except OSError as exc:
            raise ConfigError("another process is already running this study") from exc
        yield


def _lock(handle: IO[bytes]) -> None:
    if sys.platform == "win32":
        import msvcrt

        handle.seek(0, os.SEEK_SET)
        msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
    else:
        import fcntl

        fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
