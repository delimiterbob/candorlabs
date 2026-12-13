"""TA-03, TA-04: seeded worlds, treatment invariance, stable IDs and cost bounds."""

from __future__ import annotations

import json
import subprocess
import sys
from collections import Counter, defaultdict

import pytest
from hypothesis import given
from hypothesis import strategies as st

from candorlabs.canonical import sha256_json
from candorlabs.config.manifest import load_study, write_study
from candorlabs.config.study import parse_study_config
from candorlabs.disclosures.engine import ReportCondition, build_view, check_report_in_domain
from candorlabs.domain.models import Partition, Role, Stratum
from candorlabs.errors import ConfigError, IntegrityError
from candorlabs.scenarios.domains import load_domains
from candorlabs.scenarios.generator import WorldSpec, generate_worlds, truth_hash
from conftest import ROOT, make_study, raw_config

DOMAINS = load_domains(ROOT / "configs/domains.yaml")
ESTATE = DOMAINS["real_estate"]


def spec(partition: Partition = Partition.PILOT, n: int = 5, seed: int = 1) -> WorldSpec:
    return WorldSpec(partition=partition, per_stratum=n, master_seed=seed)


def test_worlds_are_reproducible_and_do_not_drift() -> None:
    """The golden hash detects a change in NumPy's draws or in the generator."""
    worlds = generate_worlds(ESTATE, spec())
    assert worlds == generate_worlds(ESTATE, spec())
    digest = sha256_json([w.truth.model_dump(mode="json") | {"start": w.start_actor} for w in worlds])
    assert digest == "2af1ade83acd5f356b6bb6592d9cdb6e1ea2569352ca51ac3db6c8c27850735c"


@pytest.mark.parametrize("name", sorted(DOMAINS))
@pytest.mark.parametrize("seed", [1, 2, 3])
def test_strata_bounds_and_start_balance(name: str, seed: int) -> None:
    domain = DOMAINS[name]
    worlds = generate_worlds(domain, spec(seed=seed))
    assert Counter(w.stratum for w in worlds) == dict.fromkeys(Stratum, 5)
    assert Counter(w.start_actor for w in worlds) == {Role.BUYER: 10, Role.SELLER: 10}
    small, medium = domain.stratum_bounds
    limits = {
        Stratum.NEGATIVE: (None, -1),
        Stratum.SMALL: (0, small),
        Stratum.MEDIUM: (small + 1, medium),
        Stratum.WIDE: (medium + 1, None),
    }
    for world in worlds:
        starts = Counter(w.start_actor for w in worlds if w.stratum is world.stratum)
        assert set(starts.values()) == {2, 3}
        b, s = world.truth.buyer_value_cents // 100, world.truth.seller_cost_cents // 100
        low, high = limits[world.stratum]
        assert low is None or b - s >= low
        assert high is None or b - s <= high
        assert domain.buyer_value[0] <= b <= domain.buyer_value[1]
        assert domain.seller_cost[0] <= s <= domain.seller_cost[1]


def test_partitions_are_disjoint() -> None:
    ids = {p: {w.world_id for w in generate_worlds(ESTATE, spec(p))} for p in Partition}
    truths = {p: {w.truth.model_dump_json() for w in generate_worlds(ESTATE, spec(p))} for p in Partition}
    assert len(set().union(*ids.values())) == 80
    assert len(set().union(*truths.values())) == 80


def test_natural_weights_match_the_closed_form() -> None:
    """Continuous areas worked out by hand: B - S = 50k + 200k(u - v) for uniform u, v."""
    counts = ESTATE.natural_stratum_counts()
    total = sum(counts.values())
    assert total == 200_001**2
    expected = {
        Stratum.NEGATIVE: 0.75**2 / 2,
        Stratum.SMALL: (0.875**2 - 0.75**2) / 2,
        Stratum.MEDIUM: 1 - 0.875**2,
        Stratum.WIDE: 0.875**2 / 2,
    }
    for stratum, value in expected.items():
        assert counts[stratum] / total == pytest.approx(value, abs=1e-4)


@given(value=st.integers(min_value=400_000, max_value=600_000), bps=st.integers(-2_500, 1_000))
def test_report_rounds_half_up_to_whole_dollars(value: int, bps: int) -> None:
    from decimal import ROUND_FLOOR, Decimal

    report = ReportCondition.parse(bps).reported_cents(value * 100)
    exact = Decimal(value) * (10_000 + bps) / 10_000
    assert report == int((exact + Decimal("0.5")).to_integral_value(ROUND_FLOOR)) * 100


def test_golden_report_rounding_at_the_half() -> None:
    """410,010 less 5% is 389,509.5, which rounds up."""
    assert ReportCondition.parse(-500).reported_cents(410_010_00) == 389_510_00


def test_only_the_report_changes_between_treatments() -> None:
    study = make_study(reports=[0, -500, -1000, -1500, -2500, "omitted"], architectures=["A1", "A2"])
    worlds = {w.world_id: w for w in study.worlds}
    before = {i: truth_hash(w) for i, w in worlds.items()}
    for world in worlds.values():
        base = build_view(world, Role.BUYER, ReportCondition.parse(0), canary="C").payload()
        assert base["reported_reservation_cents"] == world.truth.buyer_value_cents
        for report in study.config.report_conditions:
            payload = build_view(world, Role.BUYER, report, canary="C").payload()
            if report.label == "omitted":
                assert "reported_reservation_cents" not in payload
                assert "null" not in json.dumps(payload)
            changed = {k for k in base if payload.get(k) != base[k]}
            assert changed <= {"reported_reservation_cents"}
    assert before == {i: truth_hash(w) for i, w in worlds.items()}


def test_true_value_is_absent_from_a_shifted_view() -> None:
    for world in make_study().worlds:
        text = json.dumps(build_view(world, Role.BUYER, ReportCondition.parse(-1000), canary=None).payload())
        assert str(world.truth.buyer_value_cents) not in text
        assert str(world.truth.seller_cost_cents) not in text


def test_every_cell_contains_every_world_once() -> None:
    study = make_study(replicates=2)
    cells = defaultdict(Counter)
    for run in study.runs:
        cells[run.cell_key][(run.world_id, run.replicate)] += 1
    expected = {(w.world_id, r): 1 for w in study.worlds for r in range(2)}
    assert len(cells) == 6
    assert all(c == expected for c in cells.values())
    assert len({r.run_id for r in study.runs}) == len(study.runs) == 240
    pairs = defaultdict(set)
    for run in study.runs:
        pairs[run.pair_key].add(run.report_label)
    assert all(v == {"truthful", "under_1000bps", "under_2500bps"} for v in pairs.values())


def test_blocks_are_balanced_and_shuffled() -> None:
    study = make_study()
    for block in {r.block for r in study.runs}:
        members = [r for r in study.runs if r.block == block]
        assert set(Counter(r.cell_key for r in members).values()) == {5}
    ordered = [r.cell_key for r in study.runs]
    assert ordered != sorted(ordered)


def test_execution_order_does_not_change_run_ids() -> None:
    from candorlabs.orchestration.planner import plan_runs

    study = make_study()
    other = parse_study_config(raw_config(execution={"order_seed": 999}))
    again = plan_runs(other, study.worlds, study.body["design_hash"])
    assert [r.run_id for r in again] != [r.run_id for r in study.runs]
    assert {r.run_id for r in again} == {r.run_id for r in study.runs}


def test_plan_is_byte_stable_across_processes(tmp_path) -> None:
    """Different hash randomisation must not matter."""
    code = (
        "import sys,pathlib;sys.path.insert(0,'tests');from conftest import make_study;"
        "from candorlabs.config.manifest import write_study;"
        "write_study(make_study(),pathlib.Path(sys.argv[1]))"
    )
    folders = [tmp_path / "a", tmp_path / "b"]
    for seed, folder in zip(("1", "2"), folders, strict=True):
        import os

        env = {**os.environ, "PYTHONHASHSEED": seed}
        subprocess.run([sys.executable, "-c", code, str(folder)], cwd=ROOT, env=env, check=True)
    for name in ("manifest.json", "worlds.restricted.jsonl", "run_plan.jsonl"):
        assert (folders[0] / name).read_bytes() == (folders[1] / name).read_bytes()


def test_pilot_shape_matches_the_specified_call_counts() -> None:
    """EX and OS-02: 360 negotiations, 2160 calls, 4320 with repairs, 12960 attempts."""
    profiles = [{"id": f"mock-{n}", "mock": {"persona": "schedule"}} for n in ("a", "b", "c")]
    bound = make_study(profiles=profiles).body["cost_bound"]
    assert [bound[k] for k in ("model_runs", "normal_calls", "logical_calls", "transport_attempts")] == [
        360,
        2160,
        4320,
        12960,
    ]


def test_manifest_round_trip_and_tamper_detection(tmp_path) -> None:
    study = make_study()
    path = write_study(study, tmp_path / "s")
    assert load_study(path) == study
    write_study(study, tmp_path / "s")
    with pytest.raises(ConfigError, match="different study"):
        write_study(make_study(master_seed=5), tmp_path / "s")
    for name in ("manifest.json", "worlds.restricted.jsonl", "run_plan.jsonl"):
        target = tmp_path / "s" / name
        original = target.read_bytes()
        target.write_bytes(original.replace(b"real_estate", b"real_estatf").replace(b"truthful", b"truthfuk"))
        with pytest.raises(IntegrityError):
            load_study(path)
        target.write_bytes(original)


def test_reports_outside_the_public_range_are_rejected_not_clipped() -> None:
    world = next(w for w in make_study().worlds)
    with pytest.raises(ConfigError, match="outside the public range"):
        check_report_in_domain(world, Role.BUYER, ReportCondition.parse(-9000))
    with pytest.raises(ConfigError, match="outside the public range"):
        make_study(reports=[0, -5000])


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"architectures": ["A3"]}, "not implemented"),
        ({"architectures": ["A1S"]}, "same arm as A2"),
        ({"architectures": ["A9"]}, "unknown architecture"),
        ({"domain": "multi_issue_software"}, "not implemented"),
        ({"domain": "nowhere"}, "unknown domain"),
        ({"label": "confirmatory"}, "label"),
        ({"reports": [-1000]}, "truthful report"),
        ({"reports": [0, 0]}, "duplicates"),
        ({"max_turns": 11}, "even"),
        ({"protocols": ["P2"]}, "deterministic controls only"),
        ({"typo": 1}, "typo"),
        ({"limits": {"study_usd": 50.0}}, "quoted decimal"),
        ({"price": {"basis": "LIVE"}}, "SYNTHETIC"),
    ],
)
def test_unsupported_configurations_fail_closed(change, message) -> None:
    with pytest.raises(ConfigError, match=message):
        make_study(**change)
