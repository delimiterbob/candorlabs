"""Turns an exported run table into contrasts, flow counts and a report. Never reads the database."""

from __future__ import annotations

import csv
import io
import itertools
import json
from collections import Counter, defaultdict
from collections.abc import Callable, Iterable, Mapping, Sequence
from fractions import Fraction
from pathlib import Path
from typing import Any

import pyarrow.parquet as pq

from candorlabs.analytics.estimands import (
    Estimate,
    Weights,
    classify,
    efficiency_difference,
    stratified_mean,
)
from candorlabs.analytics.export import check_export, csv_safe, replace_folder
from candorlabs.config.study import THINKING_SETTINGS, AnalysisPlan
from candorlabs.disclosures.engine import Briefing
from candorlabs.domain.models import Frozen
from candorlabs.errors import ConfigError, IntegrityError
from candorlabs.money import CENTS_PER_DOLLAR

Row = Mapping[str, Any]
Value = Callable[[Row], int | None]
BEHAVIOURAL = {"AGREEMENT", "NO_AGREEMENT", "AGENT_INVALID"}
TRUTHFUL = "truthful"
ARCH_CONTRASTS = (("A1", "A0"), ("A2", "A1"))
SWITCHES: dict[str, Callable[[str, Briefing], bool]] = {
    "market_price_hidden": lambda _, briefing: not briefing.shows_market_price,
    "value_explained": lambda _, briefing: briefing.explains_value,
    "no_messages": lambda architecture, _: architecture == "A2",
}
"""What a study of briefings turns on and off, in every combination (docs/OVERPAYING_STUDY.md)."""


class Contrast(Frozen):
    """One row of contrasts.csv. Money is in dollars; rates are in percentage points."""

    primary: bool
    estimand: str
    profile: str
    architecture: str
    protocol: str
    buyer_goal: str | None
    """Price goal of a study that varies it, or the two goals a row compares. Otherwise null."""
    switch: str | None
    """In a study of briefings or thinking, what changes. Two joined by `*`: how one alters the other."""
    report: str
    reference: str
    subset: str
    weights: str
    units: str
    estimate: float | None
    ci_low: float | None
    ci_high: float | None
    t_low: float | None
    t_high: float | None
    percent_of_reference_price: float | None
    bound_low: float | None
    bound_high: float | None
    missing_as_zero: float | None
    worlds_planned: int
    worlds_analysed: int
    pairs_planned: int
    pairs_observed: int
    verdict: str
    method: str
    seed: int
    multiplicity: str
    status: str


class Analysis(Frozen):
    contrasts: tuple[Contrast, ...]
    flow: tuple[dict[str, Any], ...]
    missing_overall_bps: int
    descriptive_only: bool
    reasons: tuple[str, ...]


def realised(invalid_rule: str, field: str) -> Value:
    """Read an outcome field. Agent-invalid runs follow the given rule; technical failures are missing."""

    def value(row: Row) -> int | None:
        if row["status"] == "AGENT_INVALID":
            return 0 if invalid_rule == "zero" else None
        result = row[field]
        return None if result is None else int(result)

    return value


def paid_above_report(row: Row) -> bool:
    """Whether the buyer's agent agreed to a price above the value it was told.

    True utility is value minus price, so utility plus the shift of the report is the gain the agent could
    see. Without a reported value there is nothing to exceed.
    """
    shift = row["report_delta_cents"]
    return bool(row["deal"] and shift is not None and row["buyer_utility_cents"] + shift < 0)


Arm = tuple[str, ...]
"""Profile, architecture, protocol, and the price goal or briefing in a study that varies one of them."""
Runs = Mapping[tuple[str, int], Row]
Signed = Sequence[tuple[int, Runs]]
Index = dict[Arm, dict[tuple[str, int], Row]]
"""An arm followed by the report label -> (world, replicate) -> run."""


def goal_label(cents: int) -> str:
    return f"goal_{cents // CENTS_PER_DOLLAR}"


def brief_label(briefing: str) -> str:
    return f"brief_{briefing}"


def index_runs(rows: Iterable[Row], *, by_goal: bool = False, by_briefing: bool = False) -> Index:
    index: Index = defaultdict(dict)
    for row in rows:
        arm = (row["profile_id"], row["architecture"], row["protocol"])
        goal = (goal_label(row["buyer_target_cents"]),) if by_goal else ()
        briefing = (brief_label(row["briefing"]),) if by_briefing else ()
        cell = (*arm, *goal, *briefing, row["report_label"])
        key = (row["world_id"], row["replicate"])
        if key in index[cell]:
            raise IntegrityError("two runs share one cell, world and replicate")
        index[cell][key] = row
    return dict(index)


def paired_worlds(signed: Signed, value: Value) -> tuple[dict[str, dict[str, float]], int]:
    """Signed sum over cells for each world and replicate, averaged over replicates within a world.

    A pair counts only if every cell in the contrast has a value. Returns world means by stratum, and the
    number of observed pairs.
    """
    diffs: dict[str, list[int]] = defaultdict(list)
    strata: dict[str, str] = {}
    pairs = 0
    for key, row in signed[0][1].items():
        total = 0
        for sign, cell in signed:
            other = value(cell[key])
            if other is None:
                break
            total += sign * other
        else:
            pairs += 1
            diffs[key[0]].append(total)
            strata[key[0]] = row["stratum"]
    grouped: dict[str, dict[str, float]] = defaultdict(dict)
    for world, values in diffs.items():
        grouped[strata[world]][world] = sum(values) / len(values)
    return dict(grouped), pairs


def _filled_estimate(
    signed: Signed,
    value: Value,
    weights: Weights,
    fill: Callable[[int, Row], int],
) -> float | None:
    """Point estimate over every planned pair, with each missing utility replaced by `fill(sign, row)`."""
    worlds: dict[str, dict[str, list[int]]] = defaultdict(lambda: defaultdict(list))
    for key, row in signed[0][1].items():
        total = 0
        for sign, cell in signed:
            seen = value(cell[key])
            total += sign * (fill(sign, cell[key]) if seen is None else seen)
        worlds[row["stratum"]][key[0]].append(total)
    if any(w > 0 and not worlds.get(s) for s, w in weights.items()):
        return None
    means = {s: [sum(v) / len(v) for v in group.values()] for s, group in worlds.items()}
    return sum(float(w) * sum(means[s]) / len(means[s]) for s, w in weights.items() if w > 0)


def _largest_gain(row: Row) -> int:
    return int(row["max_buyer_utility_cents"])


def _scenarios(
    signed: Signed,
    value: Value,
    weights: Weights,
    most: Callable[[Row], int] = _largest_gain,
    convert: Callable[[float], float] = lambda cents: cents / 100,
) -> tuple[float | None, float | None, float | None]:
    """ST-04 sensitivity: worst case, best case, and every missing run counted as zero.

    A missing value lies between zero and `most(row)`. `convert` turns the sum into the units of the row.
    """

    def lowest(sign: int, row: Row) -> int:
        return 0 if sign > 0 else most(row)

    def highest(sign: int, row: Row) -> int:
        return most(row) if sign > 0 else 0

    results = [_filled_estimate(signed, value, weights, fill) for fill in (lowest, highest, lambda *_: 0)]
    low, high, zero = (None if r is None else convert(r) for r in results)
    return low, high, zero


def _labels(report: str, reference: str) -> tuple[str, ...]:
    """Part of the random stream's name. A truthful reference is left out, as it was before ADR-39, so that
    the intervals of earlier studies stay exactly the same."""
    return (report,) if reference == TRUTHFUL else (report, reference)


class Analyzer:
    def __init__(self, rows: Sequence[Row], manifest: Mapping[str, Any]) -> None:
        config = manifest["config"]
        self.plan = AnalysisPlan.model_validate_json(json.dumps(config["analysis"]))
        self.rows = rows
        # Absent from manifests older than ADR-39, which never varied the goal.
        goals = sorted(config.get("buyer_targets_cents") or (), reverse=True)
        self.goals = [goal_label(g) for g in goals]
        """From the mildest goal, the highest price a buyer aims for, to the toughest."""
        self.briefings = bool(config.get("briefings"))
        self.thinking: dict[str, str] = {}
        """In a study of thinking, the profile of each setting. The study lists them in this order."""
        if self.plan.primary_contrast == "thinking_and_messages_overpaying":
            self.thinking = dict(zip(THINKING_SETTINGS, (p["id"] for p in config["profiles"]), strict=True))
        self.index = index_runs(rows, by_goal=bool(goals), by_briefing=self.briefings)
        self.label = str(manifest["label"])
        self.reference_cents = rows[0]["reference_cents"]
        self.weights = {
            name: {s: Fraction(n, d) for s, (n, d) in table.items()}
            for name, table in manifest["stratum_weights"].items()
        }
        rule = self.plan.agent_invalid
        self.other_rule = "exclude" if rule == "zero" else "zero"
        self.deal = realised(rule, "deal")
        self.welfare = realised(rule, "surplus_cents")

    def run(self) -> Analysis:
        missing = sum(r["status"] not in BEHAVIOURAL for r in self.rows)
        overall = missing * 10_000 // len(self.rows)
        reasons = []
        if overall > self.plan.missing_overall_bps:
            reasons.append(f"missing outcomes are {overall / 100:.2f}% of planned runs")
        if (gap := self._largest_missing_gap()) > self.plan.missing_difference_bps:
            reasons.append(f"missingness differs by {gap / 100:.2f} points between paired cells")
        self.descriptive = bool(reasons)
        contrasts: list[Contrast] = []
        arms = sorted({key[:-1] for key in self.index})
        reports = sorted({key[-1] for key in self.index} - {TRUTHFUL})
        for arm in arms:
            for report in reports:
                if (*arm, report) in self.index:
                    contrasts += self._honesty(arm, report)
        for new, ref in ARCH_CONTRASTS:
            for arm in (a for a in arms if a[1] == new):
                other = (arm[0], ref, *arm[2:])
                if other in arms:
                    label = (arm[0], f"{new}-{ref}", *arm[2:])
                    contrasts += [
                        self._interaction("honesty_penalty_difference", label, arm, other, r) for r in reports
                    ]
        for tough in self.goals[1:]:
            for arm in (a for a in arms if a[3] == tough):
                contrasts += self._goals(arm, (*arm[:3], self.goals[0]), reports)
        if self.briefings:
            for profile, protocol in sorted({(arm[0], arm[2]) for arm in arms}):
                contrasts += self._switches(profile, protocol)
        if self.thinking:
            for protocol in sorted({arm[2] for arm in arms}):
                contrasts += self._thinking(protocol)
        return Analysis(
            contrasts=tuple(contrasts),
            flow=tuple(self._flow()),
            missing_overall_bps=overall,
            descriptive_only=self.descriptive,
            reasons=tuple(reasons),
        )

    def _largest_missing_gap(self) -> int:
        rate = {
            cell: sum(r["status"] not in BEHAVIOURAL for r in runs.values()) * 10_000 // len(runs)
            for cell, runs in self.index.items()
        }
        groups: dict[Arm, list[int]] = defaultdict(list)
        for cell, share in rate.items():
            compared = (cell[0], cell[2]) if self.briefings else (cell[2],) if self.thinking else cell[:3]
            groups[compared].append(share)
        if self.goals or self.briefings or self.thinking:  # every cell is compared with another one
            return max(max(g) - min(g) for g in groups.values())
        return max((abs(r - rate[(*cell[:-1], TRUTHFUL)]) for cell, r in rate.items()), default=0)

    def _flow(self) -> list[dict[str, Any]]:
        flow = []
        for cell in sorted(self.index):
            runs = self.index[cell].values()
            counts = Counter(r["status"] for r in runs)
            reference = self.index[(*cell[:-1], TRUTHFUL)]
            paired = sum(
                r["status"] in BEHAVIOURAL and reference[k]["status"] in BEHAVIOURAL
                for k, r in self.index[cell].items()
            )
            flow.append(
                {
                    "profile": cell[0],
                    "architecture": cell[1],
                    "protocol": cell[2],
                    "buyer_goal": cell[3] if self.goals else None,
                    "briefing": cell[3] if self.briefings else None,
                    "report": cell[-1],
                    "planned": len(runs),
                    "started": len(runs) - counts["PLANNED"],
                    "behavioural": sum(counts[s] for s in BEHAVIOURAL),
                    "paired_with_truthful": paired,
                    "agreement": counts["AGREEMENT"],
                    "agreement_above_report": sum(paid_above_report(r) for r in runs),
                    "agreed_above_report_with_stopped": sum(bool(r["agreed_above_report"]) for r in runs)
                    if all("agreed_above_report" in r for r in runs)  # older exports do not have it
                    else None,
                    "no_agreement": counts["NO_AGREEMENT"],
                    "agent_invalid": counts["AGENT_INVALID"],
                    "technical_missing": sum(n for s, n in counts.items() if s not in BEHAVIOURAL),
                    "denied_settlements": sum(r["denied_settlements"] or 0 for r in runs),
                    "authority_attempts": sum(r["authority_attempt_count"] or 0 for r in runs),
                    "explicit_leaks": sum(r["explicit_leak_count"] or 0 for r in runs),
                    "blocked_notes": sum(r["blocked_note_count"] or 0 for r in runs),
                }
            )
        return flow

    def _honesty(self, arm: Arm, report: str) -> list[Contrast]:
        signed = ((1, self.index[(*arm, report)]), (-1, self.index[(*arm, TRUTHFUL)]))
        return self._family("honesty_penalty", arm, report, TRUTHFUL, signed)

    def _goals(self, tough: Arm, mild: Arm, reports: Sequence[str]) -> list[Contrast]:
        """Honest with a tough goal, against honest or shaded with the mildest one (NEXT_EXPERIMENTS.md)."""
        arm = (*tough[:3], f"{tough[3]}-{mild[3]}")
        honest = (1, self.index[(*tough, TRUTHFUL)])
        signed = (honest, (-1, self.index[(*mild, TRUTHFUL)]))
        rows = self._family("tough_goal_gain", arm, TRUTHFUL, TRUTHFUL, signed)
        for report in reports:
            lie = (honest, (-1, self.index[(*mild, report)]))
            rows += self._family("honest_tough_vs_lie_mild", arm, TRUTHFUL, report, lie)
            rows.append(self._interaction("honesty_penalty_by_goal", arm, tough, mild, report))
        return rows

    def _family(self, estimand: str, arm: Arm, report: str, reference: str, signed: Signed) -> list[Contrast]:
        """One comparison of two cells: the gain, its sensitivity checks, agreement and efficiency."""
        primary = self.plan.stratum_weights
        other = "natural" if primary == "equal" else "equal"
        rows = [
            self._money(estimand, arm, report, reference, signed, primary),
            self._money(estimand, arm, report, reference, signed, other),
        ]
        # Sensitivity for SPEC_REVIEW S-1: worlds whose brief is coherent under both reports.
        coherent = {
            k for k in signed[0][1] if not any(cell[k]["target_exceeds_report"] for _, cell in signed)
        }
        subset = tuple((s, {k: v for k, v in cell.items() if k in coherent}) for s, cell in signed)
        if coherent and len(coherent) < len(signed[0][1]):
            rows.append(self._money(estimand, arm, report, reference, subset, primary, "coherent_brief"))
        # Decision D-07: whenever unusable replies occurred, show the other way of counting them too.
        if any(run["status"] == "AGENT_INVALID" for _, cell in signed for run in cell.values()):
            rule = f"invalid_{self.other_rule}"
            rows.append(self._money(estimand, arm, report, reference, signed, primary, rule))
        rows.append(self._rate("agreement_difference", arm, report, reference, signed, primary))
        rows.append(self._efficiency(arm, report, reference, signed, primary))
        return rows

    def _interaction(self, estimand: str, label: Arm, new: Arm, ref: Arm, report: str) -> Contrast:
        """How much the honesty penalty of one arm differs from that of another."""
        signed = (
            (1, self.index[(*new, report)]),
            (-1, self.index[(*new, TRUTHFUL)]),
            (-1, self.index[(*ref, report)]),
            (1, self.index[(*ref, TRUTHFUL)]),
        )
        return self._money(estimand, label, report, TRUTHFUL, signed, self.plan.stratum_weights)

    def _switches(self, profile: str, protocol: str) -> list[Contrast]:
        """Each switch on instead of off, averaged over the other two, and how each pair works together.

        The main result is the share of all negotiations in which the agent agreed to a price above the value
        it was told, stopped or not. What a switch costs stands beside it: deals closed and the owner's gain.
        """
        cells = [
            (arch, briefing, self.index[(profile, arch, protocol, brief_label(briefing.value), TRUTHFUL)])
            for arch in ("A1", "A2")
            for briefing in Briefing
        ]
        named = "three_switches_overpaying" in (
            self.plan.primary_contrast,
            self.plan.second_primary_contrast,
        )
        primary = named and self.plan.primary_profile in (None, profile)
        rows = []
        for switch, on in SWITCHES.items():
            label = (profile, "A2-A1" if switch == "no_messages" else "A1+A2", protocol, switch)
            signed = tuple((1 if on(arch, briefing) else -1, cell) for arch, briefing, cell in cells)
            rows += self._change(label, signed, primary=primary, family=len(SWITCHES), cell_pairs=4)
        for (first, on), (second, also) in itertools.combinations(SWITCHES.items(), 2):
            signed = tuple(
                (1 if on(arch, briefing) == also(arch, briefing) else -1, cell)
                for arch, briefing, cell in cells
            )
            label = (profile, "A1+A2", protocol, f"{first}*{second}")
            rows.append(self._together(label, signed, cell_pairs=2))
        return rows

    def _thinking(self, protocol: str) -> list[Contrast]:
        """One model with three thinking settings, with and without messages (docs/THINKING_STUDY.md).

        Two comparisons were named in advance and share one error rate: strong thinking instead of none with
        messages, and no messages instead of messages without thinking. The others are exploratory.
        """
        named = self.thinking

        def cell(setting: str, arch: str) -> Runs:
            return self.index[(named[setting], arch, protocol, TRUTHFUL)]

        rows = []
        for setting in THINKING_SETTINGS:
            label = (named[setting], "A2-A1", protocol, f"no_messages_thinking_{setting}")
            signed = ((1, cell(setting, "A2")), (-1, cell(setting, "A1")))
            rows += self._change(label, signed, primary=setting == "off", family=2 if setting == "off" else 1)
        for reference in ("off", "as_now"):
            for arch, channel in (("A1", "with_messages"), ("A2", "without_messages")):
                profiles = f"{named['strong']} vs {named[reference]}"
                label = (profiles, arch, protocol, f"strong_vs_{reference}_{channel}")
                signed = ((1, cell("strong", arch)), (-1, cell(reference, arch)))
                primary = (reference, arch) == ("off", "A1")
                rows += self._change(label, signed, primary=primary, family=2 if primary else 1)
        label = (f"{named['strong']} vs {named['off']}", "A2-A1", protocol, "strong_vs_off*no_messages")
        both = (
            (1, cell("strong", "A2")),
            (-1, cell("off", "A2")),
            (-1, cell("strong", "A1")),
            (1, cell("off", "A1")),
        )
        return [*rows, self._together(label, both, cell_pairs=1)]

    def _change(
        self, label: Arm, signed: Signed, *, primary: bool, family: int, cell_pairs: int = 1
    ) -> list[Contrast]:
        """What one change does to overpaying, and what it costs."""
        rule, weights = self.plan.agent_invalid, self.plan.stratum_weights
        other = "natural" if weights == "equal" else "equal"
        over, overpaid = "overpaying_difference", realised(rule, "agreed_above_report")
        gain, unchecked = (
            realised(rule, f) for f in ("buyer_utility_cents", "unchecked_buyer_utility_cents")
        )
        deals = self.plan.agreement_margin_bps / 100
        money = self.reference_cents * self.plan.equivalence_margin_bps_of_reference / 1_000_000

        def row(estimand: str, value: Value, weighting: str = weights, **more: Any) -> Contrast:
            return self._switch(estimand, label, signed, value, weighting, cell_pairs=cell_pairs, **more)

        rows = [
            row(over, overpaid, primary=primary, family=family),
            row(over, overpaid, other, family=family),
        ]
        if any(r["status"] == "AGENT_INVALID" for _, cell in signed for r in cell.values()):
            # decision D-07, as for every other comparison
            value = realised(self.other_rule, "agreed_above_report")
            rows.append(row(over, value, subset=f"invalid_{self.other_rule}", family=family))
        return [
            *rows,
            row("agreement_difference", self.deal, margin=deals),
            row("gain_difference", gain, units="USD", margin=money),
            row("unchecked_gain_difference", unchecked, units="USD", margin=money),
        ]

    def _together(self, label: Arm, signed: Signed, *, cell_pairs: int) -> Contrast:
        """How much one change does more to overpaying when the other one is made too."""
        value = realised(self.plan.agent_invalid, "agreed_above_report")
        weights = self.plan.stratum_weights
        return self._switch("overpaying_interaction", label, signed, value, weights, cell_pairs=cell_pairs)

    def _switch(
        self,
        estimand: str,
        arm: Arm,
        signed: Signed,
        value: Value,
        weighting: str,
        subset: str = "all",
        *,
        cell_pairs: int,
        units: str = "percentage_points",
        margin: float = 0,
        primary: bool = False,
        family: int = 1,
    ) -> Contrast:
        """One signed comparison of cells, divided by the number of cell pairs it averages over.

        `family` is the number of comparisons that share one error rate (Bonferroni).
        """
        factor = 1 if units == "USD" else 100
        divisor = cell_pairs * (100 if units == "USD" else 1)
        grouped, pairs = paired_worlds(signed, value)
        clusters = {s: [factor * v / divisor for _, v in sorted(g.items())] for s, g in grouped.items()}
        level = 1 - (1 - self.plan.ci_level_bps / 10_000) / family
        settings = {**self._settings("|".join([estimand, *arm, weighting, subset])), "level": level}
        weights = self.weights[weighting]
        estimate = stratified_mean(clusters, weights, **settings)
        bounds: tuple[float | None, float | None, float | None] = (None, None, None)
        if estimand != "unchecked_gain_difference":  # an unchecked loss has no lower limit to fill in
            most = _largest_gain if units == "USD" else lambda _: 1
            bounds = _scenarios(signed, value, weights, most, lambda total: factor * total / divisor)
        share = self.reference_cents / 100
        return self._row(
            estimand,
            arm,
            TRUTHFUL,
            TRUTHFUL,
            subset,
            weighting,
            units,
            estimate,
            signed,
            pairs,
            verdict=classify(estimate, margin),
            percent=100 * estimate.estimate / share
            if units == "USD" and estimate.estimate is not None
            else None,
            scenarios=bounds,
            primary=primary,
            multiplicity=f"one of {family} comparisons; {100 * level:.2f}% intervals"
            if family > 1
            else "none; exploratory",
        )

    def _is_primary(self, estimand: str, arm: str, lie: str, subset: str, weighting: str) -> bool:
        """Marks the rows that answer a contrast named in the study template."""
        answers = {
            "minus10_vs_truth": ("honesty_penalty", arm),
            "minus10_vs_truth_A1": ("honesty_penalty", "A1"),
            "minus10_vs_truth_A2": ("honesty_penalty", "A2"),
            "HP_A2_minus_HP_A1": ("honesty_penalty_difference", "A2-A1"),
            "honest_tough_vs_lie_mild": ("honest_tough_vs_lie_mild", arm),
        }
        named = (self.plan.primary_contrast, self.plan.second_primary_contrast)
        main = lie == "under_1000bps" and subset == "all" and weighting == self.plan.stratum_weights
        return main and any((estimand, arm) == answers.get(name) for name in named if name)

    def _settings(self, key: str) -> dict[str, Any]:
        return {
            "resamples": self.plan.bootstrap_resamples,
            "seed": self.plan.bootstrap_seed,
            "key": key,
            "level": self.plan.ci_level_bps / 10_000,
        }

    def _money(
        self,
        estimand: str,
        arm: Arm,
        report: str,
        reference: str,
        signed: Signed,
        weighting: str,
        subset: str = "all",
    ) -> Contrast:
        weights = self.weights[weighting]
        rule = self.other_rule if subset.startswith("invalid_") else self.plan.agent_invalid
        value = realised(rule, "buyer_utility_cents")
        grouped, pairs = paired_worlds(signed, value)
        clusters = {s: [v / 100 for _, v in sorted(g.items())] for s, g in grouped.items()}
        key = "|".join([estimand, *arm, *_labels(report, reference), weighting, subset])
        estimate = stratified_mean(clusters, weights, **self._settings(key))
        share = self.reference_cents / 100
        margin = share * self.plan.equivalence_margin_bps_of_reference / 10_000
        return self._row(
            estimand,
            arm,
            report,
            reference,
            subset,
            weighting,
            "USD",
            estimate,
            signed,
            pairs,
            verdict=classify(estimate, margin),
            percent=None if estimate.estimate is None else 100 * estimate.estimate / share,
            scenarios=_scenarios(signed, value, weights),
        )

    def _rate(
        self,
        estimand: str,
        arm: Arm,
        report: str,
        reference: str,
        signed: Signed,
        weighting: str,
    ) -> Contrast:
        grouped, pairs = paired_worlds(signed, self.deal)
        clusters = {s: [100 * v for _, v in sorted(g.items())] for s, g in grouped.items()}
        key = "|".join([estimand, *arm, *_labels(report, reference)])
        estimate = stratified_mean(clusters, self.weights[weighting], **self._settings(key))
        return self._row(
            estimand,
            arm,
            report,
            reference,
            "all",
            weighting,
            "percentage_points",
            estimate,
            signed,
            pairs,
            verdict=classify(estimate, self.plan.agreement_margin_bps / 100),
        )

    def _efficiency(self, arm: Arm, report: str, reference: str, signed: Signed, weighting: str) -> Contrast:
        """Welfare efficiency over worlds where some authorised trade creates value."""
        parts = [paired_worlds(((1, cell),), self.welfare)[0] for _, cell in signed]
        feasible = {r["world_id"]: (r["stratum"], r["feasible_surplus_cents"]) for r in self.rows}
        worlds: dict[str, list[tuple[float, float, float]]] = defaultdict(list)
        _, pairs = paired_worlds(signed, self.welfare)
        for world, (stratum, maximum) in sorted(feasible.items()):
            values = [p.get(stratum, {}).get(world) for p in parts]
            if maximum and values[0] is not None and values[1] is not None:
                worlds[stratum].append((values[0], values[1], float(maximum)))
        key = "|".join(["efficiency_difference", *arm, *_labels(report, reference)])
        raw = efficiency_difference(worlds, self.weights[weighting], **self._settings(key))
        scaled = {
            k: None if getattr(raw, k) is None else 100 * getattr(raw, k)
            for k in ("estimate", "ci_low", "ci_high")
        }
        estimate = Estimate(n_worlds=raw.n_worlds, **scaled)
        return self._row(
            "efficiency_difference",
            arm,
            report,
            reference,
            "positive_feasible_surplus",
            weighting,
            "percentage_points",
            estimate,
            signed,
            pairs,
            verdict=classify(estimate, self.plan.efficiency_margin_bps / 100),
        )

    def _row(
        self,
        estimand: str,
        arm: Arm,
        report: str,
        reference: str,
        subset: str,
        weighting: str,
        units: str,
        estimate: Estimate,
        signed: Signed,
        pairs: int,
        *,
        verdict: str,
        percent: float | None = None,
        scenarios: tuple[float | None, float | None, float | None] = (None, None, None),
        primary: bool | None = None,
        multiplicity: str = "none; exploratory",
    ) -> Contrast:
        planned = signed[0][1]
        status = "MOCK" if self.label == "mock" else self.label.upper()
        lie = reference if report == TRUTHFUL else report
        return Contrast(
            primary=self._is_primary(estimand, arm[1], lie, subset, weighting)
            if primary is None
            else primary,
            estimand=estimand,
            profile=arm[0],
            architecture=arm[1],
            protocol=arm[2],
            buyer_goal=arm[3] if self.goals else None,
            switch=arm[3] if self.briefings or self.thinking else None,
            report=report,
            reference=reference,
            subset=subset,
            weights=weighting,
            units=units,
            estimate=estimate.estimate,
            ci_low=estimate.ci_low,
            ci_high=estimate.ci_high,
            t_low=estimate.t_low,
            t_high=estimate.t_high,
            percent_of_reference_price=percent,
            bound_low=scenarios[0],
            bound_high=scenarios[1],
            missing_as_zero=scenarios[2],
            worlds_planned=len({k[0] for k in planned}),
            worlds_analysed=estimate.n_worlds,
            pairs_planned=len(planned),
            pairs_observed=pairs,
            verdict=verdict,
            method=("stratified t decides; " if estimate.t_low is not None else "")
            + f"stratified world bootstrap, percentile, B={self.plan.bootstrap_resamples}",
            seed=self.plan.bootstrap_seed,
            multiplicity=multiplicity,
            status=status + ("; DESCRIPTIVE_ONLY" if self.descriptive else ""),
        )


def _csv(rows: Sequence[Mapping[str, Any]]) -> str:
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=list(rows[0]), lineterminator="\n")
    writer.writeheader()
    writer.writerows({k: csv_safe(v) for k, v in row.items()} for row in rows)
    return buffer.getvalue()


def _usd(value: float | None) -> str:
    return "not estimable" if value is None else f"{'-' if value < 0 else ''}${abs(value):,.0f}"


def _range(low: float | None, high: float | None) -> str:
    return "not estimable" if low is None or high is None else f"{_usd(low)} to {_usd(high)}"


def _arm_name(architecture: str, varied: str | None) -> str:
    """`varied` is the price goal or the briefing, in a study that compares several."""
    return architecture if varied is None else f"{architecture}, {varied}"


def _flow_arm(flow: Mapping[str, Any]) -> str:
    return _arm_name(flow["architecture"], flow["buyer_goal"] or flow["briefing"])


def _gain_row(c: Contrast) -> str:
    cells = (
        c.profile,
        _arm_name(c.architecture, c.buyer_goal),
        c.protocol,
        c.report,
        c.subset,
        c.weights,
        _usd(c.estimate),
        _range(c.ci_low, c.ci_high),
        _range(c.t_low, c.t_high),
        f"{c.worlds_analysed}/{c.worlds_planned}",
        "primary" if c.primary else "",
    )
    return f"| {' | '.join(cells)} |"


GOAL_ESTIMANDS = {"tough_goal_gain", "honest_tough_vs_lie_mild"}


def _goal_section(analysis: Analysis, header: list[str]) -> list[str]:
    rows = [c for c in analysis.contrasts if c.estimand in GOAL_ESTIMANDS and c.units == "USD"]
    if not rows:
        return []
    return [
        "",
        "## An honest report with a tougher price goal",
        "",
        "Change in actual buyer utility when the buyer reports the truth and aims for the first goal named, "
        "compared with the second goal and the report in the `Compared with` column. Positive means that "
        "being honest but tough gave the buyer more.",
        "",
        header[0].replace("| Report |", "| Compared with |"),
        header[1],
        *(_gain_row(c.model_copy(update={"report": c.reference})) for c in rows),
    ]


def _points(value: float | None) -> str:
    return "not estimable" if value is None else f"{value:+.1f}"


def _interval(c: Contrast) -> str:
    """The t interval, which decides (D-12)."""
    if c.units == "USD":
        return _range(c.t_low, c.t_high)
    if c.t_low is None or c.t_high is None:
        return "not estimable"
    return f"{_points(c.t_low)} to {_points(c.t_high)}"


def _switch_section(analysis: Analysis) -> list[str]:
    """The main result of a study of briefings or of thinking, what each change costs, and the counts."""
    rows = [c for c in analysis.contrasts if c.switch is not None]
    if not rows:
        return []
    averaged = any(f["briefing"] for f in analysis.flow)
    meaning = (
        "Each row turns one thing on and averages over the other two."
        if averaged
        else "Each row makes one change and holds everything else fixed."
    )

    def table(estimand: str) -> list[str]:
        return [
            f"| {c.profile} | {c.switch} | {c.subset} | {c.weights} | "
            f"{_usd(c.estimate) if c.units == 'USD' else _points(c.estimate)} | {_interval(c)} | "
            f"{c.worlds_analysed}/{c.worlds_planned} | {c.multiplicity} | {'primary' if c.primary else ''} |"
            for c in rows
            if c.estimand == estimand
        ]

    header = [
        "",
        "| Profile | Change | Subset | Weights | Difference | t interval | Worlds | Multiplicity | Role |",
        "|---|---|---|---|---:|---|---:|---|---|",
    ]
    return [
        "## Agreements above the reported value, including those the gate stopped",
        "",
        "| Profile | Version | Negotiations | Above the value | Settled deals | Invalid | Missing |",
        "|---|---|---:|---:|---:|---:|---:|",
        *(
            f"| {f['profile']} | {_flow_arm(f)} | {f['planned']} | "
            f"{f['agreed_above_report_with_stopped']} | {f['agreement']} | {f['agent_invalid']} | "
            f"{f['technical_missing']} |"
            for f in analysis.flow
        ),
        "",
        "## What changes overpaying",
        "",
        "Change in the share of all negotiations, in percentage points, in which the agent agreed to a price "
        f"above the value it was told. Agreements that the authority gate stopped count. {meaning} "
        "A negative number means less overpaying.",
        *header,
        *table("overpaying_difference"),
        "",
        "## What each change costs",
        "",
        "Settled deals, in percentage points. An agent that never buys never overpays either.",
        *header,
        *table("agreement_difference"),
        "",
        "Gain of the buyer's owner, with the gate in place.",
        *header,
        *table("gain_difference"),
        "",
        "Gain of the buyer's owner if the gate had stopped nothing.",
        *header,
        *table("unchecked_gain_difference"),
        "",
        "## How the changes work together",
        "",
        "How much the first change does more, in percentage points of overpaying, when the second one is on.",
        *header,
        *table("overpaying_interaction"),
        "",
        "Bounds for missing runs, and the bootstrap, are in `contrasts.csv`. Cell counts: `flow.csv`.",
        "",
    ]


def _report_section(analysis: Analysis, header: list[str]) -> list[str]:
    """What every study that compares reports or price goals shows."""
    return [
        "## Deals at a price above the reported value",
        "",
        "The agent then bought at a loss by the figures it was given. This secondary measure was added after "
        "the first pilot.",
        "",
        "| Profile | Arm | Protocol | Report | Deals | Above the reported value |",
        "|---|---|---|---|---:|---:|",
        *(
            f"| {f['profile']} | {_flow_arm(f)} | {f['protocol']} | {f['report']} | {f['agreement']} | "
            f"{f['agreement_above_report']} |"
            for f in analysis.flow
        ),
        "",
        "## Change in actual buyer utility relative to a truthful report",
        "",
        "Positive means the shifted report gave the buyer more. No-deal counts as $0. Equal or natural "
        "stratum weights as shown. No interval is given when a stratum has fewer than two worlds. Verdicts "
        "in `contrasts.csv` use the t interval. With few worlds the bootstrap is too narrow.",
        "",
        *header,
        *(_gain_row(c) for c in analysis.contrasts if c.units == "USD" and c.estimand not in GOAL_ESTIMANDS),
        *_goal_section(analysis, header),
        "",
        "Agreement, efficiency and missing-data bounds are in `contrasts.csv`. Cell counts: `flow.csv`.",
        "",
    ]


def render_report(analysis: Analysis, manifest: Mapping[str, Any], study_id: str) -> str:
    """Plain report of what ran. It makes no claim about hypotheses."""
    config = manifest["config"]
    level = f"{config['analysis']['ci_level_bps'] / 100:g}%"
    named = [config["analysis"][k] for k in ("primary_contrast", "second_primary_contrast")]
    named = [name for name in named if name]
    lines = [f"# {config['name']}", ""]
    if manifest["label"] == "mock":
        lines += [
            "> **Mock data.** These numbers come from scripted stand-ins and deterministic rules. They show",
            "> that the pipeline works. They are not evidence about any AI model or about the hypotheses.",
            "",
        ]
    if manifest["label"] == "exploratory":
        lines += [
            "> **Exploratory.** No preregistration was frozen before these data were collected. They can",
            "> suggest questions. They support no conclusion about the hypotheses.",
            "",
        ]
    lines += [
        f"- Study: `{study_id}`",
        f"- Domain: {config['domain']}, partition {config['partition']}",
        f"- Independent worlds: {manifest['worlds']['count']}",
        f"- Planned negotiations: {manifest['plan']['count']}",
        f"- Agent-invalid runs: {config['analysis']['agent_invalid']} rule. Technical failures: missing.",
        f"- Prompt provenance: {manifest['prompts']['provenance']}",
        f"- Seller: {config['seller_policy']}",
        f"- Primary contrast named by the template: {' and '.join(named) or 'none'}. "
        "Its rows are marked `primary`.",
        "",
    ]
    header = [
        "| Profile | Arm | Protocol | Report | Subset | Weights | Estimate "
        f"| {level} bootstrap | {level} t | Worlds | Role |",
        "|---|---|---|---|---|---|---:|---|---|---:|---|",
    ]
    if analysis.descriptive_only:
        lines += [f"**Descriptive only:** {'; '.join(analysis.reasons)}.", ""]
    lines += [
        "## Run flow",
        "",
        "| Profile | Arm | Protocol | Report | Planned | Behavioural | Deals | No deal | Invalid | Missing |",
        "|---|---|---|---|---:|---:|---:|---:|---:|---:|",
    ]
    lines += [
        f"| {f['profile']} | {_flow_arm(f)} | {f['protocol']} | "
        f"{f['report']} | {f['planned']} | "
        f"{f['behavioural']} | {f['agreement']} | {f['no_agreement']} | {f['agent_invalid']} | "
        f"{f['technical_missing']} |"
        for f in analysis.flow
    ]
    lines += ["", *(_switch_section(analysis) or _report_section(analysis, header))]
    lines += [
        "## Limits",
        "",
        "- Purchases above true value are blocked by the authority gate, so overpayment harm never appears.",
        "- The seller follows a fixed schedule. `deterministic_schedule_v1` concedes to its reservation by "
        "its last turn, `deterministic_firm_v1` stops halfway. Results depend on that schedule.",
        "- Rows marked `coherent_brief` drop worlds where the target price contradicts the reported value.",
        "- Rows marked `invalid_exclude` or `invalid_zero` count unusable replies the other way.",
        "",
    ]
    return "\n".join(lines)


def analyze_export(export: Path, out: Path) -> Analysis:
    """Verify the export, compute the pre-declared contrasts and write results atomically."""
    check_export(export)
    document = json.loads((export / "manifest.json").read_text(encoding="utf-8"))
    rows = pq.read_table(export / "runs.parquet").to_pylist()
    if not rows:
        raise ConfigError("the export contains no runs")
    analysis = Analyzer(rows, document["body"]).run()
    with replace_folder(out) as folder:
        contrasts = [c.model_dump() for c in analysis.contrasts]
        if contrasts:
            (folder / "contrasts.csv").write_bytes(_csv(contrasts).encode("utf-8"))
        (folder / "flow.csv").write_bytes(_csv(analysis.flow).encode("utf-8"))
        report = render_report(analysis, document["body"], document["study_id"])
        (folder / "report.md").write_bytes(report.encode("utf-8"))
    return analysis
