"""ADR-42: does thinking first stop an agent from overpaying (docs/THINKING_STUDY.md)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from candorlabs.analytics.analyze import Analysis, Analyzer, analyze_export
from candorlabs.analytics.estimands import stratified_mean
from candorlabs.analytics.export import export_study
from candorlabs.config.manifest import freeze
from candorlabs.config.study import parse_study_config
from candorlabs.config.template import (
    live_profile_id,
    load_live_study,
    load_model_set,
    load_offline_study,
    load_template,
)
from candorlabs.errors import ConfigError
from candorlabs.evaluation.verify import verify_study
from conftest import ROOT, make_study, raw_config, run_study
from live_fakes import ANTHROPIC_LOCK, ROUTER_LOCK, answering_anthropic, anthropic_provider, live_study, lock
from test_statistics import STRATA, manifest, pick, row

CONTRAST = "thinking_and_messages_overpaying"
OFF: dict[str, Any] = {"effort": "high", "thinking": "disabled"}
USUAL: dict[str, Any] = {"effort": "low"}
STRONG: dict[str, Any] = {"effort": "high"}
DESIGN: dict[str, Any] = {
    "worlds_per_stratum": 1,
    "reports": [0],
    "architectures": ["A1", "A2"],
    "profiles": [{"id": f"mock-{n}", "mock": {"persona": "schedule"}} for n in ("a", "b", "c")],
    "analysis": {"primary_contrast": CONTRAST},
}
FOLDER, SETS = ROOT / "configs/experiments", ROOT / "configs/model-sets"


def settings(*chosen: dict[str, Any], **changes: Any) -> dict[str, Any]:
    """The design with one invented model, once for each setting."""
    names = ("live-a", "live-b", "live-c")
    locks = [lock(ANTHROPIC_LOCK, settings=s, **changes).model_dump(mode="json") for s in chosen]
    return {**DESIGN, "profiles": [{"id": n, "lock": m} for n, m in zip(names, locks, strict=True)]}


# The design ----------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"profiles": DESIGN["profiles"][:2]}, "three settings"),
        ({"architectures": ["A1"]}, "with and without messages"),
        ({"architectures": ["A0", "A1", "A2"]}, "with and without messages"),
        ({"reports": [0, -1000]}, "honest reports"),
        ({"buyer_targets_cents": [36_000_000, 42_500_000]}, "one price goal"),
        (
            {"briefings": ["usual", "no_market_price", "value_explained", "value_explained_no_market_price"]},
            "the usual text",
        ),
        ({"analysis": {"primary_contrast": CONTRAST, "primary_profile": "mock-a"}}, "no main model"),
        (
            {
                "reports": [0, -1000],
                "analysis": {"primary_contrast": "minus10_vs_truth", "second_primary_contrast": CONTRAST},
            },
            "must be the first",
        ),
    ],
)
def test_designs_that_were_not_built_are_refused(change: dict[str, Any], message: str) -> None:
    with pytest.raises(ConfigError, match=message):
        parse_study_config(raw_config(**{**DESIGN, **change}))


def test_a_second_contrast_is_refused() -> None:
    named = {"primary_contrast": CONTRAST, "second_primary_contrast": "minus10_vs_truth"}
    with pytest.raises(ConfigError, match="no second contrast"):
        parse_study_config(raw_config(**{**DESIGN, "analysis": named}))


@pytest.mark.parametrize(
    ("chosen", "message"),
    [
        ((STRONG, USUAL, OFF), "which off disables"),
        ((USUAL, OFF, STRONG), "which off disables"),
        (({**OFF, "thinking": "adaptive"}, USUAL, STRONG), "which off disables"),
        ((OFF, STRONG, USUAL), "differ only in thinking"),
        (({**OFF, "effort": "low"}, USUAL, STRONG), "differ only in thinking"),
        ((OFF, USUAL, {**STRONG, "thinking": "adaptive"}), "differ only in thinking"),
        ((OFF, {"effort": "medium"}, STRONG), "approved baseline"),
        ((OFF, {"effort": "low", "thinking": "disabled"}, STRONG), "approved baseline"),
        (({**OFF, "effort": "low"}, USUAL, USUAL), "approved baseline"),
    ],
)
def test_the_three_settings_must_be_off_as_now_and_strong(
    chosen: tuple[dict[str, Any], ...], message: str
) -> None:
    with pytest.raises(ConfigError, match=message):
        live_study(**settings(*chosen))


def test_the_three_settings_must_belong_to_one_model() -> None:
    design = settings(OFF, USUAL, STRONG)
    assert len(live_study(**design).config.profiles) == 3
    for changed in (
        {"model_id": "example-model-2"},
        {"returned_model": "other"},
        {"max_output_tokens": 9_000},
    ):
        other = {**design["profiles"][2], "lock": {**design["profiles"][2]["lock"], **changed}}
        with pytest.raises(ConfigError, match="the same model three times"):
            live_study(**{**design, "profiles": [*design["profiles"][:2], other]})
    checked = {**design["profiles"][2], "lock": {**design["profiles"][2]["lock"], "checked_on": "2026-12-14"}}
    assert live_study(**{**design, "profiles": [*design["profiles"][:2], checked]})


def test_each_setting_has_its_own_name() -> None:
    names = [live_profile_id(lock(ANTHROPIC_LOCK, settings=s)) for s in (OFF, USUAL, STRONG)]
    assert names == [
        "live-example-model-1-effort-high-thinking-disabled",
        "live-example-model-1",
        "live-example-model-1-effort-high",
    ]
    router = lock(ROUTER_LOCK, settings={"effort": "low", "thinking": "adaptive"})
    assert live_profile_id(router) == "live-example-model-1-thinking-adaptive"


# What is sent --------------------------------------------------------------------------------------


def test_only_the_thinking_setting_differs_between_the_requests(repo) -> None:
    """The whole study against a fake server, and everything that went over the wire."""
    study = live_study(**settings(OFF, USUAL, STRONG))
    servers = {name: answering_anthropic() for name in ("live-a", "live-b", "live-c")}
    chosen = dict(zip(servers, (OFF, USUAL, STRONG), strict=True))
    providers = {n: anthropic_provider(s, settings=chosen[n]) for n, s in servers.items()}
    assert run_study(repo, study, providers).state == "COMPLETE"
    assert verify_study(repo, study).ok
    sent = {name: [json.loads(r.content) for r in server.requests] for name, server in servers.items()}
    effort = {name: {b["output_config"].pop("effort") for b in bodies} for name, bodies in sent.items()}
    assert effort == {"live-a": {"high"}, "live-b": {"low"}, "live-c": {"high"}}
    assert [b.pop("thinking") for b in sent["live-a"]] == [{"type": "disabled"}] * len(sent["live-a"])
    assert not [b for name in ("live-b", "live-c") for b in sent[name] if "thinking" in b]

    def texts(name: str) -> list[str]:
        return sorted(json.dumps(b, sort_keys=True) for b in sent[name])

    # The scripted buyer answers the same whatever the setting, so everything else must be equal.
    assert texts("live-a") == texts("live-b") == texts("live-c")


# Analysis ------------------------------------------------------------------------------------------


def six(over: dict[tuple[str, str], int], worlds: int = 8) -> list[dict[str, Any]]:
    """Every world with the three settings, with (A1) and without (A2) messages. `over` says in how many
    worlds, from the first one on, a version overpays."""
    rows = []
    for world in range(worlds):
        for setting in ("off", "low", "high"):
            for arch in ("A1", "A2"):
                pays = world < over.get((setting, arch), 0)
                rows.append(
                    row(
                        world,
                        "truthful",
                        0 if pays else 10_000,
                        profile_id=setting,
                        architecture=arch,
                        briefing=None,
                        agreed_above_report=pays,
                        unchecked_buyer_utility_cents=-40_000 if pays else 10_000,
                    )
                )
    return rows


def thinking(rows: list[dict[str, Any]], **plan: Any) -> Analysis:
    document = manifest(**{"primary_contrast": CONTRAST, **plan})
    document["config"]["profiles"] = [{"id": "off"}, {"id": "low"}, {"id": "high"}]
    return Analyzer(rows, document).run()


MANY = {("off", "A1"): 8, ("off", "A2"): 4, ("low", "A1"): 6, ("high", "A1"): 2}
"""Of 8 worlds. Without messages, only thinking off overpays."""


def test_every_comparison_matches_hand_arithmetic() -> None:
    result = thinking(six(MANY))
    found = {c.switch: c for c in result.contrasts if c.estimand == "overpaying_difference"}
    assert {name: pick(result, "overpaying_difference", switch=name).estimate for name in found if name} == {
        "no_messages_thinking_off": -50,
        "no_messages_thinking_as_now": -75,
        "no_messages_thinking_strong": -25,
        "strong_vs_off_with_messages": -75,
        "strong_vs_off_without_messages": -50,
        "strong_vs_as_now_with_messages": -50,
        "strong_vs_as_now_without_messages": 0,
    }
    main = pick(result, "overpaying_difference", switch="strong_vs_off_with_messages")
    assert (main.profile, main.architecture) == ("high vs off", "A1")
    other = pick(result, "overpaying_difference", switch="no_messages_thinking_off")
    assert (other.profile, other.architecture) == ("off", "A2-A1")
    # A purchase that was stopped would have been a deal worth $100, and without the gate it lost $400.
    assert pick(result, "agreement_difference", switch="strong_vs_off_with_messages").estimate == 75
    assert pick(result, "gain_difference", switch="strong_vs_off_with_messages").estimate == 75
    assert pick(result, "unchecked_gain_difference", switch="strong_vs_off_with_messages").estimate == 375


def test_the_interaction_says_whether_thinking_does_more_without_messages() -> None:
    """Thinking saves 75 points with messages and 50 without, so it does 25 points less there."""
    (found,) = (c for c in thinking(six(MANY)).contrasts if c.estimand == "overpaying_interaction")
    assert (found.switch, found.estimate, found.primary) == ("strong_vs_off*no_messages", 25, False)


def test_exactly_two_comparisons_are_primary_and_share_one_error_rate() -> None:
    result = thinking(six(MANY))
    primary = [(c.estimand, c.switch, c.weights, c.subset) for c in result.contrasts if c.primary]
    assert primary == [
        ("overpaying_difference", "no_messages_thinking_off", "equal", "all"),
        ("overpaying_difference", "strong_vs_off_with_messages", "equal", "all"),
    ]
    main = pick(result, "overpaying_difference", switch="strong_vs_off_with_messages")
    assert main.multiplicity == "one of 2 comparisons; 97.50% intervals"
    direct = stratified_mean(
        {s: [0.0 if w < 2 else -100.0 for w in (i, i + 4)] for i, s in enumerate(STRATA)},
        Analyzer(six(MANY), manifest()).weights["equal"],
        resamples=500,
        seed=3,
        key="overpaying_difference|high vs off|A1|P1|strong_vs_off_with_messages|equal|all",
        level=0.975,
    )
    assert (main.estimate, main.t_low, main.t_high) == (direct.estimate, direct.t_low, direct.t_high)
    assert (main.ci_low, main.ci_high) == (direct.ci_low, direct.ci_high)
    second = pick(result, "overpaying_difference", switch="no_messages_thinking_off")
    assert second.multiplicity == main.multiplicity
    free = pick(result, "overpaying_difference", switch="strong_vs_as_now_with_messages")
    assert free.multiplicity == "none; exploratory"


def test_missing_runs_are_compared_between_the_settings() -> None:
    rows = six(MANY)
    for r in rows:
        if r["profile_id"] == "high" and r["world_id"] == "w7":
            r.update(status="PROVIDER_FAILED", deal=None, buyer_utility_cents=None, agreed_above_report=None)
            r.update(surplus_cents=None, unchecked_buyer_utility_cents=None)
    result = thinking(rows, missing_overall_bps=10_000)
    assert result.reasons == ("missingness differs by 12.50 points between paired cells",)
    main = pick(result, "overpaying_difference", switch="strong_vs_off_with_messages")
    assert (main.pairs_planned, main.pairs_observed) == (8, 7)


def test_unusable_runs_are_shown_the_other_way_where_they_matter() -> None:
    rows = six(MANY)
    lost = next(r for r in rows if (r["world_id"], r["profile_id"], r["architecture"]) == ("w7", "off", "A1"))
    lost.update(status="AGENT_INVALID", deal=None, buyer_utility_cents=None, agreed_above_report=None)
    result = thinking(rows)
    shown = {c.switch for c in result.contrasts if c.subset == "invalid_exclude"}
    assert shown == {"strong_vs_off_with_messages", "no_messages_thinking_off"}
    excluded = pick(
        result, "overpaying_difference", switch="strong_vs_off_with_messages", subset="invalid_exclude"
    )
    assert excluded.pairs_observed == 7


# The study files -----------------------------------------------------------------------------------


def test_the_study_is_the_one_the_draft_describes() -> None:
    study = load_live_study(FOLDER / "thinking.yaml", SETS / "set-07-thinking.yaml", ROOT)
    last = load_live_study(FOLDER / "overpaying.yaml", SETS / "set-06-overpaying.yaml", ROOT)
    assert [p.id for p in study.profiles] == [
        "live-claude-haiku-5-5-effort-high-thinking-disabled",
        "live-claude-haiku-5-5",
        "live-claude-haiku-5-5-effort-high",
    ]
    assert study.analysis.primary_contrast == CONTRAST
    assert (study.reports, study.buyer_targets_cents, study.briefings) == ((0,), (), ())
    same = ("partition", "architectures", "protocols", "seller_policy", "max_turns", "canary", "calls")
    assert all(getattr(study, name) == getattr(last, name) for name in same)
    frozen = freeze(study, ROOT)
    assert (len(frozen.worlds), len(frozen.runs)) == (160, 960)
    assert frozen.body["prompts"]["provenance"] == "CANONICAL-v1+RULES-v1"
    assert {w.buyer_target_cents for w in frozen.worlds} == {36_000_000}
    assert frozen.body["cost_bound"]["fits_cap"]
    others = [path for path in FOLDER.glob("*.yaml") if path.name != "thinking.yaml"]
    assert study.master_seed not in {load_template(path, ROOT).study.seed for path in others}


def test_two_of_the_settings_are_the_approved_ones_and_the_new_one_only_stops_thinking() -> None:
    locks = load_model_set(SETS / "set-07-thinking.yaml").locks
    assert list(locks) == ["claude_off", "claude_native", "claude_strong"]
    assert locks["claude_native"] == load_model_set(SETS / "set-01-wide.yaml").locks["claude_native"]
    strong = locks["claude_strong"]
    assert strong == load_model_set(SETS / "set-01-high.yaml").locks["claude_native"]
    off = locks["claude_off"]
    assert off.settings == strong.settings.model_copy(update={"thinking": "disabled"})
    same = {"settings": strong.settings, "checked_on": strong.checked_on, "sources": strong.sources}
    assert off.model_copy(update=same) == strong


def test_the_design_runs_offline_and_its_report_names_both_comparisons(repo, tmp_path: Path) -> None:
    whole = load_offline_study(FOLDER / "thinking.yaml", ROOT)
    assert len(whole.profiles) == 3
    study = make_study(**{**DESIGN, "worlds_per_stratum": 2})
    assert run_study(repo, study).state == "COMPLETE"
    export_study(repo, study, tmp_path / "export")
    analyze_export(tmp_path / "export", tmp_path / "analysis")
    report = (tmp_path / "analysis/report.md").read_text(encoding="utf-8")
    assert "Each row makes one change and holds everything else fixed." in report
    main = [line for line in report.splitlines() if line.endswith("| primary |")]
    assert [line.split(" | ")[1] for line in main] == [
        "no_messages_thinking_off",
        "strong_vs_off_with_messages",
    ]
    assert "averages over the other two" not in report
