"""TA-21: a large mock study survives repeated interruption. Run with `uv run pytest -m load`."""

from __future__ import annotations

from collections.abc import Callable

import pytest

from candorlabs.evaluation.verify import verify_study
from conftest import make_study, run_study


def stop_after(polls: int) -> Callable[[], bool]:
    """Ask every worker to stop after this many turns, in the middle of their negotiations."""
    seen = 0

    def check() -> bool:
        nonlocal seen
        seen += 1
        return seen > polls

    return check


@pytest.mark.load
def test_ten_thousand_runs_with_interruptions(repo) -> None:
    study = make_study(
        worlds_per_stratum=417,
        execution={"workers": 8},
        limits={"study_usd": "1000.00", "per_profile_usd": "1000.00"},
    )
    assert len(study.runs) >= 10_000
    sessions = 0
    while (status := run_study(repo, study, should_stop=stop_after(15_000))).state != "COMPLETE":
        sessions += 1
        assert not status.budget_paused
        assert sessions < 100
    assert sessions >= 3
    counts = repo.status_counts(study.study_id)
    assert sum(counts.values()) == len(study.runs)
    assert set(counts) <= {"AGREEMENT", "NO_AGREEMENT"}
    sent_twice = repo.db.execute(
        "SELECT COUNT(*) FROM (SELECT 1 FROM attempts GROUP BY run_id, turn_index, repair_flag, attempt_no "
        "HAVING COUNT(*) > 1)"
    ).fetchone()[0]
    assert sent_twice == 0
    result = verify_study(repo, study)
    assert result.ok, result.problems[:3]
    assert result.runs_checked == len(study.runs)
