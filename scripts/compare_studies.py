"""Compares finished studies that share the same worlds, as fixed in docs/EXPANSION_ANALYSIS.md. Exploratory.

    uv run python scripts/compare_studies.py --out <folder> pilot=<export> settings-reports=<export> ...

Reads only the exports. Every comparison is paired by world and uses the planned estimator.
"""

from __future__ import annotations

import argparse
import csv
from collections import defaultdict
from collections.abc import Callable, Iterable, Mapping, Sequence
from fractions import Fraction
from functools import partial
from pathlib import Path
from statistics import fmean
from typing import Any

import pyarrow.parquet as pq

from candorlabs.analytics.analyze import paid_above_report
from candorlabs.analytics.estimands import Estimate, stratified_mean
from candorlabs.domain.models import Stratum

Row = Mapping[str, Any]
Cell = Mapping[str, Row]
"""One run for each world."""
Unit = Sequence[tuple[int, Sequence[Cell]]]
"""A signed sum of cells. Cells in one list are repetitions of each other and are averaged."""
Index = dict[tuple[str, str, str, str], dict[str, Row]]
Arm = Callable[[str], Sequence[Cell]]
"""One model in one arm and setting: the cells for a given report."""

WEIGHTS = {s.value: Fraction(1, len(Stratum)) for s in Stratum}
TRUTH, LOW, DEEP = "truthful", "under_1000bps", "under_2500bps"
DOSES = ("under_500bps", LOW, "under_1500bps", DEEP)
ARMS = ("A1", "A2")
BASE = ("pilot", "settings-reports")
FIRM, HIGH, RULE = "settings-firm-seller", "settings-effort", "controls"
"""`controls` is the fixed-rule buyer without AI against the generous seller."""


def outcome(of: Callable[[Row], float]) -> Callable[[Row], float | None]:
    def value(row: Row) -> float | None:
        if row["status"] == "AGENT_INVALID":
            return 0.0
        return None if row["deal"] is None else of(row)

    return value


OUTCOMES: dict[str, Callable[[Row], float | None]] = {
    "utility_usd": outcome(lambda r: r["buyer_utility_cents"] / 100),
    "deal_share": outcome(lambda r: float(r["deal"])),
    "paid_above_report_share": outcome(lambda r: float(paid_above_report(r))),
}


def select(rows: Iterable[Row], leave_out: Iterable[str] = (), skip_unusable: bool = False) -> list[Row]:
    """The two checks on unusable replies: without a model, or with unusable runs as missing instead of $0."""
    kept = [row for row in rows if row["profile_id"] not in set(leave_out)]
    if skip_unusable:
        kept = [
            {**r, "status": "SKIPPED", "deal": None} if r["status"] == "AGENT_INVALID" else r for r in kept
        ]
    return kept


def index_studies(studies: Mapping[str, Iterable[Row]]) -> Index:
    """(study, model, arm, report) -> world -> run. Refuses studies that do not share their worlds."""
    index: Index = defaultdict(dict)
    worlds: dict[str, set[tuple[str, str, int]]] = {}
    for study, rows in studies.items():
        worlds[study] = set()
        for row in rows:
            cell = index[study, row["profile_id"], row["architecture"], row["report_label"]]
            if row["replicate"] != 0 or row["world_id"] in cell:
                raise SystemExit(f"{study}: more than one run for a world and cell")
            cell[row["world_id"]] = row
            worlds[study].add((row["world_id"], row["stratum"], row["reference_cents"]))
    if len({frozenset(w) for w in worlds.values()}) != 1:
        raise SystemExit("the studies do not share the same worlds")
    return dict(index)


def unit_value(unit: Unit, world: str, value: Callable[[Row], float | None]) -> float | None:
    total = 0.0
    for sign, cells in unit:
        seen = [v for c in cells if world in c and (v := value(c[world])) is not None]
        if not seen:
            return None
        total += sign * fmean(seen)
    return total


def compare(units: Sequence[Unit], value: Callable[[Row], float | None]) -> tuple[Estimate, int, int]:
    """Average over units within each world, then over worlds. Returns also observed and planned pairs."""
    strata = {w: row["stratum"] for unit in units for _, cells in unit for c in cells for w, row in c.items()}
    clusters: dict[str, list[float]] = defaultdict(list)
    observed = 0
    for world in sorted(strata):
        seen = [v for unit in units if (v := unit_value(unit, world, value)) is not None]
        observed += len(seen)
        if seen:
            clusters[strata[world]].append(fmean(seen))
    estimate = stratified_mean(clusters, WEIGHTS, resamples=200, seed=1, key="compare", level=0.95)
    return estimate, observed, len(units) * len(strata)


class Comparison:
    def __init__(self, index: Index) -> None:
        self.index = index
        self.rows: list[dict[str, Any]] = []
        self.low = sorted({m for s, m, *_ in index if s not in {FIRM, HIGH, RULE}})
        self.repeated = sorted({m for s, m, *_ in index if s == "settings-reports"})

    def cells(self, studies: Iterable[str], model: str, arm: str, report: str) -> Sequence[Cell]:
        found = [self.index[key] for s in studies if (key := (s, model, arm, report)) in self.index]
        if not found:
            raise SystemExit(f"no run of {model} in {arm} with {report}")
        return found

    def base(self, model: str, arm: str, report: str) -> Sequence[Cell]:
        """The model at effort low against the generous seller. The pilot models have two runs of it."""
        others = {s for s, *_ in self.index} - {FIRM, HIGH, RULE}
        return self.cells(sorted(others), model, arm, report)

    def add(self, question: int, name: str, units: Sequence[Unit]) -> None:
        for label in OUTCOMES:
            estimate, observed, planned = compare(units, OUTCOMES[label])
            self.rows.append(
                {
                    "question": question,
                    "comparison": name,
                    "outcome": label,
                    "estimate": estimate.estimate,
                    "t_low": estimate.t_low,
                    "t_high": estimate.t_high,
                    "worlds": estimate.n_worlds,
                    "pairs_observed": observed,
                    "pairs_planned": planned,
                }
            )

    def effect_and_change(self, question: int, name: str, pairs: Sequence[tuple[Arm, Arm]]) -> None:
        """A setting against its reference with honest reports, and how it changes the effect of a lie."""
        self.add(question, f"{name}, honest", [[(1, new(TRUTH)), (-1, old(TRUTH))] for new, old in pairs])
        for report in (LOW, DEEP):
            units = [
                [(1, new(report)), (-1, new(TRUTH)), (-1, old(report)), (1, old(TRUTH))] for new, old in pairs
            ]
            self.add(question, f"{name}, change of the effect of {report}", units)

    def run(self) -> list[dict[str, Any]]:
        base, self.rows = self.base, []
        for report in (LOW, DEEP):

            def lie(model: str, report: str = report) -> list[Unit]:
                return [[(1, base(model, a, report)), (-1, base(model, a, TRUTH))] for a in ARMS]

            self.add(1, f"{report}, all {len(self.low)} models", [u for m in self.low for u in lie(m)])
            for model in self.low:
                self.add(1, f"{report}, {model}", lie(model))
        self.effect_and_change(
            4,
            "A2 against A1, all models",
            [(partial(base, m, "A2"), partial(base, m, "A1")) for m in self.low],
        )
        self.beyond_the_rule()
        self.settings()
        return self.rows

    def beyond_the_rule(self) -> None:
        """Question 9. The fixed rule shows what the game itself does to a buyer who is told a lie."""
        if not any(s == RULE for s, *_ in self.index):
            return
        rule = partial(self.cells, [RULE], "none", "CONTROL")
        for report in (LOW, DEEP):
            self.add(9, f"{report}, fixed rule alone", [[(1, rule(report)), (-1, rule(TRUTH))]])
            for names, label in [(self.low, f"all {len(self.low)} models")] + [([m], m) for m in self.low]:
                units: list[Unit] = [
                    [
                        (1, self.base(m, a, report)),
                        (-1, self.base(m, a, TRUTH)),
                        (-1, rule(report)),
                        (1, rule(TRUTH)),
                    ]
                    for m in names
                    for a in ARMS
                ]
                self.add(9, f"{report}, {label} minus fixed rule", units)

    def parts(self) -> list[dict[str, Any]]:
        """Question 10. Dollars per planned pair, split by what happened to the deal. The parts add up."""
        utility = OUTCOMES["utility_usd"]
        table = []
        for (study, model, arm, report), cell in sorted(self.index.items()):
            honest = self.index.get((study, model, arm, TRUTH))
            if report == TRUTH or honest is None:
                continue
            sums = {"price_on_shared_deals": 0.0, "deals_gained": 0.0, "deals_lost": 0.0}
            counts = dict.fromkeys(sums, 0)
            pairs = 0
            for world, row in cell.items():
                before, after = utility(honest[world]), utility(row)
                if before is None or after is None:
                    continue
                pairs += 1
                had, has = bool(honest[world]["deal"]), bool(row["deal"])
                if had or has:
                    part = "price_on_shared_deals" if had and has else "deals_gained" if has else "deals_lost"
                    sums[part] += after - before
                    counts[part] += 1
            table.append(
                {"study": study, "model": model, "architecture": arm, "report": report, "pairs": pairs}
                | {f"{k}_count": v for k, v in counts.items()}
                | {f"{k}_usd": v / pairs if pairs else None for k, v in sums.items()}
                | {"total_usd": sum(sums.values()) / pairs if pairs else None}
            )
        return table

    def settings(self) -> None:
        models = self.repeated
        if models:
            base = partial(self.cells, BASE[1:])  # All its cells ran in one random order.
            for dose in DOSES:
                for names, label in [(models, "pilot models")] + [([m], m) for m in models]:
                    units: list[Unit] = [
                        [(1, base(m, a, dose)), (-1, base(m, a, TRUTH))] for m in names for a in ("A0", *ARMS)
                    ]
                    self.add(2, f"{dose}, {label}", units)
            self.effect_and_change(
                3,
                "A1 against A0, pilot models",
                [(partial(base, m, "A1"), partial(base, m, "A0")) for m in models],
            )
            if "pilot" in {s for s, *_ in self.index}:
                again: list[Unit] = [
                    [(1, self.cells(BASE[1:], m, a, r)), (-1, self.cells(BASE[:1], m, a, r))]
                    for m in models
                    for a in ARMS
                    for r in (TRUTH, LOW, DEEP)
                ]
                self.add(5, "repetition minus pilot", again)
        for question, study, suffix, name in (
            (6, FIRM, "", "firm against generous seller"),
            (7, HIGH, "-effort-high", "effort high against low"),
        ):
            found = sorted({m.removesuffix(suffix) for s, m, *_ in self.index if s == study})
            for group, label in [(found, "pilot models")] + [([m], m) for m in found] if found else []:
                self.effect_and_change(
                    question,
                    f"{name}, {label}",
                    [
                        (
                            partial(self.cells, [study], m + suffix, a),
                            partial(self.base, m, a),
                        )
                        for m in group
                        for a in ARMS
                    ],
                )

    def counts(self) -> list[dict[str, Any]]:
        """Question 8, and the plain numbers behind everything else."""
        table = []
        for (study, model, arm, report), cell in sorted(self.index.items()):
            rows = list(cell.values())
            table.append(
                {
                    "study": study,
                    "model": model,
                    "architecture": arm,
                    "report": report,
                    "runs": len(rows),
                    "deals": sum(bool(r["deal"]) for r in rows),
                    "deals_above_report": sum(paid_above_report(r) for r in rows if r["deal"]),
                    "unusable": sum(r["status"] == "AGENT_INVALID" for r in rows),
                    "missing": sum(r["deal"] is None and r["status"] != "AGENT_INVALID" for r in rows),
                    "mean_utility_usd": fmean(
                        [v for r in rows if (v := OUTCOMES["utility_usd"](r)) is not None] or [float("nan")]
                    ),
                }
            )
        return table

    def repeats(self) -> dict[str, Any]:
        """Question 5: how often the same model in the same cell and world ends the same way."""
        same = both = 0
        squares = []
        for (study, *cell), runs in self.index.items():
            if study != BASE[1] or (BASE[0], *cell) not in self.index:
                continue
            first = self.index[BASE[0], cell[0], cell[1], cell[2]]
            for world, row in runs.items():
                a, b = (OUTCOMES["utility_usd"](r) for r in (first[world], row))
                if a is None or b is None:
                    continue
                both += 1
                same += bool(first[world]["deal"]) == bool(row["deal"])
                squares.append((a - b) ** 2)
        spread = (fmean(squares) / 2) ** 0.5 if squares else None
        return {"pairs": both, "same_deal_or_no_deal": same, "chance_sd_of_one_run_usd": spread}


def write_csv(path: Path, rows: Sequence[Mapping[str, Any]]) -> None:
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("studies", nargs="+", help="name=export folder")
    parser.add_argument("--leave-out", action="append", default=[], metavar="MODEL", help="profile ID")
    parser.add_argument("--skip-unusable", action="store_true", help="unusable runs are missing, not $0")
    given = parser.parse_args()
    folders = dict(item.split("=", 1) for item in given.studies)
    rows = {n: pq.read_table(Path(f) / "runs.parquet").to_pylist() for n, f in folders.items()}
    unknown = set(given.leave_out) - {row["profile_id"] for study in rows.values() for row in study}
    if unknown:
        raise SystemExit(f"no such model: {', '.join(sorted(unknown))}")
    comparison = Comparison(
        index_studies({n: select(r, given.leave_out, given.skip_unusable) for n, r in rows.items()})
    )
    given.out.mkdir(parents=True, exist_ok=True)
    write_csv(given.out / "comparisons.csv", comparison.run())
    write_csv(given.out / "counts.csv", comparison.counts())
    write_csv(given.out / "parts.csv", comparison.parts())
    write_csv(given.out / "repeats.csv", [comparison.repeats()])


if __name__ == "__main__":
    main()
