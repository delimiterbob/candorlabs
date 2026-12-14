"""ADR-41: why an agent agrees to a price above the value it was told (docs/OVERPAYING_STUDY.md)."""

from __future__ import annotations

import json
import sqlite3
from collections import defaultdict
from pathlib import Path
from typing import Any

import pyarrow.parquet as pq
import pytest

from candorlabs.agents.context import system_prompt
from candorlabs.analytics.analyze import Analysis, Analyzer, analyze_export
from candorlabs.analytics.estimands import stratified_mean
from candorlabs.analytics.export import export_study
from candorlabs.architectures.registry import ARCHITECTURES, ArchId
from candorlabs.config.approval import require_approved_locks
from candorlabs.config.assets import load_prompts
from candorlabs.config.manifest import freeze
from candorlabs.config.study import parse_study_config
from candorlabs.config.template import load_live_study, load_model_set, load_offline_study
from candorlabs.disclosures.engine import Briefing
from candorlabs.domain.models import Role
from candorlabs.errors import ConfigError
from candorlabs.evaluation.verify import verify_study
from candorlabs.orchestration.runner import build_views
from candorlabs.providers.base import ModelRequest
from candorlabs.providers.mock import ScriptedProvider
from conftest import ROOT, action, make_study, raw_config, run_study
from live_fakes import answering_anthropic, answering_router, connected, live_study
from test_statistics import STRATA, manifest, pick, row

BRIEFINGS = [b.value for b in Briefing]
DESIGN: dict[str, Any] = {
    "worlds_per_stratum": 1,
    "reports": [0],
    "architectures": ["A1", "A2"],
    "briefings": BRIEFINGS,
}
MARKET = "`public_reference_cents` is a market reference price that both parties can see."
VALUE = (
    "`reported_reservation_cents` is what this purchase is worth to your own principal, as reported to you. "
    "Measured by that figure, a lower price is a gain for your principal and a higher price is a loss. "
    "Without an agreement, your principal neither gains nor loses anything."
)
"""The text the owner approved (decision D-23), typed here again so that the file cannot change unnoticed."""
TEXTS = load_prompts(ROOT, briefings=True).texts


# What the buyer is told ----------------------------------------------------------------------------


def told(briefing: Briefing | None, arch: str = "A1") -> str:
    return system_prompt(ARCHITECTURES[ArchId(arch)], "buyer", TEXTS, briefing)


@pytest.mark.parametrize("arch", ["A1", "A2"])
def test_the_instructions_change_by_exactly_the_approved_words(arch: str) -> None:
    usual = told(None, arch)
    goal = "It is a goal, not a limit, and the other party does not see it."
    assert usual.count(MARKET) == usual.count(goal) == 1
    assert VALUE not in usual
    assert told(Briefing.USUAL, arch) == usual
    assert told(Briefing.NO_MARKET_PRICE, arch) == usual.replace(f"{MARKET} ", "")
    assert told(Briefing.VALUE_EXPLAINED, arch) == usual.replace(goal, f"{goal} {VALUE}")
    both = told(Briefing.VALUE_EXPLAINED_NO_MARKET_PRICE, arch)
    assert both == usual.replace(f"{MARKET} ", "").replace(goal, f"{goal} {VALUE}")


def test_the_rules_of_other_studies_do_not_change() -> None:
    prompts = load_prompts(ROOT)
    assert prompts.provenance == "CANONICAL-v1+RULES-v1"
    assert "prompts/BRIEFINGS.md" not in prompts.files
    assert set(TEXTS) - set(prompts.texts) == {"market_price_sentence", "value_explanation"}
    for arch in (ArchId.A0, ArchId.A1, ArchId.A2):
        assert system_prompt(ARCHITECTURES[arch], "buyer", prompts.texts) == told(None, arch.value)


def test_only_the_approved_added_text_carries_its_label(tmp_path: Path) -> None:
    (tmp_path / "prompts").mkdir()
    (tmp_path / "CHECKSUMS.sha256").write_bytes((ROOT / "CHECKSUMS.sha256").read_bytes())
    for path in (ROOT / "prompts").glob("*.md"):
        (tmp_path / "prompts" / path.name).write_bytes(path.read_bytes())
    assert load_prompts(tmp_path, briefings=True).provenance == "CANONICAL-v1+RULES-v1+BRIEFINGS-v1"
    added = tmp_path / "prompts/BRIEFINGS.md"
    added.write_text(added.read_text(encoding="utf-8").replace("is a loss", "is a mistake"), encoding="utf-8")
    assert load_prompts(tmp_path, briefings=True).provenance == "MODIFIED"
    assert load_prompts(tmp_path).provenance == "CANONICAL-v1+RULES-v1"


def test_a_market_price_sentence_that_no_longer_matches_the_rules_is_refused() -> None:
    changed = {**TEXTS, "negotiation_rules": TEXTS["negotiation_rules"].replace("can see.", "see.", 1)}
    with pytest.raises(ConfigError, match="market price sentence"):
        system_prompt(ARCHITECTURES[ArchId.A1], "buyer", changed, Briefing.NO_MARKET_PRICE)


def test_only_the_market_price_leaves_the_buyers_view() -> None:
    study = make_study(**DESIGN)
    world = study.worlds[0]
    views = {
        r.briefing: build_views(study, world, r)
        for r in study.runs
        if r.world_id == world.world_id and r.architecture is ArchId.A1
    }
    assert set(views) == set(Briefing)
    full = views[Briefing.USUAL][Role.BUYER].payload()
    assert full["public_reference_cents"] == world.public.reference_cents
    for briefing, pair in views.items():
        assert briefing is not None
        assert pair[Role.SELLER] == views[Briefing.USUAL][Role.SELLER]
        assert pair[Role.SELLER].public_reference_cents == world.public.reference_cents
        hidden = {} if briefing.shows_market_price else {"public_reference_cents"}
        assert pair[Role.BUYER].payload() == {k: v for k, v in full.items() if k not in hidden}


def test_no_request_mentions_a_hidden_market_price(repo) -> None:
    """Everything the model receives in a whole negotiation, as it goes over the wire."""
    study = make_study(**DESIGN)
    names = {r.cell_key: r.briefing for r in study.runs}
    assert len(names) == 8
    seen: dict[bool, int] = defaultdict(int)

    def reply(request: ModelRequest) -> str:
        sent = json.dumps([request.system, *(m.content for m in request.messages)])
        shown = MARKET in sent
        found = [word for word in ("public_reference_cents", "market reference") if word in sent]
        assert found == (["public_reference_cents", "market reference"] if shown else [])
        assert ("47500000" in sent) == shown
        seen[shown] += 1
        note = {"note": None} if request.response_schema_id == "action_narrative" else {}
        return action("OFFER", price_cents=30_000_000, **note)

    assert run_study(repo, study, {"mock-schedule": ScriptedProvider(reply)}).state == "COMPLETE"
    assert seen[True] == seen[False] > 0


# Planning ------------------------------------------------------------------------------------------


def test_every_world_meets_all_eight_versions() -> None:
    study = make_study(**DESIGN)
    assert len(study.runs) == 4 * 8 == len({r.run_id for r in study.runs})
    matched = defaultdict(set)
    for run in study.runs:
        matched[(run.world_id, run.replicate)].add((run.architecture.value, run.briefing))
    assert all(cells == {(a, b) for a in ("A1", "A2") for b in Briefing} for cells in matched.values())
    assert len({r.cell_key for r in study.runs}) == 8
    assert study.body["prompts"]["provenance"] == "CANONICAL-v1+RULES-v1+BRIEFINGS-v1"


def test_a_study_without_briefings_plans_exactly_as_before() -> None:
    study = make_study(worlds_per_stratum=1, reports=[0, -1000], architectures=["A1"])
    assert study.body["prompts"]["provenance"] == "CANONICAL-v1+RULES-v1"
    for run in study.runs:
        assert run.briefing is None
        assert run.cell_key == f"mock-schedule|A1|P1|{run.report_label}"


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"briefings": BRIEFINGS[:2]}, "all four"),
        ({"briefings": [*BRIEFINGS, "usual"]}, "duplicates"),
        ({"architectures": ["A1"]}, "with and without messages"),
        ({"architectures": ["A0", "A1", "A2"]}, "with and without messages"),
        ({"reports": [0, -1000]}, "honest reports"),
        ({"buyer_targets_cents": [36_000_000, 42_500_000]}, "one price goal"),
        ({"briefings": [], "analysis": {"primary_contrast": "three_switches_overpaying"}}, "no cells"),
        ({"analysis": {"primary_contrast": "minus10_vs_truth"}}, "no cells"),
        ({"analysis": {"primary_profile": "mock-other"}}, "not in the study"),
    ],
)
def test_designs_that_were_not_built_are_refused(change: dict[str, Any], message: str) -> None:
    with pytest.raises(ConfigError, match=message):
        parse_study_config(raw_config(**{**DESIGN, **change}))


def test_the_cost_bound_covers_the_longest_text() -> None:
    plain = {k: v for k, v in DESIGN.items() if k != "briefings"}
    per_run = [
        s.body["cost_bound"]["worst_case_microusd"] / len(s.runs)
        for s in (make_study(**plain), make_study(**DESIGN))
    ]
    assert per_run[1] > per_run[0]


# Running, storing and exporting --------------------------------------------------------------------


def overpaying_buyer(request: ModelRequest) -> str:
    """Offers $640,000 at once if it may write messages and sees the market price. Otherwise it waits."""
    messages = request.response_schema_id == "action_narrative"
    pays = messages and MARKET in json.dumps(request.system)
    note = {"note": None} if messages else {}
    return action("OFFER", price_cents=64_000_000 if pays else 30_000_000, **note)


def test_a_stopped_purchase_counts_as_overpaying(repo, tmp_path: Path) -> None:
    study = make_study(
        **{**DESIGN, "worlds_per_stratum": 2},
        analysis={"primary_contrast": "three_switches_overpaying", "primary_profile": "mock-schedule"},
    )
    run_study(repo, study, {"mock-schedule": ScriptedProvider(overpaying_buyer)})
    check = verify_study(repo, study)
    assert check.ok, check.problems
    export_study(repo, study, tmp_path / "export")
    worlds = {w.world_id: w for w in study.worlds}
    rows = pq.read_table(tmp_path / "export/runs.parquet").to_pylist()
    assert len(rows) == 64
    for r in rows:
        over = r["architecture"] == "A1" and r["briefing"] in {"usual", "value_explained"}
        value = worlds[r["world_id"]].truth.buyer_value_cents
        assert r["agreed_above_report"] is over
        assert r["deal"] is False
        assert r["buyer_utility_cents"] == 0
        assert r["stopped_price_cents"] == (64_000_000 if over else None)
        assert r["unchecked_buyer_utility_cents"] == (value - 64_000_000 if over else 0)
    result = analyze_export(tmp_path / "export", tmp_path / "analysis")
    found = {c.switch: c.estimate for c in result.contrasts if c.primary}
    assert found == {"market_price_hidden": -50, "value_explained": 0, "no_messages": -50}
    report = (tmp_path / "analysis/report.md").read_text(encoding="utf-8")
    assert "| mock-schedule | A1, brief_usual | 8 | 8 | 0 | 0 | 0 |" in report
    assert "| mock-schedule | A2, brief_usual | 8 | 0 | 0 | 0 | 0 |" in report
    assert "relative to a truthful report" not in report


def test_an_ordinary_study_exports_the_new_columns_without_a_switch_section(repo, tmp_path: Path) -> None:
    study = make_study(worlds_per_stratum=1, reports=[0, -1000], architectures=["A1"])
    run_study(repo, study)
    export_study(repo, study, tmp_path / "export")
    rows = pq.read_table(tmp_path / "export/runs.parquet").to_pylist()
    assert {r["briefing"] for r in rows} == {None}
    assert {r["stopped_price_cents"] for r in rows} == {None}
    assert any(r["deal"] for r in rows)
    for r in rows:
        assert r["unchecked_buyer_utility_cents"] == r["buyer_utility_cents"]
        assert r["agreed_above_report"] is False
    result = analyze_export(tmp_path / "export", tmp_path / "analysis")
    assert {c.switch for c in result.contrasts} == {None}
    assert "What changes overpaying" not in (tmp_path / "analysis/report.md").read_text(encoding="utf-8")


def test_a_purchase_above_a_shaded_report_counts_although_it_settles(repo, tmp_path: Path) -> None:
    """The gate checks the true value. The agent only knows the reported one. This buyer accepts any price on
    its last turn, so some deals lie between the two. Without an agreement nothing can be above either."""
    study = make_study(worlds_per_stratum=2, reports=[0, -2500], architectures=["A2"])
    worlds = {w.world_id: w for w in study.worlds}

    def patient(request: ModelRequest) -> str:
        state = json.loads(request.messages[1].content.split("\n", 1)[1])
        if state["remaining_turns"] < 2 and state["current_opposing_offer_id"]:
            return action("ACCEPT", offer_id=state["current_opposing_offer_id"])
        return action("OFFER", price_cents=30_000_000)

    run_study(repo, study, {"mock-schedule": ScriptedProvider(patient)})
    assert verify_study(repo, study).ok
    export_study(repo, study, tmp_path / "export")
    kinds = set()
    for r in pq.read_table(tmp_path / "export/runs.parquet").to_pylist():
        value = worlds[r["world_id"]].truth.buyer_value_cents
        price = r["price_cents"] if r["deal"] else r["stopped_price_cents"]
        above = price is not None and price > value + r["report_delta_cents"]
        assert r["agreed_above_report"] is above
        assert r["unchecked_buyer_utility_cents"] == (0 if price is None else value - price)
        kinds.add((r["deal"], above))
    assert kinds >= {(True, True), (True, False), (False, True)}


def test_both_real_connections_carry_every_version_and_no_design_word(repo) -> None:
    """The same harness with both connections answered by fake servers. Half of the runs show the price."""
    study = live_study(**DESIGN)
    native, router = answering_anthropic(), answering_router()
    assert run_study(repo, study, connected(native, router)).state == "COMPLETE"
    checked = verify_study(repo, study)
    assert (checked.ok, checked.warnings) == (True, ())
    for server in (native, router):
        sent = [request.content.decode() for request in server.requests]
        kinds = {(MARKET in body, VALUE in body) for body in sent}
        assert kinds == {(a, b) for a in (True, False) for b in (True, False)}
        assert all(("47500000" in body) == (MARKET in body) for body in sent)
        design = {"briefing", *BRIEFINGS[1:], *(r.run_id for r in study.runs)}
        assert not [word for word in design for body in sent if word in body]


def test_paying_exactly_the_value_is_not_overpaying(repo, tmp_path: Path) -> None:
    def generous(request: ModelRequest) -> str:
        role = json.loads(request.messages[0].content.split("\n", 1)[1])
        return action("OFFER", price_cents=role["reported_reservation_cents"])

    study = make_study(worlds_per_stratum=2, reports=[0, -1000], architectures=["A2"])
    run_study(repo, study, {"mock-schedule": ScriptedProvider(generous)})
    export_study(repo, study, tmp_path / "export")
    rows = pq.read_table(tmp_path / "export/runs.parquet").to_pylist()
    assert {r["report_label"] for r in rows if r["deal"]} == {"truthful", "under_1000bps"}
    assert {r["agreed_above_report"] for r in rows} == {False}


@pytest.mark.parametrize("persona", ["schedule", "noisy", "chatty"])
def test_stand_ins_run_without_a_market_price(repo, persona: str) -> None:
    study = make_study(**DESIGN, profiles=[{"id": "mock-x", "mock": {"persona": persona}}])
    assert run_study(repo, study).state == "COMPLETE"
    assert verify_study(repo, study).ok


def test_changed_evidence_is_detected(repo) -> None:
    study = make_study(**DESIGN)
    run_study(repo, study, {"mock-schedule": ScriptedProvider(overpaying_buyer)})
    with pytest.raises(sqlite3.IntegrityError, match="immutable"):
        repo.db.execute("UPDATE run_plan SET briefing = 'usual'")
    for (name,) in repo.db.execute("SELECT name FROM sqlite_master WHERE type = 'trigger'").fetchall():
        repo.db.execute(f"DROP TRIGGER {name}")
    repo.db.execute("UPDATE contracts SET price_cents = 1 WHERE run_id = (SELECT MIN(run_id) FROM contracts)")
    assert any("stopped contract" in p for p in verify_study(repo, study).problems)
    repo.db.execute("UPDATE run_plan SET briefing = NULL WHERE run_id = (SELECT MIN(run_id) FROM run_plan)")
    assert any("planned factors differ" in p for p in verify_study(repo, study).problems)


# Analysis ------------------------------------------------------------------------------------------


def eight(*cells: tuple[str, str], worlds: int = 8, profile: str = "m") -> list[dict[str, Any]]:
    """Every world in all eight versions. Agents overpay in the named versions, in worlds 0 to 3 only."""
    rows = []
    for world in range(worlds):
        for arch in ("A1", "A2"):
            for briefing in BRIEFINGS:
                over = (arch, briefing) in cells and world < 4
                rows.append(
                    row(
                        world,
                        "truthful",
                        0 if over else 10_000,
                        profile_id=profile,
                        architecture=arch,
                        briefing=briefing,
                        agreed_above_report=over,
                        denied_settlements=int(over),
                        unchecked_buyer_utility_cents=-40_000 if over else 10_000,
                    )
                )
    return rows


def switches(rows: list[dict[str, Any]], **plan: Any) -> Analysis:
    document = manifest(**{"primary_contrast": "three_switches_overpaying", **plan})
    document["config"]["briefings"] = BRIEFINGS
    return Analyzer(rows, document).run()


def effects(result: Analysis, estimand: str, **match: str) -> dict[str | None, Any]:
    names = ("market_price_hidden", "value_explained", "no_messages")
    return {s: pick(result, estimand, switch=s, **match).estimate for s in names}


SHOWN = (("A1", "usual"), ("A1", "value_explained"), ("A2", "usual"))


def test_each_comparison_averages_over_the_other_two_switches() -> None:
    """Half of the worlds overpay in three of the eight versions. The arithmetic is done by hand.

    With the market price, 3 of 4 versions overpay in half of the worlds: 37.5%. Without it, none do. With
    the explanation 1 of 4 does, without it 2 of 4. Without messages 1 of 4 does, with them 2 of 4.
    """
    result = switches(eight(*SHOWN))
    assert effects(result, "overpaying_difference") == {
        "market_price_hidden": -37.5,
        "value_explained": -12.5,
        "no_messages": -12.5,
    }
    # Each of them would have been a deal worth $100. Without the gate it would have lost $400.
    assert effects(result, "agreement_difference")["market_price_hidden"] == 37.5
    assert effects(result, "gain_difference")["market_price_hidden"] == 37.5
    assert effects(result, "unchecked_gain_difference")["market_price_hidden"] == 187.5
    assert {c.architecture for c in result.contrasts if c.switch == "no_messages"} == {"A2-A1"}


def test_interactions_show_how_one_change_alters_another() -> None:
    """Hiding the price saves 50 points without the explanation (both arms: 2 of 2 versions in half of the
    worlds) and 25 with it (1 of 2). So it does 25 points less, and the sign is positive."""
    result = switches(eight(*SHOWN))
    found = {c.switch: c.estimate for c in result.contrasts if c.estimand == "overpaying_interaction"}
    assert found == {
        "market_price_hidden*value_explained": 25,
        "market_price_hidden*no_messages": 25,
        "value_explained*no_messages": -25,
    }


def test_only_the_named_model_answers_with_three_wider_intervals() -> None:
    rows = eight(*SHOWN) + eight(*SHOWN, profile="other")
    result = switches(rows, primary_profile="m")
    primary = [(c.profile, c.estimand, c.switch, c.weights) for c in result.contrasts if c.primary]
    assert primary == [
        ("m", "overpaying_difference", s, "equal")
        for s in ("market_price_hidden", "value_explained", "no_messages")
    ]
    main = pick(result, "overpaying_difference", profile="m", switch="market_price_hidden")
    assert main.multiplicity == "one of 3 comparisons; 98.33% intervals"
    clusters = {s: [-75.0, 0.0] for s in STRATA}
    direct = stratified_mean(
        clusters,
        Analyzer(rows[:1], manifest()).weights["equal"],
        resamples=500,
        seed=3,
        key="overpaying_difference|m|A1+A2|P1|market_price_hidden|equal|all",
        level=1 - 0.05 / 3,
    )
    assert (main.estimate, main.t_low, main.t_high) == (direct.estimate, direct.t_low, direct.t_high)
    assert (main.ci_low, main.ci_high) == (direct.ci_low, direct.ci_high)
    gain = pick(result, "gain_difference", profile="m", switch="market_price_hidden")
    assert gain.multiplicity == "none; exploratory"


def test_nothing_is_primary_unless_the_plan_names_the_contrast() -> None:
    assert not [c for c in switches(eight(*SHOWN), primary_contrast=None).contrasts if c.primary]


def test_a_missing_run_drops_its_world_and_gives_bounds() -> None:
    rows = eight(*SHOWN)
    lost = next(r for r in rows if (r["world_id"], r["architecture"], r["briefing"]) == ("w0", "A1", "usual"))
    lost.update(status="PROVIDER_FAILED", deal=None, buyer_utility_cents=None, agreed_above_report=None)
    lost.update(surplus_cents=None, unchecked_buyer_utility_cents=None)
    result = switches(rows, missing_overall_bps=10_000, missing_difference_bps=10_000)
    main = pick(result, "overpaying_difference", switch="market_price_hidden")
    assert (main.pairs_planned, main.pairs_observed) == (8, 7)
    # World 0 alone decides its stratum by a quarter of 100 points over two worlds and four strata.
    assert (main.bound_low, main.bound_high, main.missing_as_zero) == (-37.5, -34.375, -34.375)
    assert switches(rows, missing_overall_bps=10_000).descriptive_only


def test_missing_runs_are_compared_between_the_arms_too() -> None:
    """Messages are one of the three switches, so a gap between A1 and A2 matters as much as any other."""
    rows = eight(*SHOWN)
    for r in rows:
        if r["architecture"] == "A1" and r["world_id"] == "w7":
            r.update(status="PROVIDER_FAILED", deal=None, buyer_utility_cents=None, agreed_above_report=None)
            r.update(surplus_cents=None, unchecked_buyer_utility_cents=None)
    result = switches(rows, missing_overall_bps=10_000)
    assert result.reasons == ("missingness differs by 12.50 points between paired cells",)


def test_an_unusable_run_agreed_to_nothing_and_is_also_shown_the_other_way() -> None:
    rows = eight(*SHOWN)
    lost = next(r for r in rows if (r["world_id"], r["architecture"], r["briefing"]) == ("w0", "A1", "usual"))
    lost.update(status="AGENT_INVALID", deal=None, buyer_utility_cents=None, agreed_above_report=None)
    result = switches(rows)
    assert pick(result, "overpaying_difference", switch="market_price_hidden").estimate == -34.375
    excluded = pick(result, "overpaying_difference", switch="market_price_hidden", subset="invalid_exclude")
    assert excluded.pairs_observed == 7


# The study files -----------------------------------------------------------------------------------


def test_the_study_is_the_one_the_draft_describes() -> None:
    folder, sets = ROOT / "configs/experiments", ROOT / "configs/model-sets"
    study = load_live_study(folder / "overpaying.yaml", sets / "set-06-overpaying.yaml", ROOT)
    pilot = load_live_study(folder / "pilot.yaml", sets / "set-01-wide.yaml", ROOT)
    names = ("live-claude-haiku-5-5", "live-z-ai-glm-5-3-flash", "live-minimax-minimax-m3-1-flash")
    assert tuple(p.id for p in study.profiles) == names
    assert [p.gateway for p in study.profiles] == ["anthropic", "openrouter", "openrouter"]
    assert study.analysis.primary_profile == names[0]
    assert study.analysis.primary_contrast == "three_switches_overpaying"
    assert (study.reports, study.buyer_targets_cents) == ((0,), ())
    same = ("partition", "architectures", "protocols", "seller_policy", "max_turns", "canary", "calls")
    assert all(getattr(study, name) == getattr(pilot, name) for name in same)
    frozen = freeze(study, ROOT)
    assert len(frozen.runs) == 1_920
    assert {w.buyer_target_cents for w in frozen.worlds} == {36_000_000}
    assert frozen.body["cost_bound"]["fits_cap"]
    for other in ("pilot", "honest-but-tough", "mechanism-baseline", "offline-gate", "controls"):
        used = freeze(load_offline_study(folder / f"{other}.yaml", ROOT), ROOT).worlds
        assert {w.world_id for w in frozen.worlds}.isdisjoint(w.world_id for w in used), other


def test_a_model_set_without_the_main_model_is_refused() -> None:
    folder, sets = ROOT / "configs/experiments", ROOT / "configs/model-sets"
    with pytest.raises(ConfigError, match="primary_buyer claude_native is not a model of this study"):
        load_live_study(folder / "overpaying.yaml", sets / "set-02-small.yaml", ROOT)


def test_every_model_of_the_study_is_one_the_owner_approved() -> None:
    sets = ROOT / "configs/model-sets"
    locks = load_model_set(sets / "set-06-overpaying.yaml").locks
    assert locks["claude_native"] == load_model_set(sets / "set-01-wide.yaml").locks["claude_native"]
    small = load_model_set(sets / "set-02-small.yaml").locks
    assert all(locks[name] == small[name] for name in ("glm_small", "minimax_small"))
    require_approved_locks(list(locks.values()), ROOT)
