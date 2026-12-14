"""TA-14: crashes at any commit, idempotent turns, immutable evidence, restore."""

from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from pathlib import Path

import pytest

from candorlabs.errors import ConfigError, IntegrityError
from candorlabs.evaluation.verify import verify_study
from candorlabs.orchestration.scheduler import single_runner
from candorlabs.storage import db as db_module
from candorlabs.storage import repository as repository_module
from candorlabs.storage.db import backup, connect
from candorlabs.storage.repository import Repository
from conftest import SMALL, make_study, run_study

STUDY = {**SMALL, "execution": {"workers": 2}, "max_turns": 6}


class Crash(BaseException):
    """Not an Exception, so no handler in the code under test can swallow it."""


def evidence(db: sqlite3.Connection) -> dict[str, list[tuple]]:
    """Everything scientific, without timestamps or attempt counts."""
    queries = {
        "outcomes": "SELECT * FROM outcomes ORDER BY run_id",
        "turns": "SELECT * FROM turns ORDER BY run_id, turn_index",
        "events": "SELECT run_id, sequence, type, role, payload_json FROM events ORDER BY run_id, sequence",
        "contracts": "SELECT * FROM contracts ORDER BY run_id",
        "status": "SELECT run_id, status FROM run_plan ORDER BY run_id",
    }
    return {name: [tuple(r) for r in db.execute(sql)] for name, sql in queries.items()}


def crash_at(monkeypatch: pytest.MonkeyPatch, number: int, *, after_commit: bool) -> dict[str, int]:
    """Kill the process at the n-th write transaction, just before or just after it commits."""
    seen = {"n": 0}

    @contextmanager
    def wrapped(connection: sqlite3.Connection):
        seen["n"] += 1
        mine = seen["n"]
        with db_module.transaction(connection):
            yield connection
            if mine == number and not after_commit:
                raise Crash
        if mine == number and after_commit:
            raise Crash

    monkeypatch.setattr(repository_module, "transaction", wrapped)
    return seen


@pytest.fixture(scope="module")
def reference(tmp_path_factory) -> tuple[dict[str, list[tuple]], int]:
    """Evidence and transaction count from an uninterrupted run."""
    path = tmp_path_factory.mktemp("ref") / "ref.sqlite"
    db = connect(path, create=True)
    study = make_study(**STUDY)
    with pytest.MonkeyPatch.context() as patch:
        seen = crash_at(patch, -1, after_commit=False)
        run_study(Repository(db), study)
    result = evidence(db)
    db.close()
    return result, seen["n"]


@pytest.mark.parametrize("after_commit", [False, True], ids=["before-commit", "after-commit"])
def test_crash_at_every_commit_then_resume_gives_identical_evidence(
    tmp_path: Path, reference, after_commit: bool
) -> None:
    expected, total = reference
    assert total > 60
    study = make_study(**STUDY)
    for number in range(1, total + 1):
        path = tmp_path / f"{number}.sqlite"
        db = connect(path, create=True)
        with pytest.MonkeyPatch.context() as patch:
            crash_at(patch, number, after_commit=after_commit)
            with pytest.raises((Crash, BaseExceptionGroup)):
                run_study(Repository(db), study)
        db.close()
        db = connect(path)
        repo = Repository(db)
        assert run_study(repo, study).state == "COMPLETE", number
        assert evidence(db) == expected, number
        result = verify_study(repo, study)
        assert result.ok, (number, result.problems)
        lost = db.execute("SELECT COUNT(*) FROM attempts WHERE status = 'UNCERTAIN'").fetchone()[0]
        assert lost <= study.config.execution.workers
        db.close()
        path.unlink()


def test_stop_request_pauses_between_turns_and_resumes(repo, reference) -> None:
    study = make_study(**STUDY)
    count = {"n": 0}

    def stop() -> bool:
        count["n"] += 1
        return count["n"] > 25

    status = run_study(repo, study, should_stop=stop)
    assert status.state == "PAUSED"
    assert status.runs.get("RUNNING")
    assert not verify_study(repo, study).problems
    assert run_study(repo, study).state == "COMPLETE"
    assert evidence(repo.db) == reference[0]


def test_paid_response_is_reused_after_a_crash(repo, monkeypatch) -> None:
    """A reply stored before the crash must not be bought a second time."""
    study = make_study(**{**STUDY, "execution": {"workers": 1}})
    original = Repository.commit_turn
    calls = {"n": 0}

    def dies_once(self, *args, **kwargs):
        if kwargs.get("actions") and kwargs["actions"][-1].attempt_id and calls["n"] == 0:
            calls["n"] += 1
            raise Crash
        return original(self, *args, **kwargs)

    monkeypatch.setattr(Repository, "commit_turn", dies_once)
    with pytest.raises((Crash, BaseExceptionGroup)):
        run_study(repo, study)
    before = repo.db.execute("SELECT COUNT(*) FROM attempts").fetchone()[0]
    run_study(repo, study)
    logical = repo.db.execute("SELECT COUNT(DISTINCT logical_call_id), COUNT(*) FROM attempts").fetchone()
    assert before == 1
    assert logical[0] == logical[1]
    assert verify_study(repo, study).ok


def test_runs_start_in_the_planned_random_order(repo) -> None:
    study = make_study(worlds_per_stratum=1, execution={"workers": 1})
    run_study(repo, study)
    rows = repo.db.execute("SELECT run_id FROM events WHERE type = 'RUN_STARTED' ORDER BY rowid")
    planned = [r.run_id for r in sorted(study.runs, key=lambda r: r.execution_order)]
    assert [r["run_id"] for r in rows] == planned
    assert planned != sorted(planned)


def test_finished_studies_are_not_run_again(repo) -> None:
    study = make_study(**STUDY)
    run_study(repo, study)
    before = "\n".join(repo.db.iterdump())
    assert run_study(repo, study).state == "COMPLETE"
    assert "\n".join(repo.db.iterdump()) == before


@pytest.mark.parametrize(
    "sql",
    [
        "UPDATE events SET payload_json = '{}'",
        "DELETE FROM events",
        "UPDATE outcomes SET buyer_utility_cents = 1",
        "DELETE FROM outcomes",
        "UPDATE actions SET proposed_text = ''",
        "DELETE FROM turns",
        "UPDATE attempts SET latency_ms = 1",
        "DELETE FROM attempts",
        "UPDATE worlds SET truth_json = '{}'",
        "UPDATE studies SET manifest_json = '{}'",
        "UPDATE run_plan SET report_label = 'x'",
        "UPDATE run_plan SET status = 'PLANNED'",
        "INSERT INTO contracts SELECT contract_id || 'x', run_id, price_cents, delivery, support, approved, "
        "approval_reason FROM contracts WHERE approved = 1",
        "INSERT INTO outcomes SELECT * FROM outcomes",
        "INSERT INTO run_plan SELECT run_id || 'x', study_id, world_id, replicate, profile_id, seller_id, "
        "architecture, protocol, report_label, report_shift_bps, report_delta_cents, target_exceeds_report, "
        "pair_key, cell_key, block, execution_order + 1000, buyer_target_cents, status, briefing "
        "FROM run_plan",
        "UPDATE run_plan SET buyer_target_cents = 36000000",
        "UPDATE run_plan SET briefing = 'usual'",
        "INSERT INTO contracts VALUES ('c', 'no-such-run', 1, 'none', 'none', 0, 'x')",
    ],
)
def test_database_refuses_to_alter_or_duplicate_evidence(repo, sql: str) -> None:
    run_study(repo, make_study(**STUDY))
    with pytest.raises(sqlite3.IntegrityError):
        repo.db.execute(sql)


def test_backup_restores_to_a_verifiable_study(repo, tmp_path) -> None:
    study = make_study(**STUDY)
    run_study(repo, study)
    backup(repo.db, tmp_path / "copy.sqlite")
    restored = connect(tmp_path / "copy.sqlite")
    assert verify_study(Repository(restored), study).ok
    assert evidence(restored) == evidence(repo.db)
    restored.close()


def test_cancel_keeps_finished_evidence_and_blocks_resume(repo) -> None:
    study = make_study(**STUDY)
    count = {"n": 0}

    def stop() -> bool:
        count["n"] += 1
        return count["n"] > 40

    run_study(repo, study, should_stop=stop)
    finished = repo.db.execute("SELECT COUNT(*) FROM outcomes").fetchone()[0]
    assert repo.cancel(study.study_id) > 0
    assert repo.db.execute("SELECT COUNT(*) FROM outcomes").fetchone()[0] == finished
    with pytest.raises(ConfigError, match="cancelled"):
        run_study(repo, study)


def test_only_one_process_may_run_a_study(tmp_path) -> None:
    with (
        single_runner(tmp_path / "x.lock"),
        pytest.raises(ConfigError, match="already running"),
        single_runner(tmp_path / "x.lock"),
    ):
        pass
    with single_runner(tmp_path / "x.lock"):
        pass


def test_missing_or_newer_database_is_refused(tmp_path) -> None:
    with pytest.raises(ConfigError, match="init-db"):
        connect(tmp_path / "none.sqlite")
    db = connect(tmp_path / "new.sqlite", create=True)
    db.execute("PRAGMA user_version = 99")
    db.close()
    with pytest.raises(IntegrityError, match="newer"):
        connect(tmp_path / "new.sqlite")
