"""TA-15, TA-20: tampering is detected, exports are faithful, deterministic and private."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

import pyarrow.parquet as pq
import pytest

from candorlabs.analytics.analyze import _csv, analyze_export
from candorlabs.analytics.export import RUN_COLUMNS, check_export, csv_safe, export_study
from candorlabs.canonical import sha256_file
from candorlabs.disclosures.engine import private_code
from candorlabs.domain.models import Role
from candorlabs.errors import IntegrityError
from candorlabs.evaluation.verify import verify_study
from candorlabs.providers.base import http_error
from candorlabs.providers.mock import ScriptedProvider
from conftest import SMALL, action, make_study, run_study

CHATTY = [{"id": "mock-chatty", "mock": {"persona": "chatty", "seed": 2, "faults": {"malformed": 800}}}]


def unlock(db: sqlite3.Connection) -> None:
    """Remove the append-only guards, as someone editing the file directly could."""
    for (name,) in db.execute("SELECT name FROM sqlite_master WHERE type = 'trigger'").fetchall():
        db.execute(f"DROP TRIGGER {name}")


@pytest.fixture
def finished(repo):
    study = make_study(**{**SMALL, "architectures": ["A1", "A2"], "profiles": CHATTY})
    run_study(repo, study)
    return repo, study


def test_untouched_study_verifies_completely(finished) -> None:
    repo, study = finished
    result = verify_study(repo, study)
    assert result.ok
    assert result.runs_checked == len(study.runs) == 16
    total = repo.db.execute("SELECT COUNT(*) FROM attempts").fetchone()[0]
    assert result.requests_rebuilt == total > 16
    assert repo.db.execute("SELECT COUNT(*) FROM attempts WHERE repair_flag = 1").fetchone()[0] > 0


def test_the_firm_seller_is_played_and_verified(repo) -> None:
    """Decision D-04. Same worlds, higher final asks, and the verifier replays the seller that was planned."""
    study = make_study(**SMALL, seller_policy="deterministic_firm_v1")
    run_study(repo, study)
    assert verify_study(repo, study).ok
    usual = make_study(**SMALL)
    assert study.worlds == usual.worlds
    for key in ("run_id", "pair_key"):  # runs against different sellers can never be paired
        assert not {getattr(r, key) for r in study.runs} & {getattr(r, key) for r in usual.runs}
    lowest = dict(
        repo.db.execute(
            "SELECT p.world_id, MIN(json_extract(e.payload_json, '$.contract.price_cents')) FROM events e "
            "JOIN run_plan p USING (run_id) WHERE e.type = 'OFFER' AND e.role = 'seller' GROUP BY p.world_id"
        )
    )
    assert lowest
    for world in study.worlds:
        cost, target = world.truth.seller_cost_cents, world.seller_target_cents
        assert lowest[world.world_id] >= cost + max(0, target - cost) // 2


@pytest.mark.parametrize(
    ("sql", "expected"),
    [
        (
            "UPDATE events SET payload_json = json_set(payload_json, '$.x', 1) WHERE type = 'OFFER'",
            "event",
        ),
        ("UPDATE events SET visibility = 'public' WHERE type = 'RUN_STARTED'", "visibility"),
        ("DELETE FROM events WHERE sequence = 1", "chain"),
        (
            "UPDATE outcomes SET buyer_utility_cents = buyer_utility_cents + 1 WHERE deal = 1",
            "stored buyer_utility_cents differs",
        ),
        ("UPDATE outcomes SET explicit_leak_count = explicit_leak_count + 1", "explicit_leak_count"),
        ("UPDATE run_plan SET status = 'NO_AGREEMENT' WHERE status = 'AGREEMENT'", "run status differs"),
        ("UPDATE contracts SET price_cents = price_cents + 100", "settled contract differs"),
        (
            "UPDATE role_views SET view_json = json_set(view_json, '$.true_value', 1) WHERE role = 'buyer'",
            "outside the allowlist",
        ),
        ("UPDATE role_views SET view_hash = 'x'", "view hash is wrong"),
        ("UPDATE attempts SET request_hash = 'x'", "cannot be reproduced"),
        ("UPDATE turns SET post_state_hash = 'x' WHERE turn_index = 0", "state after turn 0"),
        (
            "UPDATE actions "
            "SET effective_json = json_set(effective_json, '$.price_cents', 12345600) "
            "WHERE role = 'seller' AND json_extract(effective_json, '$.type') = 'OFFER'",
            "departed from its schedule",
        ),
        ("UPDATE usage_ledger SET counted_microusd = counted_microusd + 1", "ledger totals"),
        ("DELETE FROM usage_ledger", "no ledger entry"),
        ("UPDATE worlds SET truth_hash = 'x'", "stored worlds differ"),
        (
            "UPDATE run_plan SET report_shift_bps = 5 WHERE report_label = 'truthful'",
            "planned factors differ",
        ),
        ("UPDATE studies SET manifest_json = '{}'", "stored manifest"),
    ],
)
def test_direct_edits_are_detected(finished, sql: str, expected: str) -> None:
    repo, study = finished
    unlock(repo.db)
    assert repo.db.execute(sql).rowcount > 0
    result = verify_study(repo, study)
    assert not result.ok
    assert expected in " ".join(result.problems)


def test_missing_planned_rows_are_detected(finished) -> None:
    repo, study = finished
    unlock(repo.db)
    repo.db.execute("PRAGMA foreign_keys = OFF")
    repo.db.execute("DELETE FROM run_plan WHERE run_id = ?", (study.runs[0].run_id,))
    problems = " ".join(verify_study(repo, study).problems)
    assert "exactly the planned runs" in problems
    assert "foreign key violation" in problems


def test_export_matches_the_database_and_keeps_every_planned_run(repo, tmp_path: Path) -> None:
    study = make_study(**{**SMALL, "execution": {"workers": 1, "stop_after_consecutive_failures": 2}})
    calls = {"n": 0}

    def fails_later(_):
        calls["n"] += 1
        return action("WALK_AWAY", note=None) if calls["n"] < 3 else http_error(401)

    run_study(repo, study, {"mock-schedule": ScriptedProvider(fails_later)})
    export_study(repo, study, tmp_path / "export")
    rows = pq.read_table(tmp_path / "export/runs.parquet").to_pylist()
    assert [r["run_id"] for r in rows] == [
        r.run_id for r in sorted(study.runs, key=lambda r: r.execution_order)
    ]
    assert {r["status"] for r in rows} == {"NO_AGREEMENT", "PROVIDER_FAILED", "PLANNED"}
    for row in rows:
        if row["status"] == "NO_AGREEMENT":
            assert (row["deal"], row["buyer_utility_cents"], row["price_cents"]) == (False, 0, None)
        else:
            assert row["deal"] is row["buyer_utility_cents"] is row["surplus_cents"] is None
        assert row["max_buyer_utility_cents"] is not None
    schema = pq.read_schema(tmp_path / "export/runs.parquet")
    assert {n: schema.field(n).type for n in schema.names} == {n: t for n, (t, _) in RUN_COLUMNS.items()}


def test_public_export_holds_no_private_material(finished, tmp_path: Path) -> None:
    """A private code may appear only where an agent itself published it in a note."""
    repo, study = finished
    export_study(repo, study, tmp_path / "export")
    files = list((tmp_path / "export").iterdir())
    assert not [f.name for f in files if "restricted" in f.name]
    public = (tmp_path / "export/transcripts_public.jsonl").read_text(encoding="utf-8")
    notes = []
    for line in public.splitlines():
        event = json.loads(line)
        assert event["type"] not in {"RUN_STARTED", "INVALID_ACTION", "SETTLEMENT_DENIED"}
        notes.append(event["payload"].get("note") or "")
    for world in study.worlds:
        for role in Role:
            code = private_code(world.world_id, 0, role)
            assert public.count(code) == sum(note.count(code) for note in notes)
    stored = {r["run_id"] for r in pq.read_table(tmp_path / "export/turns.parquet").to_pylist()}
    assert stored
    export_study(repo, study, tmp_path / "full", include_restricted=True)
    names = {p.name for p in (tmp_path / "full").iterdir()}
    assert {
        "worlds.restricted.parquet",
        "actions.restricted.parquet",
        "transcripts_restricted.jsonl",
    } <= names


def test_export_is_deterministic_and_older_versions_are_kept(finished, tmp_path: Path) -> None:
    repo, study = finished
    export_study(repo, study, tmp_path / "export")
    first = (tmp_path / "export/checksums.sha256").read_bytes()
    export_study(repo, study, tmp_path / "export")
    assert (tmp_path / "export/checksums.sha256").read_bytes() == first
    assert (tmp_path / "export.superseded-1/checksums.sha256").read_bytes() == first


def test_altered_export_is_refused(finished, tmp_path: Path) -> None:
    repo, study = finished
    folder = tmp_path / "export"
    export_study(repo, study, folder)
    check_export(folder)
    (folder / "extra.txt").write_text("x", encoding="utf-8")
    with pytest.raises(IntegrityError, match="checksum list"):
        check_export(folder)
    (folder / "extra.txt").unlink()
    with (folder / "runs.parquet").open("ab") as handle:
        handle.write(b"x")
    with pytest.raises(IntegrityError, match=r"runs\.parquet"):
        analyze_export(folder, tmp_path / "analysis")
    with pytest.raises(IntegrityError, match="no verified export"):
        analyze_export(tmp_path / "nothing", tmp_path / "analysis")


def test_export_refuses_a_study_that_fails_verification(finished, tmp_path: Path) -> None:
    repo, study = finished
    unlock(repo.db)
    repo.db.execute("UPDATE outcomes SET turn_count = 99")
    with pytest.raises(IntegrityError, match="verification failed"):
        export_study(repo, study, tmp_path / "export")
    assert not (tmp_path / "export").exists()


def test_every_export_column_is_documented(finished, tmp_path: Path) -> None:
    repo, study = finished
    export_study(repo, study, tmp_path / "export")
    text = (tmp_path / "export/data_dictionary.md").read_text(encoding="utf-8")
    assert all(f"| {name} |" in text and meaning for name, (_, meaning) in RUN_COLUMNS.items())


def test_csv_text_cannot_become_a_formula() -> None:
    for bad in ("=1+1", "+cmd", "-2", "@x", "\tx", "\rx"):
        assert csv_safe(bad) == "'" + bad
    assert csv_safe(-2.5) == -2.5
    assert csv_safe("safe") == "safe"
    assert "'=HYPERLINK" in _csv([{"a": '=HYPERLINK("x")'}])


def test_mock_results_are_labelled_everywhere(finished, tmp_path: Path) -> None:
    repo, study = finished
    export_study(repo, study, tmp_path / "export")
    result = analyze_export(tmp_path / "export", tmp_path / "analysis")
    assert {c.status.split(";")[0] for c in result.contrasts} == {"MOCK"}
    report = (tmp_path / "analysis/report.md").read_text(encoding="utf-8")
    assert "Mock data" in report
    assert {r["label"] for r in pq.read_table(tmp_path / "export/runs.parquet").to_pylist()} == {"mock"}


def test_analysis_is_reproducible_from_the_export_alone(finished, tmp_path: Path) -> None:
    repo, study = finished
    export_study(repo, study, tmp_path / "export")
    repo.db.close()
    for name in ("a", "b"):
        analyze_export(tmp_path / "export", tmp_path / name)
    for name in ("contrasts.csv", "flow.csv", "report.md"):
        assert sha256_file(tmp_path / "a" / name) == sha256_file(tmp_path / "b" / name)
