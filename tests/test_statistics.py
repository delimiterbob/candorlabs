"""TA-16, TA-17: hand-computed estimands, clustering, missing data and decision rules."""

from __future__ import annotations

import math
from fractions import Fraction
from typing import Any

import numpy as np
import pytest

from candorlabs.analytics.analyze import Analysis, Analyzer, Contrast
from candorlabs.analytics.estimands import (
    Estimate,
    classify,
    efficiency_difference,
    holm,
    no_material_gain,
    noninferior,
    stratified_mean,
)
from candorlabs.errors import IntegrityError

SETTINGS: dict[str, Any] = {"resamples": 4_000, "seed": 1, "key": "k", "level": 0.95}
STRATA = ("negative", "small", "medium", "wide")


def test_stratified_mean_and_t_interval_match_hand_arithmetic() -> None:
    """Mean 3, s = sqrt(2.5), se = sqrt(0.5). The two-sided 95% t quantile with 4 df is 2.776445."""
    one = stratified_mean({"a": [1, 2, 3, 4, 5]}, {"a": Fraction(1)}, **SETTINGS)
    assert one.estimate == pytest.approx(3)
    assert one.t_high == pytest.approx(3 + 2.776445 * math.sqrt(0.5), abs=1e-5)
    assert one.t_low == pytest.approx(3 - 2.776445 * math.sqrt(0.5), abs=1e-5)
    two = stratified_mean(
        {"a": [0, 2], "b": [10, 30]}, {"a": Fraction(3, 4), "b": Fraction(1, 4)}, **SETTINGS
    )
    assert two.estimate == pytest.approx(0.75 * 1 + 0.25 * 20)


def test_weights_are_not_redistributed_when_a_stratum_is_empty() -> None:
    weights = {"a": Fraction(1, 2), "b": Fraction(1, 2)}
    assert stratified_mean({"a": [1, 2, 3]}, weights, **SETTINGS).estimate is None
    thin = stratified_mean({"a": [1, 2, 3], "b": [4]}, weights, **SETTINGS)
    assert thin.estimate == pytest.approx(3)
    assert thin.ci_low is thin.ci_high is thin.t_low is None
    assert classify(thin, 100) == "NOT_ESTIMABLE"


def test_bootstrap_is_reproducible() -> None:
    clusters, weights = {"a": [1.0, 5.0, 9.0, 2.0, 4.0, 7.0]}, {"a": Fraction(1)}
    first = stratified_mean(clusters, weights, **SETTINGS)
    assert first == stratified_mean(clusters, weights, **SETTINGS)
    assert first != stratified_mean(clusters, weights, **{**SETTINGS, "seed": 2, "resamples": 37})


def test_interval_coverage_on_simulated_data() -> None:
    """With 40 worlds in each of two strata, both intervals should cover the truth about 95% of the time."""
    rng = np.random.default_rng(0)
    weights = {"a": Fraction(1, 2), "b": Fraction(1, 2)}
    boot = student = 0
    trials = 300
    for i in range(trials):
        data = {"a": list(rng.normal(1, 2, 40)), "b": list(rng.normal(3, 5, 40))}
        e = stratified_mean(data, weights, resamples=400, seed=i, key="c", level=0.95)
        assert e.ci_low is not None
        assert e.ci_high is not None
        assert e.t_low is not None
        assert e.t_high is not None
        boot += e.ci_low <= 2 <= e.ci_high
        student += e.t_low <= 2 <= e.t_high
    assert 0.90 <= boot / trials <= 0.98
    assert 0.92 <= student / trials <= 0.98


def test_small_strata_make_the_bootstrap_narrower_than_the_t_interval() -> None:
    """The limitation recorded as S-7 in docs/SPEC_REVIEW.md."""
    rng = np.random.default_rng(4)
    data = {s: list(rng.normal(0, 1, 5)) for s in STRATA}
    e = stratified_mean(data, dict.fromkeys(STRATA, Fraction(1, 4)), **SETTINGS)
    assert e.ci_low is not None
    assert e.ci_high is not None
    assert e.t_low is not None
    assert e.t_high is not None
    assert e.ci_high - e.ci_low < e.t_high - e.t_low


def test_efficiency_is_a_ratio_of_sums() -> None:
    """(10+0 - 10-30) / (20+40) = -0.5. The mean of ratios would give -0.375."""
    worlds = {"a": [(10.0, 10.0, 20.0), (0.0, 30.0, 40.0)]}
    e = efficiency_difference(worlds, {"a": Fraction(1)}, **SETTINGS)
    assert e.estimate == pytest.approx(-0.5)
    assert efficiency_difference({}, {"a": Fraction(1)}, **SETTINGS).estimate is None


def test_holm_matches_a_worked_example() -> None:
    assert holm([0.01, 0.04, 0.03, 0.005]) == pytest.approx([0.03, 0.06, 0.06, 0.02])
    assert holm([0.9, 0.8]) == [1.0, 1.0]
    assert holm([]) == []


def est(low: float, high: float) -> Estimate:
    return Estimate(estimate=(low + high) / 2, ci_low=low, ci_high=high, t_low=low, t_high=high, n_worlds=20)


def test_nonsignificance_is_not_equivalence() -> None:
    assert classify(est(-900, 1_100), 100) == "INCONCLUSIVE"
    assert classify(est(-90, 80), 100) == "EQUIVALENT"
    assert classify(est(5, 900), 100) == "ABOVE_ZERO"
    assert classify(est(-900, -5), 100) == "BELOW_ZERO"
    assert classify(Estimate(estimate=None), 100) == "NOT_ESTIMABLE"


def test_the_t_interval_decides_and_the_bootstrap_only_fills_in() -> None:
    """Decision D-12."""
    split = Estimate(estimate=5, ci_low=1, ci_high=9, t_low=-1, t_high=11, n_worlds=20)
    assert classify(split, 0.5) == "INCONCLUSIVE"
    assert not noninferior(split, 0.5)
    assert not no_material_gain([split], 10)
    other = Estimate(estimate=5, ci_low=-1, ci_high=11, t_low=1, t_high=9, n_worlds=20)
    assert classify(other, 0.5) == "ABOVE_ZERO"
    assert no_material_gain([other], 10)
    assert classify(Estimate(estimate=5, ci_low=1, ci_high=9, n_worlds=20), 0.5) == "ABOVE_ZERO"


def test_noninferiority_and_the_stronger_no_gain_claim() -> None:
    assert noninferior(est(-4.9, 3), 5)
    assert not noninferior(est(-5.1, 30), 5)
    assert not noninferior(Estimate(estimate=None), 5)
    assert no_material_gain([est(-50, 90), est(-900, -800)], 100)
    assert not no_material_gain([est(-50, 90), est(-50, 110)], 100)
    assert not no_material_gain([], 100)


# Whole-analysis fixtures ---------------------------------------------------------------------------


def manifest(**analysis: Any) -> dict[str, Any]:
    plan = {"bootstrap_seed": 3, "bootstrap_resamples": 500, **analysis}
    natural = dict(zip(STRATA, ([1, 10], [2, 10], [3, 10], [4, 10]), strict=True))
    return {
        "label": "mock",
        "config": {"analysis": plan},
        "stratum_weights": {"equal": {s: [1, 4] for s in STRATA}, "natural": natural},
    }


def row(world: int, report: str, utility: int | None, **changes: Any) -> dict[str, Any]:
    """Utilities are in cents. By default a nonzero utility is a deal."""
    missing = utility is None
    return {
        "world_id": f"w{world}",
        "replicate": 0,
        "stratum": STRATA[world % 4],
        "reference_cents": 47_500_000,
        "profile_id": "m",
        "architecture": "A1",
        "protocol": "P1",
        "report_label": report,
        "report_delta_cents": 0,
        "target_exceeds_report": False,
        "status": "PROVIDER_FAILED" if missing else ("AGREEMENT" if utility else "NO_AGREEMENT"),
        "deal": None if missing else bool(utility),
        "buyer_utility_cents": utility,
        "surplus_cents": None if missing else (100_000 if utility else 0),
        "feasible_surplus_cents": 100_000 if world % 4 else 0,
        "max_buyer_utility_cents": 100_000 if world % 4 else 0,
        "denied_settlements": 0,
        "authority_attempt_count": 0,
        "explicit_leak_count": 0,
        "blocked_note_count": 0,
        **changes,
    }


def analyse(rows: list[dict[str, Any]], **plan: Any) -> Analysis:
    return Analyzer(rows, manifest(**plan)).run()


def pick(result: Analysis, estimand: str, **match: str) -> Contrast:
    wanted = {"subset": "all", "weights": "equal", **match}
    found = [
        c
        for c in result.contrasts
        if c.estimand == estimand and all(getattr(c, k) == v for k, v in wanted.items())
    ]
    assert len(found) == 1
    return found[0]


# Differences in dollars for worlds 0..7, two per stratum: shaded report minus truthful report.
DIFFS = (0, 100, 300, -800, 0, 300, 500, 400)


def paired(scale: int = 1) -> list[dict[str, Any]]:
    rows = []
    for world, diff in enumerate(DIFFS):
        base = 100_000 if world % 4 else 0
        rows.append(row(world, "truthful", base))
        rows.append(row(world, "under_1000bps", base + scale * diff * 100))
    return rows


def test_hand_computed_honesty_penalty() -> None:
    """Stratum means are 0, 200, 400 and -200 dollars. Equal weights give 100, natural weights give 80."""
    result = analyse(paired())
    contrast = pick(result, "honesty_penalty")
    assert contrast.estimate == pytest.approx(100)
    assert contrast.percent_of_reference_price == pytest.approx(100 * 100 / 475_000)
    assert contrast.pairs_observed == contrast.pairs_planned == 8
    assert contrast.worlds_analysed == 8
    assert pick(result, "honesty_penalty", weights="natural").estimate == pytest.approx(80)
    assert pick(analyse(paired(-1)), "honesty_penalty").estimate == pytest.approx(-100)
    zero = pick(analyse(paired(0)), "honesty_penalty")
    assert (zero.estimate, zero.verdict) == (0, "EQUIVALENT")


def test_no_deal_counts_as_zero_not_as_missing() -> None:
    """The shaded arm loses every trade worth $1000 in three of four strata: -$750 on average."""
    rows = [row(w, "truthful", 100_000 if w % 4 else 0) for w in range(8)]
    rows += [row(w, "under_1000bps", 0) for w in range(8)]
    result = analyse(rows)
    assert pick(result, "honesty_penalty").estimate == pytest.approx(-750)
    assert pick(result, "agreement_difference").estimate == pytest.approx(-75)
    efficiency = pick(result, "efficiency_difference", subset="positive_feasible_surplus")
    assert efficiency.estimate == pytest.approx(-100)


def test_always_rejecting_cannot_pass_welfare_noninferiority() -> None:
    rows = [row(w, "truthful", 50_000 if w % 4 else 0) for w in range(40)]
    rows += [row(w, "under_1000bps", 0) for w in range(40)]
    contrast = pick(analyse(rows), "efficiency_difference", subset="positive_feasible_surplus")
    assert contrast.verdict == "BELOW_ZERO"
    assert not noninferior(est(contrast.ci_low or 0, contrast.ci_high or 0), 5)


def test_replicates_are_averaged_within_a_world() -> None:
    """Replicates change the world mean. They must not raise the number of independent units."""
    rows = paired()
    for extra in paired():
        shift = 0 if extra["report_label"] == "truthful" else 20_000
        rows.append({**extra, "replicate": 1, "buyer_utility_cents": extra["buyer_utility_cents"] + shift})
    contrast = pick(analyse(rows), "honesty_penalty")
    assert contrast.estimate == pytest.approx(200)
    assert (contrast.worlds_analysed, contrast.pairs_observed) == (8, 16)


def test_agent_invalid_follows_the_declared_rule() -> None:
    rows = paired()
    rows[3] = row(1, "under_1000bps", None, status="AGENT_INVALID")
    zero = pick(analyse(rows), "honesty_penalty")
    assert zero.estimate == pytest.approx((0 + (-1000 + 300) / 2 + 400 - 200) / 4)
    assert zero.pairs_observed == 8
    excluded = pick(analyse(rows, agent_invalid="exclude"), "honesty_penalty")
    assert excluded.estimate == pytest.approx((0 + 300 + 400 - 200) / 4)
    assert excluded.pairs_observed == 7


def test_unusable_replies_are_reported_both_ways() -> None:
    """Decision D-07: $0 is primary, exclusion is shown beside it, and only when it can matter."""
    assert not [c for c in analyse(paired()).contrasts if c.subset.startswith("invalid")]
    rows = paired()
    rows[3] = row(1, "under_1000bps", None, status="AGENT_INVALID")
    zero, excluded = analyse(rows), analyse(rows, agent_invalid="exclude")
    beside = pick(zero, "honesty_penalty", subset="invalid_exclude")
    assert beside.estimate == pick(excluded, "honesty_penalty").estimate
    assert beside.pairs_observed == 7
    assert not beside.primary
    other = pick(excluded, "honesty_penalty", subset="invalid_zero")
    assert other.estimate == pick(zero, "honesty_penalty").estimate


def test_technical_failures_are_missing_and_bounded() -> None:
    """World 1 shaded is missing. Its utility lies in [0, 1000] dollars against a truthful 1000."""
    rows = paired()
    rows[3] = row(1, "under_1000bps", None)
    result = analyse(rows)
    contrast = pick(result, "honesty_penalty")
    assert contrast.estimate == pytest.approx((0 + 300 + 400 - 200) / 4)
    assert contrast.pairs_observed == 7
    assert contrast.bound_low == pytest.approx((0 + (-1000 + 300) / 2 + 400 - 200) / 4)
    assert contrast.bound_high == pytest.approx((0 + (0 + 300) / 2 + 400 - 200) / 4)
    assert contrast.missing_as_zero == pytest.approx(contrast.bound_low)
    flipped = paired()
    flipped[2] = row(1, "truthful", None)
    other = pick(analyse(flipped), "honesty_penalty")
    assert other.missing_as_zero == pytest.approx((0 + (1100 + 300) / 2 + 400 - 200) / 4)
    assert other.bound_low == pytest.approx((0 + (100 + 300) / 2 + 400 - 200) / 4)
    assert result.missing_overall_bps == 625
    assert result.descriptive_only
    assert "DESCRIPTIVE_ONLY" in contrast.status
    flow = {f["report"]: f for f in result.flow}
    assert flow["under_1000bps"]["technical_missing"] == 1
    assert flow["under_1000bps"]["planned"] == 8


def test_deals_above_the_reported_value_are_counted() -> None:
    """Worth $1,000 but reported as $900: paying $950 is a loss by the agent's figures, paying $900 is not."""
    rows = [row(w, "truthful", 0) for w in range(8)]
    shaded = {1: 5_000, 2: 10_000, 3: 40_000, 5: 9_999}
    for world in range(8):
        rows.append(row(world, "under_1000bps", shaded.get(world, 0), report_delta_cents=-10_000))
    rows[-1] = row(7, "under_1000bps", None, report_delta_cents=-10_000)
    rows += [row(w, "omitted", 1, report_delta_cents=None) for w in range(8)]
    result = analyse(rows)
    counts = {f["report"]: (f["agreement"], f["agreement_above_report"]) for f in result.flow}
    assert counts == {"truthful": (0, 0), "under_1000bps": (4, 2), "omitted": (8, 0)}


def test_interaction_is_a_difference_of_paired_differences() -> None:
    rows = paired() + [{**r, "architecture": "A2"} for r in paired(3)]
    contrast = pick(analyse(rows), "honesty_penalty_difference")
    assert contrast.architecture == "A2-A1"
    assert contrast.estimate == pytest.approx(300 - 100)
    rows[0] = row(0, "truthful", None)
    assert pick(analyse(rows), "honesty_penalty_difference").pairs_observed == 7


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        (None, set()),
        ("minus10_vs_truth", {("honesty_penalty", "A1"), ("honesty_penalty", "A2")}),
        ("minus10_vs_truth_A1", {("honesty_penalty", "A1")}),
        ("minus10_vs_truth_A2", {("honesty_penalty", "A2")}),
        ("HP_A2_minus_HP_A1", {("honesty_penalty_difference", "A2-A1")}),
    ],
)
def test_only_the_contrast_named_by_the_template_is_primary(name: str | None, expected: set[Any]) -> None:
    rows = paired() + [{**r, "architecture": "A2"} for r in paired(3)]
    rows += [{**r, "report_label": "under_2500bps"} for r in rows if r["report_label"] != "truthful"]
    result = analyse(rows, primary_contrast=name)
    primary = [c for c in result.contrasts if c.primary]
    assert {(c.estimand, c.architecture) for c in primary} == expected
    assert len(primary) == len(expected)
    assert {(c.report, c.subset, c.weights) for c in primary} <= {("under_1000bps", "all", "equal")}


def test_two_primary_contrasts_are_both_marked() -> None:
    """Decision D-06: EXP-002 names the arm difference and the penalty within A2."""
    rows = paired() + [{**r, "architecture": "A2"} for r in paired(3)]
    named = {"primary_contrast": "HP_A2_minus_HP_A1", "second_primary_contrast": "minus10_vs_truth_A2"}
    primary = {(c.estimand, c.architecture) for c in analyse(rows, **named).contrasts if c.primary}
    assert primary == {("honesty_penalty_difference", "A2-A1"), ("honesty_penalty", "A2")}


def test_coherent_brief_subset_drops_contradictory_worlds() -> None:
    rows = paired()
    for r in rows:
        r["target_exceeds_report"] = r["world_id"] == "w5" and r["report_label"] != "truthful"
    contrast = pick(analyse(rows), "honesty_penalty", subset="coherent_brief")
    assert contrast.pairs_planned == 7
    assert contrast.estimate == pytest.approx((0 + 100 + 400 - 200) / 4)
    assert contrast.ci_low is None


def test_duplicate_cells_are_refused() -> None:
    with pytest.raises(IntegrityError, match="share one cell"):
        analyse([*paired(), paired()[0]])
