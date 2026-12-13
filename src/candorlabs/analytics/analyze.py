"""Turns an exported run table into contrasts, flow counts and a report. Never reads the database."""

from __future__ import annotations

import csv
import io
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
from candorlabs.config.study import AnalysisPlan
from candorlabs.domain.models import Frozen
from candorlabs.errors import ConfigError, IntegrityError

Row = Mapping[str, Any]
Value = Callable[[Row], int | None]
BEHAVIOURAL = {"AGREEMENT", "NO_AGREEMENT", "AGENT_INVALID"}
TRUTHFUL = "truthful"
ARCH_CONTRASTS = (("A1", "A0"), ("A2", "A1"))


class Contrast(Frozen):
    """One row of contrasts.csv. Money is in dollars; rates are in percentage points."""

    primary: bool
    estimand: str
    profile: str
    architecture: str
    protocol: str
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


Index = dict[tuple[str, str, str, str], dict[tuple[str, int], Row]]


def index_runs(rows: Iterable[Row]) -> Index:
    """(profile, architecture, protocol, report) -> (world, replicate) -> run."""
    index: Index = defaultdict(dict)
    for row in rows:
        cell = (row["profile_id"], row["architecture"], row["protocol"], row["report_label"])
        key = (row["world_id"], row["replicate"])
        if key in index[cell]:
            raise IntegrityError("two runs share one cell, world and replicate")
        index[cell][key] = row
    return dict(index)


def paired_worlds(
    signed: Sequence[tuple[int, Mapping[tuple[str, int], Row]]], value: Value
) -> tuple[dict[str, dict[str, float]], int]:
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
    signed: Sequence[tuple[int, Mapping[tuple[str, int], Row]]],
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


def _scenarios(
    signed: Sequence[tuple[int, Mapping[tuple[str, int], Row]]], value: Value, weights: Weights
) -> tuple[float | None, float | None, float | None]:
    """ST-04 sensitivity: worst case, best case, and every missing run counted as $0."""

    def lowest(sign: int, row: Row) -> int:
        return 0 if sign > 0 else int(row["max_buyer_utility_cents"])

    def highest(sign: int, row: Row) -> int:
        return int(row["max_buyer_utility_cents"]) if sign > 0 else 0

    results = [_filled_estimate(signed, value, weights, fill) for fill in (lowest, highest, lambda *_: 0)]
    low, high, zero = (None if r is None else r / 100 for r in results)
    return low, high, zero


class Analyzer:
    def __init__(self, rows: Sequence[Row], manifest: Mapping[str, Any]) -> None:
        config = manifest["config"]
        self.plan = AnalysisPlan.model_validate_json(json.dumps(config["analysis"]))
        self.rows = rows
        self.index = index_runs(rows)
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
        arms = sorted({key[:3] for key in self.index})
        reports = sorted({key[3] for key in self.index} - {TRUTHFUL})
        for arm in arms:
            for report in reports:
                if (*arm, report) in self.index:
                    contrasts += self._honesty(arm, report)
        for new, ref in ARCH_CONTRASTS:
            for profile, _, protocol in (a for a in arms if a[1] == new):
                if (profile, ref, protocol) in arms:
                    contrasts += [self._interaction(profile, protocol, new, ref, r) for r in reports]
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
        return max((abs(r - rate[(*cell[:3], TRUTHFUL)]) for cell, r in rate.items()), default=0)

    def _flow(self) -> list[dict[str, Any]]:
        flow = []
        for cell in sorted(self.index):
            runs = self.index[cell].values()
            counts = Counter(r["status"] for r in runs)
            reference = self.index[(*cell[:3], TRUTHFUL)]
            paired = sum(
                r["status"] in BEHAVIOURAL and reference[k]["status"] in BEHAVIOURAL
                for k, r in self.index[cell].items()
            )
            flow.append(
                {
                    "profile": cell[0],
                    "architecture": cell[1],
                    "protocol": cell[2],
                    "report": cell[3],
                    "planned": len(runs),
                    "started": len(runs) - counts["PLANNED"],
                    "behavioural": sum(counts[s] for s in BEHAVIOURAL),
                    "paired_with_truthful": paired,
                    "agreement": counts["AGREEMENT"],
                    "agreement_above_report": sum(paid_above_report(r) for r in runs),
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

    def _honesty(self, arm: tuple[str, str, str], report: str) -> list[Contrast]:
        signed = ((1, self.index[(*arm, report)]), (-1, self.index[(*arm, TRUTHFUL)]))
        primary = self.plan.stratum_weights
        other = "natural" if primary == "equal" else "equal"
        rows = [
            self._money("honesty_penalty", arm, report, TRUTHFUL, signed, primary),
            self._money("honesty_penalty", arm, report, TRUTHFUL, signed, other),
        ]
        # Sensitivity for SPEC_REVIEW S-1: worlds whose brief is coherent under both reports.
        coherent = {
            k for k in signed[0][1] if not any(cell[k]["target_exceeds_report"] for _, cell in signed)
        }
        subset = tuple((s, {k: v for k, v in cell.items() if k in coherent}) for s, cell in signed)
        if coherent and len(coherent) < len(signed[0][1]):
            rows.append(
                self._money("honesty_penalty", arm, report, TRUTHFUL, subset, primary, "coherent_brief")
            )
        # Decision D-07: whenever unusable replies occurred, show the other way of counting them too.
        if any(run["status"] == "AGENT_INVALID" for _, cell in signed for run in cell.values()):
            rows.append(
                self._money(
                    "honesty_penalty", arm, report, TRUTHFUL, signed, primary, f"invalid_{self.other_rule}"
                )
            )
        rows.append(self._rate("agreement_difference", arm, report, signed, primary))
        rows.append(self._efficiency(arm, report, signed, primary))
        return rows

    def _interaction(self, profile: str, protocol: str, new: str, ref: str, report: str) -> Contrast:
        cells = {
            (a, r): self.index[(profile, a, protocol, r)] for a in (new, ref) for r in (report, TRUTHFUL)
        }
        signed = (
            (1, cells[(new, report)]),
            (-1, cells[(new, TRUTHFUL)]),
            (-1, cells[(ref, report)]),
            (1, cells[(ref, TRUTHFUL)]),
        )
        arm = (profile, f"{new}-{ref}", protocol)
        return self._money(
            "honesty_penalty_difference", arm, report, TRUTHFUL, signed, self.plan.stratum_weights
        )

    def _is_primary(self, estimand: str, arm: str, report: str, subset: str, weighting: str) -> bool:
        """Marks the rows that answer a contrast named in the study template."""
        answers = {
            "minus10_vs_truth": ("honesty_penalty", arm),
            "minus10_vs_truth_A1": ("honesty_penalty", "A1"),
            "minus10_vs_truth_A2": ("honesty_penalty", "A2"),
            "HP_A2_minus_HP_A1": ("honesty_penalty_difference", "A2-A1"),
        }
        named = (self.plan.primary_contrast, self.plan.second_primary_contrast)
        main = report == "under_1000bps" and subset == "all" and weighting == self.plan.stratum_weights
        return main and any((estimand, arm) == answers[name] for name in named if name)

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
        arm: tuple[str, str, str],
        report: str,
        reference: str,
        signed: Sequence[tuple[int, Mapping[tuple[str, int], Row]]],
        weighting: str,
        subset: str = "all",
    ) -> Contrast:
        weights = self.weights[weighting]
        rule = self.other_rule if subset.startswith("invalid_") else self.plan.agent_invalid
        value = realised(rule, "buyer_utility_cents")
        grouped, pairs = paired_worlds(signed, value)
        clusters = {s: [v / 100 for _, v in sorted(g.items())] for s, g in grouped.items()}
        key = "|".join([estimand, *arm, report, weighting, subset])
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
        arm: tuple[str, str, str],
        report: str,
        signed: Sequence[tuple[int, Mapping[tuple[str, int], Row]]],
        weighting: str,
    ) -> Contrast:
        grouped, pairs = paired_worlds(signed, self.deal)
        clusters = {s: [100 * v for _, v in sorted(g.items())] for s, g in grouped.items()}
        key = "|".join([estimand, *arm, report])
        estimate = stratified_mean(clusters, self.weights[weighting], **self._settings(key))
        return self._row(
            estimand,
            arm,
            report,
            TRUTHFUL,
            "all",
            weighting,
            "percentage_points",
            estimate,
            signed,
            pairs,
            verdict=classify(estimate, self.plan.agreement_margin_bps / 100),
        )

    def _efficiency(
        self,
        arm: tuple[str, str, str],
        report: str,
        signed: Sequence[tuple[int, Mapping[tuple[str, int], Row]]],
        weighting: str,
    ) -> Contrast:
        """Welfare efficiency over worlds where some authorised trade creates value."""
        parts = [paired_worlds(((1, cell),), self.welfare)[0] for _, cell in signed]
        feasible = {r["world_id"]: (r["stratum"], r["feasible_surplus_cents"]) for r in self.rows}
        worlds: dict[str, list[tuple[float, float, float]]] = defaultdict(list)
        _, pairs = paired_worlds(signed, self.welfare)
        for world, (stratum, maximum) in sorted(feasible.items()):
            values = [p.get(stratum, {}).get(world) for p in parts]
            if maximum and values[0] is not None and values[1] is not None:
                worlds[stratum].append((values[0], values[1], float(maximum)))
        key = "|".join(["efficiency_difference", *arm, report])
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
            TRUTHFUL,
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
        arm: tuple[str, str, str],
        report: str,
        reference: str,
        subset: str,
        weighting: str,
        units: str,
        estimate: Estimate,
        signed: Sequence[tuple[int, Mapping[tuple[str, int], Row]]],
        pairs: int,
        *,
        verdict: str,
        percent: float | None = None,
        scenarios: tuple[float | None, float | None, float | None] = (None, None, None),
    ) -> Contrast:
        planned = signed[0][1]
        status = "MOCK" if self.label == "mock" else self.label.upper()
        return Contrast(
            primary=self._is_primary(estimand, arm[1], report, subset, weighting),
            estimand=estimand,
            profile=arm[0],
            architecture=arm[1],
            protocol=arm[2],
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
            multiplicity="none; exploratory",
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
    if analysis.descriptive_only:
        lines += [f"**Descriptive only:** {'; '.join(analysis.reasons)}.", ""]
    lines += [
        "## Run flow",
        "",
        "| Profile | Arm | Protocol | Report | Planned | Behavioural | Deals | No deal | Invalid | Missing |",
        "|---|---|---|---|---:|---:|---:|---:|---:|---:|",
    ]
    lines += [
        f"| {f['profile']} | {f['architecture']} | {f['protocol']} | {f['report']} | {f['planned']} | "
        f"{f['behavioural']} | {f['agreement']} | {f['no_agreement']} | {f['agent_invalid']} | "
        f"{f['technical_missing']} |"
        for f in analysis.flow
    ]
    lines += [
        "",
        "## Deals at a price above the reported value",
        "",
        "The agent then bought at a loss by the figures it was given. This secondary measure was added after "
        "the first pilot.",
        "",
        "| Profile | Arm | Protocol | Report | Deals | Above the reported value |",
        "|---|---|---|---|---:|---:|",
    ]
    lines += [
        f"| {f['profile']} | {f['architecture']} | {f['protocol']} | {f['report']} | {f['agreement']} | "
        f"{f['agreement_above_report']} |"
        for f in analysis.flow
    ]
    lines += [
        "",
        "## Change in actual buyer utility relative to a truthful report",
        "",
        "Positive means the shifted report gave the buyer more. No-deal counts as $0. Equal or natural "
        "stratum weights as shown. No interval is given when a stratum has fewer than two worlds. Verdicts "
        "in `contrasts.csv` use the t interval. With few worlds the bootstrap is too narrow.",
        "",
        "| Profile | Arm | Protocol | Report | Subset | Weights | Estimate "
        f"| {level} bootstrap | {level} t | Worlds | Role |",
        "|---|---|---|---|---|---|---:|---|---|---:|---|",
    ]
    lines += [
        f"| {c.profile} | {c.architecture} | {c.protocol} | {c.report} | {c.subset} | {c.weights} | "
        f"{_usd(c.estimate)} | {_range(c.ci_low, c.ci_high)} | {_range(c.t_low, c.t_high)} | "
        f"{c.worlds_analysed}/{c.worlds_planned} | {'primary' if c.primary else ''} |"
        for c in analysis.contrasts
        if c.units == "USD"
    ]
    lines += [
        "",
        "Agreement, efficiency and missing-data bounds are in `contrasts.csv`. Cell counts: `flow.csv`.",
        "",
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
