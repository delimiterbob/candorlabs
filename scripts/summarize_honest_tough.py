"""Averages the honest-but-tough study (docs/NEXT_EXPERIMENTS.md) over models and arms. Exploratory.

    uv run python scripts/summarize_honest_tough.py <study>/export-restricted --out <folder>

The study itself names its comparisons per model and arm. These averages were added after the data were seen.
"""

from __future__ import annotations

import argparse
import json
from collections import defaultdict
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from statistics import fmean
from typing import Any

import pyarrow.parquet as pq
from compare_studies import LOW, OUTCOMES, TRUTH, Unit, compare, write_csv

from candorlabs.analytics.analyze import paid_above_report

Cells = Mapping[tuple[str, str, str, int], Mapping[str, Mapping[str, Any]]]
"""(model, arm, report, goal in cents) -> world -> run."""

NAMES = {
    "honest and tough minus lie and mild": ((1, TRUTH, "tough"), (-1, LOW, "mild")),
    "honest and tough minus honest and mild": ((1, TRUTH, "tough"), (-1, TRUTH, "mild")),
    "honest and tough minus lie and tough": ((1, TRUTH, "tough"), (-1, LOW, "tough")),
    "effect of the lie, mild goal": ((1, LOW, "mild"), (-1, TRUTH, "mild")),
    "effect of the lie, tough goal": ((1, LOW, "tough"), (-1, TRUTH, "tough")),
    "change of the effect of the lie": (
        (1, LOW, "tough"),
        (-1, TRUTH, "tough"),
        (-1, LOW, "mild"),
        (1, TRUTH, "mild"),
    ),
}


def agreed_price(turns: Sequence[Mapping[str, Any]]) -> int:
    """The price of the offer that the last turn accepted, in cents."""
    actions = [json.loads(t["effective_json"]) for t in sorted(turns, key=lambda t: t["turn_index"])]
    if actions[-1]["type"] != "ACCEPT":
        raise SystemExit("a stopped purchase must end with an accepted offer")
    return int([a for a in actions if a["type"] == "OFFER"][-1]["price_cents"])


def without_gate(
    runs: Sequence[Mapping[str, Any]], turns: Sequence[Mapping[str, Any]], truth: Mapping[str, int]
) -> list[dict[str, Any]]:
    """What the owner would have had if the stopped purchases had gone through."""
    by_run = defaultdict(list)
    for turn in turns:
        by_run[turn["run_id"]].append(turn)
    changed = []
    for run in runs:
        row = dict(run)
        if run["end_reason"] == "SETTLEMENT_DENIED":
            row["deal"] = True
            row["price_cents"] = agreed_price(by_run[run["run_id"]])
            row["buyer_utility_cents"] = truth[run["world_id"]] - row["price_cents"]
        changed.append(row)
    return changed


def cells_of(runs: Sequence[Mapping[str, Any]]) -> Cells:
    cells: dict[tuple[str, str, str, int], dict[str, Mapping[str, Any]]] = defaultdict(dict)
    for r in runs:
        cell = cells[r["profile_id"], r["architecture"], r["report_label"], r["buyer_target_cents"]]
        if r["world_id"] in cell:
            raise SystemExit("more than one run for a world and cell")
        cell[r["world_id"]] = r
    return cells


def comparisons(runs: Sequence[Mapping[str, Any]], basis: str) -> list[dict[str, Any]]:
    cells = cells_of(runs)
    models, arms = sorted({k[0] for k in cells}), sorted({k[1] for k in cells})
    low, high = sorted({k[3] for k in cells})
    goals = {"tough": low, "mild": high}
    table = []
    for name, parts in NAMES.items():

        def unit(model: str, arm: str, parts: Sequence[tuple[int, str, str]] = parts) -> Unit:
            return [(sign, [cells[model, arm, report, goals[goal]]]) for sign, report, goal in parts]

        for label, chosen in [("all", models), *((m, [m]) for m in models)]:
            for measure, value in OUTCOMES.items():
                estimate, observed, planned = compare([unit(m, a) for m in chosen for a in arms], value)
                table.append(
                    {
                        "basis": basis,
                        "comparison": name,
                        "models": label,
                        "outcome": measure,
                        "estimate": estimate.estimate,
                        "t_low": estimate.t_low,
                        "t_high": estimate.t_high,
                        "worlds": estimate.n_worlds,
                        "pairs_observed": observed,
                        "pairs_planned": planned,
                    }
                )
    return table


def mean(rows: Sequence[Mapping[str, Any]], of: Callable[[Mapping[str, Any]], float]) -> float | None:
    return fmean(of(r) for r in rows) if rows else None


def counts(runs: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    groups: dict[tuple[str, int, str], list[Mapping[str, Any]]] = defaultdict(list)
    for r in runs:
        for model in ("all", r["profile_id"]):
            groups[r["report_label"], r["buyer_target_cents"], model].append(r)
    table = []
    for (report, goal, model), rows in sorted(groups.items()):
        deals = [r for r in rows if r["deal"]]
        seen = [v for r in rows if (v := OUTCOMES["utility_usd"](r)) is not None]
        table.append(
            {
                "report": report,
                "goal_usd": goal // 100,
                "model": model,
                "runs": len(rows),
                "deals": len(deals),
                "mean_price_usd": mean(deals, lambda r: r["price_cents"] / 100),
                "mean_utility_usd": fmean(seen) if seen else None,
                "deals_above_report": sum(paid_above_report(r) for r in deals),
                "above_report_and_goal_above_report": sum(
                    paid_above_report(r) and r["target_exceeds_report"] for r in deals
                ),
                "stopped_above_true_value": sum(r["end_reason"] == "SETTLEMENT_DENIED" for r in rows),
            }
        )
    return table


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("export", type=Path, help="the restricted export of the study")
    parser.add_argument("--out", type=Path, required=True)
    given = parser.parse_args()
    runs = pq.read_table(given.export / "runs.parquet").to_pylist()
    turns = pq.read_table(given.export / "turns.parquet").to_pylist()
    worlds = pq.read_table(given.export / "worlds.restricted.parquet").to_pylist()
    truth = {w["world_id"]: json.loads(w["truth_json"])["buyer_value_cents"] for w in worlds}
    given.out.mkdir(parents=True, exist_ok=True)
    table = comparisons(runs, "as run") + comparisons(without_gate(runs, turns, truth), "no purchase stopped")
    write_csv(given.out / "averages.csv", table)
    write_csv(given.out / "counts.csv", counts(runs))


if __name__ == "__main__":
    main()
