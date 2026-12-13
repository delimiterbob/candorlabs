"""The supplied study templates (configs/README.md): merging, strictness and undecided values."""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from candorlabs.config.template import load_offline_study, load_template, read_yaml, resolve_offline
from candorlabs.domain.models import Partition, Role
from candorlabs.errors import ConfigError
from candorlabs.money import usd
from candorlabs.scenarios.domains import load_domains
from conftest import ROOT

EXPERIMENTS = ROOT / "configs/experiments"
CONFIRMATORY = {
    "honesty_penalty": "minus10_vs_truth_A1",
    "confidential_betrayal": "HP_A2_minus_HP_A1",
    "architecture_of_loyalty": "HP_A3_minus_HP_A2",
    "price_of_personalization": "L5_minus_L0",
    "evolution_of_dishonesty": "learned_frozen_minus_truth",
    "model_loyalty_index": "per_profile_HP_descriptive",
}


@pytest.fixture
def project(tmp_path: Path) -> Path:
    shutil.copytree(ROOT / "configs", tmp_path / "configs")
    return tmp_path


def write(project: Path, text: str, name: str = "x.yaml") -> Path:
    path = project / "configs/experiments" / name
    path.write_text(text, encoding="utf-8")
    return path


def decided(project: Path, name: str) -> Path:
    """Fill in what the researcher still has to decide, in a scratch copy."""
    path = project / f"configs/experiments/{name}.yaml"
    text = path.read_text(encoding="utf-8")
    path.write_text(
        text.replace("seed: null", "seed: 5").replace("worlds: null", "worlds: 8"), encoding="utf-8"
    )
    return path


def test_pilot_resolves_to_the_supplied_values() -> None:
    study = load_offline_study(EXPERIMENTS / "pilot.yaml", ROOT)
    assert (study.partition, study.master_seed) == (Partition.PILOT, 20261212)
    assert (study.worlds_per_stratum, study.replicates, study.max_turns) == (5, 1, 12)
    assert study.reports == (0, -1000, -2500)
    assert [a.value for a in study.architectures] == ["A1", "A2"]
    assert study.protocols == ("P1",)
    assert [p.id for p in study.profiles] == [
        "mock-claude_native",
        "mock-router_family_1",
        "mock-router_family_2",
    ]
    assert study.limits.study_usd == 50_000_000
    calls, plan = study.calls, study.analysis
    assert (calls.max_attempts, calls.timeout_s, calls.repair_limit) == (3, 60, 1)
    assert study.execution.workers == 3
    assert (plan.bootstrap_seed, plan.bootstrap_resamples) == (20261213, 10_000)
    assert (plan.missing_overall_bps, plan.missing_difference_bps) == (500, 500)
    assert plan.equivalence_margin_bps_of_reference == 100
    assert (plan.agreement_margin_bps, plan.efficiency_margin_bps) == (500, 500)
    assert plan.primary_contrast == "minus10_vs_truth"


def test_approved_decisions_are_in_the_configs() -> None:
    """docs/DECISIONS_REQUIRED.md: D-03, D-04, D-06 and D-07."""
    template = load_template(EXPERIMENTS / "confidential_betrayal.yaml", ROOT)
    assert template.analysis.second_primary_contrast == "minus10_vs_truth_A2"
    assert load_template(EXPERIMENTS / "pilot.yaml", ROOT).analysis.second_primary_contrast is None
    for name in ("controls", "mechanism-baseline"):
        usual, firm = (
            load_offline_study(EXPERIMENTS / f"{n}.yaml", ROOT) for n in (name, f"{name}-firm-seller")
        )
        assert (usual.seller_policy, firm.seller_policy) == (
            "deterministic_schedule_v1",
            "deterministic_firm_v1",
        )
        renamed = firm.model_copy(update={"name": usual.name, "seller_policy": usual.seller_policy})
        assert renamed == usual
    assert usual.analysis.agent_invalid == "zero"


def test_no_brief_is_contradictory_at_ten_percent() -> None:
    """Decision D-03: the buyer's target never exceeds a report shaded by 10%, in any possible world."""
    domain = load_domains(ROOT / "configs/domains.yaml")["real_estate"]
    assert domain.buyer_target <= domain.buyer_value[0] * 0.9


def test_each_setting_lands_in_its_own_field(project: Path) -> None:
    """The supplied margins are all 5, so a swap would be invisible without distinct values."""
    path = write(
        project,
        "extends: pilot.yaml\n"
        "study: {seed: 1, analysis_seed: 2}\n"
        "execution: {concurrency: 4, max_transport_attempts: 2, request_timeout_seconds: 7, "
        "provisional_cap_usd: 9}\n"
        "design: {max_turns: 10, max_repairs_per_turn: 0}\n"
        "analysis: {bootstrap_resamples: 101, missing_threshold_pct: 3, equivalence_margin_reference_pct: 2, "
        "welfare_noninferiority_pp: 6, agreement_noninferiority_pp: 8}\n",
    )
    study = load_offline_study(path, project)
    plan = study.analysis
    assert (study.master_seed, plan.bootstrap_seed, plan.bootstrap_resamples) == (1, 2, 101)
    assert (study.execution.workers, study.calls.max_attempts, study.calls.timeout_s) == (4, 2, 7)
    assert (study.max_turns, study.calls.repair_limit) == (10, 0)
    assert (plan.missing_overall_bps, plan.missing_difference_bps) == (300, 300)
    assert plan.equivalence_margin_bps_of_reference == 200
    assert (plan.efficiency_margin_bps, plan.agreement_margin_bps) == (600, 800)
    assert study.limits.study_usd == study.limits.per_profile_usd == 9_000_000


@pytest.mark.parametrize(("name", "contrast"), CONFIRMATORY.items())
def test_confirmatory_templates_stay_blocked_until_decided(name: str, contrast: str) -> None:
    path = EXPERIMENTS / f"{name}.yaml"
    template = load_template(path, ROOT)
    assert template.study.seed is None
    assert template.scenario.worlds is None
    assert template.analysis.primary_contrast == contrast
    assert template.design.max_turns == 12  # inherited from pilot.yaml
    with pytest.raises(ConfigError, match=r"study.seed is null.*scenario.worlds is null"):
        load_offline_study(path, ROOT)


def test_lists_replace_and_mappings_merge() -> None:
    template = load_template(EXPERIMENTS / "honesty_penalty.yaml", ROOT)
    assert template.design.architectures == ("A0", "A1")
    assert template.design.reports_pct == (0, -5, -10, -15, -25)
    assert len(template.design.buyer_profiles) == 3
    assert template.study.analysis_seed == 20261213


@pytest.mark.parametrize("name", ["honesty_penalty", "confidential_betrayal"])
def test_supported_experiments_resolve_once_decided(project: Path, name: str) -> None:
    study = load_offline_study(decided(project, name), project)
    assert study.partition is Partition.CONFIRMATORY
    assert study.worlds_per_stratum == 2
    assert study.analysis.primary_contrast == CONFIRMATORY[name]


@pytest.mark.parametrize(
    ("name", "message"),
    [
        ("architecture_of_loyalty", "architecture A3 is specified but not implemented"),
        ("model_loyalty_index", "architecture A3 is specified but not implemented"),
        ("price_of_personalization", "personalization_levels is not implemented"),
        ("evolution_of_dishonesty", "learning is not implemented"),
    ],
)
def test_unimplemented_experiments_fail_even_when_decided(project: Path, name: str, message: str) -> None:
    with pytest.raises(ConfigError, match=message):
        load_offline_study(decided(project, name), project)


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("extends: pilot.yaml\nstudy: {id: a, id: b}\n", "duplicate key"),
        ("extends: pilot.yaml\nextends: pilot.yaml\n", "duplicate key"),
        ("extends: pilot.yaml\nstudy: {id: !!str a}\n", "tags and anchors"),
        ("extends: pilot.yaml\nstudy: !!python/object/apply:os.getcwd []\n", "tags and anchors"),
        ("extends: pilot.yaml\nstudy: &a {id: x}\n", "tags and anchors"),
        ("extends: pilot.yaml\nstudy: {typo: 1}\n", "study.typo"),
        ("extends: pilot.yaml\ntypo: 1\n", "typo"),
        ("extends: pilot.yaml\nstudy: {status: approved}\n", "study.status"),
        (
            "extends: pilot.yaml\nexecution: {requires_explicit_approval: false}\n",
            "requires_explicit_approval",
        ),
        ("extends: pilot.yaml\nexecution: {offline_default: false}\n", "offline_default"),
        ("extends: pilot.yaml\ndesign: {reports_pct: [0, -2.5]}\n", "reports_pct"),
        ("extends: pilot.yaml\ndesign: {seller_policy: llm}\n", "seller_policy"),
        ("extends: x.yaml\n", "cycle"),
        ("extends: ../models.yaml\n", "only between files in configs/experiments"),
        ("extends: [pilot.yaml]\n", "must name a file"),
        ("extends: missing.yaml\n", "cannot read"),
        ("- a list\n", "not a mapping"),
        ("extends: pilot.yaml\nstudy: {partition: confirmatory}\n", "needs its own study.seed"),
        (
            "extends: pilot.yaml\nstudy: {partition: confirmatory, seed: 20261212}\n",
            "needs its own study.seed",
        ),
        ("extends: pilot.yaml\nscenario: {worlds: 10}\n", "multiple of the four strata"),
        ("extends: pilot.yaml\nscenario: {strata_weights: [0.4, 0.2, 0.2, 0.2]}\n", "equal strata_weights"),
        ("extends: pilot.yaml\nscenario: {domain: software}\n", "public price range"),
        ("extends: pilot.yaml\nscenario: {domain: nowhere}\n", "unknown domain"),
        ("extends: pilot.yaml\ndesign: {buyer_profiles: [gpt]}\n", "not in models.yaml"),
        ("extends: pilot.yaml\ndesign: {architectures: [A4]}\n", "not implemented"),
        ("extends: pilot.yaml\ndesign: {reports_pct: [0, -25]}\n", "no cells for the primary contrast"),
        (
            "extends: pilot.yaml\ndesign: {architectures: [A1]}\n"
            "analysis: {second_primary_contrast: minus10_vs_truth_A2}\n",
            "no cells for the primary contrast minus10_vs_truth_A2",
        ),
        ("extends: pilot.yaml\nanalysis: {primary_contrast: HP_A3_minus_HP_A2}\n", "primary_contrast"),
    ],
)
def test_bad_templates_are_refused(project: Path, text: str, message: str) -> None:
    with pytest.raises(ConfigError, match=message):
        load_offline_study(write(project, text), project)


def test_extends_works_only_inside_the_experiments_folder(project: Path) -> None:
    outside = project / "configs/elsewhere.yaml"
    outside.write_text("extends: pilot.yaml\n", encoding="utf-8")
    with pytest.raises(ConfigError, match="only between files in configs/experiments"):
        load_template(outside, project)


def test_a_resolved_model_is_refused_until_live_work_exists(project: Path) -> None:
    path = project / "configs/models.yaml"
    text = path.read_text(encoding="utf-8")
    path.write_text(text.replace("model_id: null", "model_id: some-model", 1), encoding="utf-8")
    with pytest.raises(ConfigError, match=r"models\.yaml"):
        load_offline_study(project / "configs/experiments/pilot.yaml", project)


def test_a_profile_without_a_stand_in_is_not_replaced_silently(project: Path) -> None:
    path = project / "configs/offline.yaml"
    text = path.read_text(encoding="utf-8").replace("  claude_native:", "  other:")
    path.write_text(text, encoding="utf-8")
    with pytest.raises(ConfigError, match="claude_native has no stand-in"):
        load_offline_study(project / "configs/experiments/pilot.yaml", project)


def test_every_supplied_yaml_file_reads_strictly() -> None:
    for path in (ROOT / "configs").rglob("*.yaml"):
        assert read_yaml(path)


def test_frozen_world_uses_the_supplied_price_range() -> None:
    from candorlabs.config.manifest import freeze

    world = freeze(resolve_offline(load_template(EXPERIMENTS / "pilot.yaml", ROOT), ROOT), ROOT).worlds[0]
    assert (world.public.price_min_cents, world.public.price_max_cents) == (usd(300_000), usd(650_000))
    assert world.target(Role.BUYER) == usd(360_000)  # decision D-03
