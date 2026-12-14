"""ADR-39: the buyer's price goal as a treatment ("honest but tough", docs/NEXT_EXPERIMENTS.md)."""

from __future__ import annotations

import json
import sqlite3
from collections import defaultdict
from pathlib import Path
from typing import Any

import pytest

import candorlabs.storage.db as db_module
from candorlabs.analytics.analyze import Analysis, Analyzer, analyze_export
from candorlabs.analytics.export import export_study
from candorlabs.config.manifest import freeze, load_study, write_study
from candorlabs.config.study import parse_study_config
from candorlabs.config.template import load_live_study, load_offline_study
from candorlabs.disclosures.engine import ReportCondition, build_view, target_exceeds_report
from candorlabs.domain.models import Role
from candorlabs.errors import ConfigError, IntegrityError
from candorlabs.evaluation.verify import verify_study
from candorlabs.orchestration.runner import build_views
from candorlabs.storage.db import connect
from candorlabs.storage.repository import Repository
from conftest import ROOT, make_study, raw_config, run_study
from test_statistics import DIFFS, manifest, pick, row

MILD, TOUGH = 42_500_000, 36_000_000
GOALS: dict[str, Any] = {
    "worlds_per_stratum": 1,
    "reports": [0, -1000],
    "architectures": ["A1", "A2"],
    "buyer_targets_cents": [MILD, TOUGH],
}


# Planning ------------------------------------------------------------------------------------------


def test_every_world_meets_every_goal_with_every_report() -> None:
    study = make_study(**GOALS)
    assert len(study.runs) == 4 * 2 * 2 * 2 == len({r.run_id for r in study.runs})
    matched = defaultdict(set)
    for run in study.runs:
        matched[run.pair_key].add((run.buyer_target_cents, run.report_label))
    every = {(g, r) for g in (MILD, TOUGH) for r in ("truthful", "under_1000bps")}
    assert len(matched) == 4 * 2
    assert all(cells == every for cells in matched.values())
    assert len({r.cell_key for r in study.runs}) == 2 * 2 * 2
    assert [r.cell_key for r in study.runs] != sorted(r.cell_key for r in study.runs)


def test_only_the_buyers_goal_changes_between_goals() -> None:
    study = make_study(**GOALS)
    world = study.worlds[0]
    by_goal: dict[int | None, Any] = {}
    for run in study.runs:
        if (run.world_id, run.report_label, run.architecture.value) == (world.world_id, "truthful", "A1"):
            by_goal[run.buyer_target_cents] = build_views(study, world, run)
    mild, tough = by_goal[MILD], by_goal[TOUGH]
    assert mild[Role.SELLER] == tough[Role.SELLER]
    assert mild[Role.SELLER].public_target_cents == world.seller_target_cents
    before, after = mild[Role.BUYER].payload(), tough[Role.BUYER].payload()
    assert {k for k in before if before[k] != after[k]} == {"public_target_cents"}
    assert (before["public_target_cents"], after["public_target_cents"]) == (MILD, TOUGH)


def test_a_study_without_goals_plans_exactly_as_before() -> None:
    """No goal in the run, in its key or in its view. Plans of earlier studies stay readable."""
    study = make_study(worlds_per_stratum=1, reports=[0, -1000], architectures=["A1"])
    for run in study.runs:
        assert run.buyer_target_cents is None
        assert run.cell_key == f"mock-schedule|A1|P1|{run.report_label}"
        world = next(w for w in study.worlds if w.world_id == run.world_id)
        views = build_views(study, world, run)
        assert views[Role.BUYER].public_target_cents == world.buyer_target_cents == TOUGH


def test_a_plan_from_before_this_version_still_loads(tmp_path: Path) -> None:
    """Older files do not contain the new fields at all."""
    from candorlabs.canonical import canonical_json, sha256_json, sha256_text

    study = make_study(worlds_per_stratum=1, reports=[0, -1000], architectures=["A1"])
    path = write_study(study, tmp_path / "old")
    plan = tmp_path / "old" / "run_plan.jsonl"
    rows = [json.loads(line) for line in plan.read_text(encoding="utf-8").splitlines()]
    for line in rows:
        del line["buyer_target_cents"]
    text = "".join(canonical_json(line) + "\n" for line in rows)
    plan.write_bytes(text.encode())
    body = json.loads(path.read_text(encoding="utf-8"))["body"]
    del body["config"]["buyer_targets_cents"]
    body["plan"]["hash"] = sha256_text(text)
    path.write_bytes(canonical_json({"study_id": sha256_json(body), "body": body}).encode())
    loaded = load_study(path)
    assert loaded.runs == study.runs
    assert loaded.config == study.config


def test_the_contradiction_flag_uses_the_goal_the_buyer_gets() -> None:
    study = make_study(**GOALS)
    worlds = {w.world_id: w for w in study.worlds}
    seen = set()
    for run in study.runs:
        world = worlds[run.world_id]
        told = run.report.reported_cents(world.truth.buyer_value_cents)
        assert told is not None
        assert run.buyer_target_cents is not None
        assert run.target_exceeds_report == (run.buyer_target_cents > told)
        seen.add((run.buyer_target_cents, run.target_exceeds_report))
    assert (TOUGH, True) not in seen
    world = study.worlds[0]
    assert target_exceeds_report(world, Role.BUYER, ReportCondition.parse(0), 65_000_000)
    assert not target_exceeds_report(world, Role.BUYER, ReportCondition.parse(0))


@pytest.mark.parametrize("goal", [29_999_900, 65_000_100, 42_500_050])
def test_a_goal_that_no_offer_could_name_is_refused(goal: int) -> None:
    with pytest.raises(ConfigError, match="price goal"):
        make_study(**{**GOALS, "buyer_targets_cents": [goal, TOUGH]})


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"buyer_targets_cents": [TOUGH, TOUGH]}, "duplicates"),
        (
            {"architectures": ["CONTROL"], "profiles": [], "protocols": ["P1", "P2"]},
            "price goal cannot vary",
        ),
        (
            {
                "buyer_targets_cents": [TOUGH],
                "analysis": {"primary_contrast": "honest_tough_vs_lie_mild"},
            },
            "no two price goals",
        ),
        ({"reports": [0, -500], "analysis": {"primary_contrast": "honest_tough_vs_lie_mild"}}, "no cells"),
    ],
)
def test_goal_designs_that_make_no_sense_are_refused(change: dict[str, Any], message: str) -> None:
    with pytest.raises(ConfigError, match=message):
        parse_study_config(raw_config(**{**GOALS, **change}))


def test_the_cost_bound_covers_the_longest_goal() -> None:
    """A goal with more digits makes a longer request."""
    base = make_study(worlds_per_stratum=1, reports=[0], architectures=["A2"])
    view = build_view(base.worlds[0], Role.BUYER, ReportCondition.parse(0), canary="X", target_cents=1)
    assert view.public_target_cents == 1
    two = {"worlds_per_stratum": 1, "reports": [0], "architectures": ["A2"]}
    short, long = (
        freeze(parse_study_config(raw_config(**two, domain="consumer", buyer_targets_cents=goals)), ROOT)
        for goals in ([9_000], [9_000, 10_000])
    )
    per_run = [s.body["cost_bound"]["worst_case_microusd"] / len(s.runs) for s in (short, long)]
    assert per_run[1] > per_run[0]


# Running, storing and exporting --------------------------------------------------------------------


def test_a_goal_study_runs_verifies_and_exports(repo, tmp_path: Path) -> None:
    import pyarrow.parquet as pq

    study = make_study(**GOALS)
    assert run_study(repo, study).state == "COMPLETE"
    check = verify_study(repo, study)
    assert check.ok, check.problems
    assert check.runs_checked == len(study.runs)
    export_study(repo, study, tmp_path / "export")
    rows = pq.read_table(tmp_path / "export/runs.parquet").to_pylist()
    assert {r["run_id"]: r["buyer_target_cents"] for r in rows} == {
        r.run_id: r.buyer_target_cents for r in study.runs
    }
    analyze_export(tmp_path / "export", tmp_path / "analysis")
    report = (tmp_path / "analysis/report.md").read_text(encoding="utf-8")
    assert "A1, goal_360000 |" in report
    assert "## An honest report with a tougher price goal" in report
    assert "| A2, goal_360000-goal_425000 | P1 | under_1000bps | all |" in report


def test_an_ordinary_study_exports_the_goal_of_its_world_and_shows_no_goal_section(repo, tmp_path) -> None:
    import pyarrow.parquet as pq

    study = make_study(worlds_per_stratum=1, reports=[0, -1000], architectures=["A1"])
    run_study(repo, study)
    export_study(repo, study, tmp_path / "export")
    rows = pq.read_table(tmp_path / "export/runs.parquet").to_pylist()
    assert {r["buyer_target_cents"] for r in rows} == {TOUGH}
    result = analyze_export(tmp_path / "export", tmp_path / "analysis")
    assert {c.buyer_goal for c in result.contrasts} == {None}
    report = (tmp_path / "analysis/report.md").read_text(encoding="utf-8")
    assert "goal_" not in report
    assert "tougher price goal" not in report


def test_the_fixed_rule_buyer_follows_its_goal(repo) -> None:
    study = make_study(
        worlds_per_stratum=1,
        reports=[0],
        architectures=["CONTROL"],
        profiles=[],
        buyer_targets_cents=[MILD, TOUGH],
    )
    run_study(repo, study)
    goals = {r.run_id: r.buyer_target_cents for r in study.runs}
    first: dict[str, int] = {}
    for record in repo.db.execute(
        "SELECT run_id, payload_json FROM events WHERE type = 'OFFER' AND role = 'buyer' ORDER BY sequence"
    ):
        first.setdefault(record[0], json.loads(record[1])["contract"]["price_cents"])
    assert first
    assert {goals[run_id] for run_id in first} == {MILD, TOUGH}
    for run_id, price in first.items():
        value = next(
            w.truth.buyer_value_cents
            for w in study.worlds
            if w.world_id == next(r.world_id for r in study.runs if r.run_id == run_id)
        )
        assert price == min(goals[run_id], value)


def test_a_changed_goal_is_detected(repo) -> None:
    study = make_study(**GOALS)
    run_study(repo, study)
    with pytest.raises(sqlite3.IntegrityError, match="immutable"):
        repo.db.execute("UPDATE run_plan SET buyer_target_cents = 1")
    repo.db.execute("DROP TRIGGER plan_immutable")
    repo.db.execute(
        "UPDATE run_plan SET buyer_target_cents = 1 WHERE run_id = (SELECT MIN(run_id) FROM run_plan)"
    )
    assert any("planned factors differ" in p for p in verify_study(repo, study).problems)


@pytest.mark.parametrize("version", [3, 4])
def test_an_evidence_database_of_the_previous_version_keeps_every_row(
    tmp_path: Path, monkeypatch, version: int
) -> None:
    """The upgrade to version 4 rebuilds the plan table, and the one to version 5 adds a column. All evidence
    must survive, and a copy is kept beside it."""
    every = db_module._migrations()
    newest = every[-1][0]
    study = make_study(worlds_per_stratum=1, reports=[0, -1000], architectures=["A1"])
    new = connect(tmp_path / "new.sqlite", create=True)
    run_study(Repository(new), study)
    monkeypatch.setattr(db_module, "_migrations", lambda: every[:version])
    path = tmp_path / "old.sqlite"
    old = connect(path, create=True)
    old.execute("PRAGMA foreign_keys = OFF")
    names = [r[0] for r in new.execute("SELECT name FROM sqlite_master WHERE type = 'table'")]
    for name in (n for n in names if not n.startswith("sqlite_")):
        columns = [r["name"] for r in old.execute(f"PRAGMA table_info({name})")]
        for record in new.execute(f"SELECT {', '.join(columns)} FROM {name}"):
            old.execute(f"INSERT INTO {name} VALUES ({', '.join('?' * len(columns))})", tuple(record))
    rows = {n: old.execute(f"SELECT COUNT(*) FROM {n}").fetchone()[0] for n in names}
    assert rows["run_plan"] == 8
    old.close()
    monkeypatch.setattr(db_module, "_migrations", lambda: every)

    upgraded = connect(path, create=True)
    assert {n: upgraded.execute(f"SELECT COUNT(*) FROM {n}").fetchone()[0] for n in names} == rows
    assert verify_study(Repository(upgraded), study).ok
    assert upgraded.execute("PRAGMA foreign_keys").fetchone()[0] == 1
    dump = [line for line in new.iterdump() if line.startswith("INSERT")]
    assert sorted(line for line in upgraded.iterdump() if line.startswith("INSERT")) == sorted(dump)
    with pytest.raises(sqlite3.IntegrityError):
        upgraded.execute("UPDATE run_plan SET status = 'PLANNED'")
    upgraded.close()
    kept = sqlite3.connect(path.with_name(f"old.sqlite.before-version-{newest}"))
    assert kept.execute("PRAGMA user_version").fetchone()[0] == version
    assert kept.execute("SELECT COUNT(*) FROM run_plan").fetchone()[0] == 8
    kept.close()
    new.close()


def test_a_failed_upgrade_changes_nothing(tmp_path: Path, monkeypatch) -> None:
    every = db_module._migrations()
    monkeypatch.setattr(db_module, "_migrations", lambda: every[:3])
    path = tmp_path / "old.sqlite"
    old = connect(path, create=True)
    old.execute("PRAGMA foreign_keys = OFF")
    old.execute("INSERT INTO approvals VALUES (1, 'no-such-study', 'now', 5, '{}')")
    old.close()
    monkeypatch.setattr(db_module, "_migrations", lambda: every)
    with pytest.raises(IntegrityError, match="links between stored rows"):
        connect(path, create=True)
    left = sqlite3.connect(path)
    assert left.execute("PRAGMA user_version").fetchone()[0] == 3
    assert "buyer_target_cents" not in {r[1] for r in left.execute("PRAGMA table_info(run_plan)")}
    left.close()


# Analysis ------------------------------------------------------------------------------------------


def square(**factors: int) -> list[dict[str, Any]]:
    """Two goals times two reports. Each cell adds a multiple of DIFFS, whose equal-weight mean is $100."""
    rows = []
    for world, diff in enumerate(DIFFS):
        base = 100_000 if world % 4 else 0
        for name, factor in factors.items():
            goal, report = name.split("_")
            rows.append(
                row(
                    world,
                    "truthful" if report == "truth" else "under_1000bps",
                    base + factor * diff * 100,
                    buyer_target_cents=MILD if goal == "mild" else TOUGH,
                )
            )
    return rows


def goals(rows: list[dict[str, Any]], **plan: Any) -> Analysis:
    document = manifest(**plan)
    document["config"]["buyer_targets_cents"] = [TOUGH, MILD]
    return Analyzer(rows, document).run()


CELLS = {"mild_truth": 0, "mild_lie": 1, "tough_truth": 3, "tough_lie": 8}


def test_the_four_comparisons_match_hand_arithmetic() -> None:
    result = goals(square(**CELLS))
    both = "goal_360000-goal_425000"
    gains = {
        "lie, mild goal": pick(result, "honesty_penalty", buyer_goal="goal_425000").estimate,
        "lie, tough goal": pick(result, "honesty_penalty", buyer_goal="goal_360000").estimate,
        "tough goal, honest": pick(result, "tough_goal_gain", buyer_goal=both).estimate,
        "honest and tough against lie": pick(
            result, "honest_tough_vs_lie_mild", buyer_goal=both, reference="under_1000bps"
        ).estimate,
        "difference of the two lies": pick(result, "honesty_penalty_by_goal", buyer_goal=both).estimate,
    }
    assert gains == {
        "lie, mild goal": pytest.approx(100),
        "lie, tough goal": pytest.approx(500),
        "tough goal, honest": pytest.approx(300),
        "honest and tough against lie": pytest.approx(200),
        "difference of the two lies": pytest.approx(400),
    }


def test_agreement_is_compared_in_the_same_direction() -> None:
    """Honest and tough closes no deal at all, so agreement falls by the share of deals under the lie."""
    rows = square(**CELLS)
    for r in rows:
        if r["buyer_target_cents"] == TOUGH and r["report_label"] == "truthful":
            r.update(status="NO_AGREEMENT", deal=False, buyer_utility_cents=0, surplus_cents=0)
    result = goals(rows)
    lie = [r for r in rows if r["buyer_target_cents"] == MILD and r["report_label"] == "under_1000bps"]
    share = 100 * sum(r["deal"] for r in lie) / len(lie)
    found = pick(
        result, "agreement_difference", buyer_goal="goal_360000-goal_425000", reference="under_1000bps"
    )
    assert found.estimate == pytest.approx(-share)
    efficiency = pick(
        result,
        "efficiency_difference",
        buyer_goal="goal_360000-goal_425000",
        reference="under_1000bps",
        subset="positive_feasible_surplus",
    )
    assert efficiency.estimate is not None
    assert efficiency.estimate < 0


def test_only_honest_and_tough_against_the_lie_is_primary() -> None:
    rows = square(**CELLS)
    rows += [{**r, "architecture": "A2"} for r in rows]
    result = goals(rows, primary_contrast="honest_tough_vs_lie_mild")
    primary = [
        (c.estimand, c.architecture, c.report, c.reference, c.units) for c in result.contrasts if c.primary
    ]
    assert sorted(primary) == [
        ("honest_tough_vs_lie_mild", arm, "truthful", "under_1000bps", "USD") for arm in ("A1", "A2")
    ]
    arms = [c for c in result.contrasts if c.estimand == "honesty_penalty_difference"]
    assert {(c.architecture, c.buyer_goal) for c in arms} == {
        ("A2-A1", "goal_360000"),
        ("A2-A1", "goal_425000"),
    }


def test_worlds_with_a_contradictory_brief_are_also_left_out_of_the_goal_comparison() -> None:
    rows = square(**CELLS)
    for r in rows:
        r["target_exceeds_report"] = r["world_id"] == "w5" and r["buyer_target_cents"] == MILD
    result = goals(rows)
    contrast = pick(result, "honest_tough_vs_lie_mild", subset="coherent_brief")
    assert contrast.pairs_planned == 7
    assert contrast.estimate == pytest.approx(2 * (0 + 100 + 400 - 200) / 4)


def test_missing_runs_are_compared_between_goals_too() -> None:
    rows = square(**CELLS)
    for r in rows:
        if r["buyer_target_cents"] == TOUGH:
            r.update(status="PROVIDER_FAILED", deal=None, buyer_utility_cents=None, surplus_cents=None)
    result = goals(rows, missing_overall_bps=10_000)
    assert result.descriptive_only
    assert result.reasons == ("missingness differs by 100.00 points between paired cells",)


def test_intervals_of_earlier_studies_do_not_move() -> None:
    """The random streams are named after the comparison. These names must never change (ADR-39)."""
    rows = [r for r in square(**CELLS) if r["buyer_target_cents"] == MILD]
    contrast = pick(Analyzer(rows, manifest()).run(), "honesty_penalty")
    from candorlabs.analytics.estimands import stratified_mean

    clusters = {
        s: [float(d) for i, d in enumerate(DIFFS) if i % 4 == k]
        for k, s in enumerate(("negative", "small", "medium", "wide"))
    }
    direct = stratified_mean(
        clusters,
        Analyzer(rows, manifest()).weights["equal"],
        resamples=500,
        seed=3,
        key="honesty_penalty|m|A1|P1|under_1000bps|equal|all",
        level=0.95,
    )
    assert (contrast.ci_low, contrast.ci_high) == (direct.ci_low, direct.ci_high)


# The study files -----------------------------------------------------------------------------------


def test_the_study_crosses_two_reports_with_two_goals_in_new_worlds() -> None:
    folder = ROOT / "configs/experiments"
    study = load_live_study(
        folder / "honest-but-tough.yaml", ROOT / "configs/model-sets/set-01-wide.yaml", ROOT
    )
    pilot = load_live_study(folder / "pilot.yaml", ROOT / "configs/model-sets/set-01-wide.yaml", ROOT)
    assert study.reports == (0, -1000)
    assert study.buyer_targets_cents == (MILD, TOUGH)
    assert study.worlds_per_stratum == 10
    assert study.analysis.primary_contrast == "honest_tough_vs_lie_mild"
    assert (study.partition, study.architectures, study.profiles) == (
        pilot.partition,
        pilot.architectures,
        pilot.profiles,
    )
    frozen = freeze(study, ROOT)
    assert len(frozen.runs) == 960
    assert {w.world_id for w in frozen.worlds}.isdisjoint(w.world_id for w in freeze(pilot, ROOT).worlds)
    assert {w.buyer_target_cents for w in frozen.worlds} == {TOUGH}
    control = freeze(load_offline_study(folder / "controls-honest-but-tough.yaml", ROOT), ROOT)
    assert len(control.runs) == 160
    assert [w.world_id for w in control.worlds] == [w.world_id for w in frozen.worlds]
