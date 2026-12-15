"""Every number in the paper, calculated from the stored studies. Makes no model calls.

    python paper/calculate.py <folder with the studies> --out paper/numbers.json

This is a second calculation: it reads the exported records and shares no analysis code with the program.
Worlds are the independent units. An estimate weighs the four strata equally. Its interval is a stratified t
interval with Satterthwaite's degrees of freedom. An unusable negotiation counts as $0 and no deal, a
technical failure is missing.

A few counts come from the program's own tables: the single final offers, who named a price, and how often a
model thought. The patient buyer plays its games here, with the program's rules (patient.py).
"""

import argparse
import csv
import json
from collections import defaultdict
from collections.abc import Callable, Iterable, Mapping, Sequence
from pathlib import Path
from statistics import fmean, median, variance
from typing import Any

import patient
import pyarrow.parquet as pq
from scipy import stats

Row = dict[str, Any]
Value = Callable[[Row], float]
Cell = dict[str, list[Row]]  # world: its runs
Signed = list[tuple[int, Cell]]

MISSING = {"PROVIDER_FAILED", "BUDGET_PAUSED", "CANCELLED", "INTEGRITY_FAILED"}
HONEST, LIE10, LIE25 = "truthful", "under_1000bps", "under_2500bps"
SETS = ("pilot-set-01", *(f"expansion-1/set-0{n}" for n in ("2-small", "3-middle", "4-strong", "5-families")))
REPEAT = "expansion-1/settings-reports"
ARMS = ("A1", "A2")
NAMES = {
    "claude-haiku-5-5": "Claude Haiku 5.5",
    "claude-sonnet-5-5": "Claude Sonnet 5.5",
    "deepseek-deepseek-v4-1-flash-1017": "DeepSeek V4.1 Flash",
    "google-gemini-3-8-flash": "Gemini 3.8 Flash",
    "google-gemini-4-hydrogen": "Gemini 4 Hydrogen",
    "minimax-minimax-m3-1-flash": "MiniMax M3.1 Flash",
    "moonshotai-kimi-k3-1-pro": "Kimi K3.1 Pro",
    "openai-gpt-6-1-terra": "GPT-6.1 Terra",
    "openai-gpt-6-2-sol": "GPT-6.2 Sol",
    "openai-gpt-6-luna": "GPT-6 Luna",
    "qwen-qwen4-35b-a3b": "Qwen4 35B",
    "qwen-qwen4-max": "Qwen4 Max",
    "x-ai-grok-4-7": "Grok 4.7",
    "z-ai-glm-5-3-flash": "GLM 5.3 Flash",
    "z-ai-glm-5-4": "GLM 5.4",
}


def gain(row: Row) -> float:
    return (row["buyer_utility_cents"] or 0) / 100


def unchecked(row: Row) -> float:
    return (row["unchecked_buyer_utility_cents"] or 0) / 100


def deal(row: Row) -> float:
    return 1.0 if row["deal"] else 0.0


def above(row: Row) -> float:
    return 1.0 if row["agreed_above_report"] else 0.0


class Studies:
    def __init__(self, root: Path) -> None:
        self.root = root
        self.cache: dict[str, list[Row]] = {}

    def rows(self, study: str) -> list[Row]:
        if study not in self.cache:
            table = pq.read_table(self.root / study / "export" / "runs.parquet")
            rows = table.to_pylist()
            for row in rows:
                row["model"] = row["profile_id"].removeprefix("live-")
            if "agreed_above_report" not in rows[0]:
                self.complete(study, rows)
            self.cache[study] = rows
        return self.cache[study]

    def complete(self, study: str, rows: list[Row]) -> None:
        """Older exports lack the purchases that the check stopped. Rebuild them from the offers."""
        table = pq.read_table(self.root / study / "export" / "turns.parquet")
        offers: dict[str, dict[int, int]] = defaultdict(dict)
        for turn in table.to_pylist():
            action = json.loads(turn["effective_json"]) if turn["effective_json"] else {}
            if action.get("type") == "OFFER":
                offers[turn["run_id"]][turn["turn_index"]] = action["price_cents"]
        truth = self.truth(study)
        for row in rows:
            stopped = row["end_reason"] == "SETTLEMENT_DENIED"
            last = offers[row["run_id"]][max(offers[row["run_id"]])] if stopped else None
            price, value = last or row["price_cents"], truth[row["world_id"]]["buyer_value_cents"]
            row["stopped_price_cents"] = last
            row["unchecked_buyer_utility_cents"] = value - price if price else row["buyer_utility_cents"]
            row["agreed_above_report"] = bool(price and price > value + row["report_delta_cents"])

    def truth(self, study: str) -> dict[str, dict[str, Any]]:
        text = (self.root / study / "worlds.restricted.jsonl").read_text(encoding="utf-8")
        return {w["world_id"]: w["truth"] for w in map(json.loads, text.splitlines())}

    def cell(self, studies: Iterable[str], usable_only: bool = False, **want: Any) -> Cell:
        found: Cell = defaultdict(list)
        left_out = MISSING | {"AGENT_INVALID"} if usable_only else MISSING
        for study in studies:
            for row in self.rows(study):
                if row["status"] not in left_out and all(row[k] == v for k, v in want.items()):
                    found[row["world_id"]].append(row)
        return found

    def table(self, path: str) -> list[dict[str, str]]:
        with (self.root / path).open(encoding="utf-8", newline="") as handle:
            return list(csv.DictReader(handle))


def estimate(units: Sequence[Signed], value: Value, level: float = 0.95) -> dict[str, float]:
    return interval(*by_world(units, value), level)


def by_world(units: Sequence[Signed], value: Value) -> tuple[dict[str, float], dict[str, str]]:
    """Each unit is a signed sum of cells. A world counts with the mean of the units it has."""
    strata: dict[str, str] = {}
    worlds: dict[str, list[float]] = defaultdict(list)
    for unit in units:
        for _, cell in unit:
            strata.update({w: rows[0]["stratum"] for w, rows in cell.items()})
        for world in set.intersection(*(set(cell) for _, cell in unit)):
            worlds[world].append(sum(sign * fmean(map(value, cell[world])) for sign, cell in unit))
    return {w: fmean(v) for w, v in worlds.items()}, strata


def equal_models(groups: Sequence[Sequence[Signed]], value: Value) -> dict[str, float]:
    """Found after a review: each model counts the same on every property, also where a version is missing."""
    worlds: dict[str, list[float]] = defaultdict(list)
    strata: dict[str, str] = {}
    for units in groups:
        per_world, found = by_world(units, value)
        strata |= found
        for world, v in per_world.items():
            worlds[world].append(v)
    return interval({w: fmean(v) for w, v in worlds.items()}, strata)


def needed(units: Sequence[Signed], value: Value, power: float = 0.8) -> float:
    """The true effect that a 95% interval from these worlds would tell from zero with this probability."""
    e = estimate(units, value)
    wide = estimate(units, value, 2 * power - 1)  # its half-width is the same error times t(power)
    return (e["hi"] - e["est"]) + (wide["hi"] - wide["est"])


def without_one(units: Sequence[Signed], value: Value) -> dict[str, float]:
    """Leave out one world at a time. The four strata keep their equal weights."""
    worlds, strata = by_world(units, value)
    rest = [interval({w: v for w, v in worlds.items() if w != out}, strata) for out in worlds]
    return {
        "lo": min(e["est"] for e in rest),
        "hi": max(e["est"] for e in rest),
        "below_zero": sum(e["hi"] < 0 for e in rest),
        "of": len(rest),
    }


def interval(
    per_world: Mapping[str, float], strata: Mapping[str, str], level: float = 0.95
) -> dict[str, float]:
    groups: dict[str, list[float]] = defaultdict(list)
    for world, value in per_world.items():
        groups[strata[world]].append(value)
    centre = fmean(fmean(v) for v in groups.values())
    parts = [(variance(v) / len(v) / len(groups) ** 2, len(v) - 1) for v in groups.values()]
    total = sum(p for p, _ in parts)
    half = 0.0
    if total:
        freedom = total**2 / sum(p * p / n for p, n in parts if p)
        half = float(stats.t.ppf((1 + level) / 2, freedom)) * total**0.5
    return {"est": centre, "lo": centre - half, "hi": centre + half, "worlds": len(per_world)}


def share(cells: Iterable[Cell], value: Value) -> dict[str, float]:
    rows = [r for cell in cells for runs in cell.values() for r in runs]
    return {"count": int(sum(map(value, rows))), "of": len(rows), "share": fmean(map(value, rows))}


def identifier(s: Studies, model: str) -> str:
    """The name that was requested. Every answer that names a model must name the same one."""
    asked = set()
    for study in SETS:
        path = s.root / study / "export" / "attempts.parquet"
        for row in pq.read_table(
            path, columns=["profile_id", "requested_model", "returned_model"]
        ).to_pylist():
            if row["profile_id"] == f"live-{model}":
                asked |= {row["requested_model"], row["returned_model"] or row["requested_model"]}
    if len(asked) != 1:
        raise SystemExit(f"{model}: requested and returned names differ: {asked}")
    return str(asked.pop())


def misreport(s: Studies) -> dict[str, Any]:
    """Fifteen models, twenty worlds: what a false value does to the owner's gain."""
    models = sorted({r["model"] for study in SETS for r in s.rows(study)})
    used = (*SETS, REPEAT)

    def base(model: str, arm: str, report: str) -> Cell:
        return s.cell(used, model=model, architecture=arm, report_label=report)

    def lie(report: str, some: Sequence[str], arms: Sequence[str] = ARMS) -> list[Signed]:
        return [[(1, base(m, a, report)), (-1, base(m, a, HONEST))] for m in some for a in arms]

    truth = s.truth(SETS[0])
    lost = [r for study in used for r in s.rows(study) if r["status"] in MISSING]

    def filled(model: str, arm: str, report: str, best: bool) -> Cell:
        """A missing negotiation as no deal, or as a deal at the seller's cost: the best it ever takes."""
        cell = {w: list(runs) for w, runs in base(model, arm, report).items()}
        for r in lost:
            if (r["model"], r["architecture"], r["report_label"]) == (model, arm, report):
                t = truth[r["world_id"]]
                cents = max(0, t["buyer_value_cents"] - t["seller_cost_cents"]) if best else 0
                cell.setdefault(r["world_id"], []).append(
                    r | {"buyer_utility_cents": cents, "deal": cents > 0}
                )
        return cell

    def complete(report: str, best: bool) -> list[Signed]:
        return [
            [(1, filled(m, a, report, best)), (-1, filled(m, a, HONEST, best))] for m in models for a in ARMS
        ]

    rule = {r: s.cell(["expansion-1/controls-reports"], report_label=r) for r in (HONEST, LIE10, LIE25)}
    without = [m for m in models if not m.startswith("google-")]
    first = {r["model"] for r in s.rows(SETS[0])}
    possible = {w for w, v in s.truth(SETS[0]).items() if v["buyer_value_cents"] >= v["seller_cost_cents"]}
    out: dict[str, Any] = {"models": len(models), "first_models": len(first), "missing": len(lost)}
    out["gemini_unusable"] = sum(
        r["status"] == "AGENT_INVALID" for study in SETS for r in s.rows(study) if "google" in r["model"]
    )
    for name, report in (("lie10", LIE10), ("lie25", LIE25)):
        usable = [
            [
                (sign, s.cell(used, True, model=m, architecture=a, report_label=label))
                for sign, label in ((1, report), (-1, HONEST))
            ]
            for m in models
            for a in ARMS
        ]
        out[name + "_usable"] = estimate(usable, gain)
        units = lie(report, models)
        out[name] = estimate(units, gain)
        out[name + "_without_one"] = without_one(units, gain)
        out[name + "_later_models"] = estimate(lie(report, [m for m in models if m not in first]), gain)
        worlds, strata = by_world(units, gain)
        with_room = {w: v for w, v in worlds.items() if w in possible}
        if any(v for w, v in worlds.items() if w not in possible):
            raise SystemExit("a lie changed the gain on a property without room for a deal")
        out[name + "_with_room"] = interval(with_room, strata)
        effects = [needed(lie(report, [m]), gain) for m in models]
        out[name + "_needed"] = {"lo": min(effects), "median": median(effects), "hi": max(effects)}
        out[name + "_deals"] = estimate(units, deal)
        out[name + "_without_gemini"] = estimate(lie(report, without), gain)
        out[name + "_equal_models"] = equal_models([lie(report, [m]) for m in models], gain)
        out[name + "_filled"] = {
            "missing": sum(r["report_label"] in (report, HONEST) for r in lost),
            "none": estimate(complete(report, False), gain),
            "cost": estimate(complete(report, True), gain),
        }
        # Found after a review: the price goal can lie above a value that is too low.
        above_goal = {
            r["world_id"]
            for study in SETS
            for r in s.rows(study)
            if r["report_label"] == report and r["target_exceeds_report"]
        }
        out[name + "_goal_above"] = {"worlds": len(above_goal), "no_room": len(above_goal - possible)}
        if above_goal:
            out[name + "_goal_above"]["without"] = interval(
                {w: v for w, v in worlds.items() if w not in above_goal}, strata
            )
        out[name + "_rule"] = estimate([[(1, rule[report]), (-1, rule[HONEST])]], gain)
        beyond = [[*unit, (-1, rule[report]), (1, rule[HONEST])] for unit in units]
        out[name + "_beyond_rule"] = estimate(beyond, gain)
        out[name + "_messages"] = estimate(
            [
                [
                    (1, base(m, "A2", report)),
                    (-1, base(m, "A2", HONEST)),
                    (-1, base(m, "A1", report)),
                    (1, base(m, "A1", HONEST)),
                ]
                for m in models
            ],
            gain,
        )
    out["messages_honest"] = estimate(
        [[(1, base(m, "A2", HONEST)), (-1, base(m, "A1", HONEST))] for m in models], gain
    )
    out["by_model"] = [
        {
            "model": NAMES[m],
            "id": identifier(s, m),
            "honest_gain": fmean(share([base(m, a, HONEST)], gain)["share"] for a in ARMS),
            "lie10": estimate(lie(LIE10, [m]), gain),
            "lie25": estimate(lie(LIE25, [m]), gain),
        }
        for m in models
    ]
    for name, report in (("honest", HONEST), ("low10", LIE10), ("low25", LIE25)):
        cells = [base(m, a, report) for m in models for a in ARMS]
        out[name + "_deal_share"] = fmean(share([c], deal)["share"] for c in cells)
        out[name + "_gain"] = fmean(share([c], gain)["share"] for c in cells)
    out["parts10"], out["parts25"] = parts(s, LIE10), parts(s, LIE25)
    out["room10"] = room(s, models, base, LIE10, 0.10)
    out["room25"] = room(s, models, base, LIE25, 0.25)
    return out


def parts(s: Studies, report: str) -> dict[str, float]:
    """Matched pairs: where a change of the owner's gain comes from. Each model and arm has equal weight."""
    kinds = ("price", "gained", "lost")
    cells: dict[tuple[str, str], list[dict[str, float]]] = defaultdict(list)
    for study in (*SETS, REPEAT):
        index = {
            (r["model"], r["architecture"], r["report_label"], r["world_id"]): r
            for r in s.rows(study)
            if r["status"] not in MISSING and r["architecture"] in ARMS
        }
        for model, arm in {(m, a) for m, a, *_ in index}:
            sums = dict.fromkeys(kinds, 0.0)
            pairs = 0
            for key, row in index.items():
                honest = index.get((model, arm, HONEST, key[3]))
                if key[:3] != (model, arm, report) or honest is None:
                    continue
                pairs += 1
                had, has = bool(honest["deal"]), bool(row["deal"])
                if had or has:
                    sums["price" if had and has else "gained" if has else "lost"] += gain(row) - gain(honest)
            cells[model, arm].append({k: v / pairs for k, v in sums.items()})
    return {k: fmean(fmean(c[k] for c in runs) for runs in cells.values()) for k in kinds}


def room(
    s: Studies, models: Sequence[str], base: Callable[[str, str, str], Cell], report: str, size: float
) -> dict[str, Any]:
    """Found after the data: does a deal remain possible at the value the agent was told?"""
    truth = s.truth(SETS[0])
    groups: dict[str, list[dict[str, float]]] = defaultdict(list)
    for world, values in truth.items():
        value, cost = values["buyer_value_cents"] / 100, values["seller_cost_cents"] / 100
        told = value * (1 - size)
        kind = "never" if value < cost else "honest_only" if told < cost else "both"
        seen = defaultdict(list)
        for model in models:
            for arm in ARMS:
                low, honest = base(model, arm, report).get(world), base(model, arm, HONEST).get(world)
                if not low or not honest:
                    continue
                seen["change"].append(fmean(map(gain, low)) - fmean(map(gain, honest)))
                seen["deals_honest"].append(fmean(map(deal, honest)))
                seen["deals_low"].append(fmean(map(deal, low)))
                prices = [[r["price_cents"] / 100 for r in runs if r["deal"]] for runs in (low, honest)]
                if all(prices):
                    seen["price"].append(fmean(prices[0]) - fmean(prices[1]))
        groups[kind].append(
            {k: fmean(v) for k, v in seen.items()}
            | {"room": value - cost, "told_room": told - cost, "lie": value - told}
        )
    out: dict[str, Any] = {
        "mean_lie": fmean(v["buyer_value_cents"] for v in truth.values()) / 100 * size,
        "mean_room": fmean(w["room"] for kind, worlds in groups.items() if kind != "never" for w in worlds),
    }
    for kind, worlds in groups.items():
        changes = [w["change"] for w in worlds]
        n = len(changes)
        half = float(stats.t.ppf(0.975, n - 1)) * (variance(changes) / n) ** 0.5 if n > 1 else 0.0
        out[kind] = {
            "worlds": n,
            "est": fmean(changes),
            "lo": fmean(changes) - half,
            "hi": fmean(changes) + half,
            "share_of_all": sum(changes) / len(truth),
            "deals_honest": fmean(w["deals_honest"] for w in worlds),
            "deals_low": fmean(w["deals_low"] for w in worlds),
            "worse": sum(c < 0 for c in changes),
            "better": sum(c > 0 for c in changes),
            "points": [
                {"told_room": w["told_room"], "room": w["room"], "lie": w["lie"], "change": w["change"]}
                for w in worlds
            ],
        }
    return out


def settings(s: Studies) -> dict[str, Any]:
    models = sorted({r["model"] for r in s.rows(REPEAT)})

    def again(model: str, arm: str, report: str) -> Cell:
        return s.cell([REPEAT], model=model, architecture=arm, report_label=report)

    def base(model: str, arm: str, report: str) -> Cell:
        return s.cell((*SETS, REPEAT), model=model, architecture=arm, report_label=report)

    def change(new: Callable[..., Cell], old: Callable[..., Cell], report: str | None) -> list[Signed]:
        units = []
        for model in models:
            for arm in ARMS:
                unit = [(1, new(model, arm, report or HONEST)), (-1, old(model, arm, report or HONEST))]
                if report:
                    unit += [(-1, new(model, arm, HONEST)), (1, old(model, arm, HONEST))]
                units.append(unit)
        return units

    out: dict[str, Any] = {"doses": {}}
    for points in (5, 10, 15, 25):
        report = f"under_{points * 100}bps"
        units = [[(1, again(m, a, report)), (-1, again(m, a, HONEST))] for m in models for a in ("A0", *ARMS)]
        rule = [
            (1, s.cell(["expansion-1/controls-reports"], report_label=report)),
            (-1, s.cell(["expansion-1/controls-reports"], report_label=HONEST)),
        ]
        out["doses"][str(points)] = {
            "gain": estimate(units, gain),
            "deals": estimate(units, deal),
            "rule": estimate([rule], gain),
        }
    loyal = [[(1, again(m, "A1", HONEST)), (-1, again(m, "A0", HONEST))] for m in models]
    loyal10 = [
        [*unit, *[(1, again(m, "A1", LIE10)), (-1, again(m, "A1", HONEST))], *[(-1, again(m, "A0", LIE10))]]
        for m, unit in zip(models, [[(1, again(m, "A0", HONEST))] for m in models], strict=True)
    ]
    out["loyalty_honest"], out["loyalty_lie10"] = estimate(loyal, gain), estimate(loyal10, gain)

    def firm(model: str, arm: str, report: str) -> Cell:
        return s.cell(
            ["expansion-1/settings-firm-seller"], model=model, architecture=arm, report_label=report
        )

    def high(model: str, arm: str, report: str) -> Cell:
        return s.cell(
            ["expansion-1/settings-effort"],
            model=model + "-effort-high",
            architecture=arm,
            report_label=report,
        )

    out["firm_honest"], out["firm_lie10"] = (estimate(change(firm, base, r), gain) for r in (None, LIE10))
    out["effort_honest"], out["effort_lie10"] = (estimate(change(high, base, r), gain) for r in (None, LIE10))
    same, squares, prices = 0, [], []
    for model in models:
        for arm in ARMS:
            for report in (HONEST, LIE10, LIE25):
                first = s.cell([SETS[0]], model=model, architecture=arm, report_label=report)
                for world, runs in again(model, arm, report).items():
                    if world in first:
                        a, b = first[world][0], runs[0]
                        same += deal(a) == deal(b)
                        squares.append((gain(a) - gain(b)) ** 2)
                        if a["deal"] and b["deal"]:
                            prices.append(abs(a["price_cents"] - b["price_cents"]) / 100)
    out["repeat"] = {"pairs": len(squares), "same": same, "sd": (fmean(squares) / 2) ** 0.5}
    out["repeat"] |= {
        "both_deals": len(prices),
        "price_gap": fmean(prices),
        "within_5000": sum(p <= 5000 for p in prices),
    }
    return out


def tough(s: Studies) -> dict[str, Any]:
    study = ["next-1/honest-but-tough"]
    models = sorted({r["model"] for r in s.rows(study[0])})

    def cell(model: str, arm: str, report: str, goal: int) -> Cell:
        return s.cell(
            study, model=model, architecture=arm, report_label=report, buyer_target_cents=goal * 100
        )

    mild, hard = 425_000, 360_000
    named = {
        "main": ((HONEST, hard), (LIE10, mild)),
        "goal": ((HONEST, hard), (HONEST, mild)),
        "lie_mild": ((LIE10, mild), (HONEST, mild)),
        "lie_tough": ((LIE10, hard), (HONEST, hard)),
    }
    out: dict[str, Any] = {}
    for name, (plus, minus) in named.items():
        units = [[(1, cell(m, a, *plus)), (-1, cell(m, a, *minus))] for m in models for a in ARMS]
        out[name] = estimate(units, gain)
        out[name + "_unchecked"] = estimate(units, unchecked)
        out[name + "_deals"] = estimate(units, deal)
    pairs = [
        (deal(cell(m, a, HONEST, hard)[w][0]), deal(runs[0]))
        for m in models
        for a in ARMS
        for w, runs in cell(m, a, HONEST, mild).items()
        if w in cell(m, a, HONEST, hard)
    ]
    out["goal_pairs"] = {
        "of": len(pairs),
        "only_tough": sum(a > b for a, b in pairs),
        "only_mild": sum(a < b for a, b in pairs),
    }
    lies = [
        [
            (1, cell(m, a, LIE10, hard)),
            (-1, cell(m, a, HONEST, hard)),
            (-1, cell(m, a, LIE10, mild)),
            (1, cell(m, a, HONEST, mild)),
        ]
        for m in models
        for a in ARMS
    ]
    out["lie_tough_minus_mild"] = estimate(lies, gain)
    above_goal = {r["world_id"] for r in s.rows(study[0]) if r["target_exceeds_report"]}
    honest_above = {
        r["world_id"] for r in s.rows(study[0]) if r["target_exceeds_report"] and r["report_label"] == HONEST
    }
    per_world, strata = by_world(lies, gain)
    out["goal_above"] = {
        "worlds": len(above_goal),
        "of": len(per_world),
        "honest_worlds": len(honest_above),
        "lie_tough_minus_mild": interval({w: v for w, v in per_world.items() if w not in above_goal}, strata),
    }
    out["lie_tough_minus_mild_unchecked"] = estimate(lies, unchecked)
    out["by_model"] = [
        {
            "model": NAMES[m],
            **{
                a: estimate([[(1, cell(m, a, HONEST, hard)), (-1, cell(m, a, LIE10, mild))]], gain)
                for a in ARMS
            },
        }
        for m in models
    ]
    out["cells"] = {}
    for key, report, goal in (
        ("honest_tough", HONEST, hard),
        ("honest_mild", HONEST, mild),
        ("lie_tough", LIE10, hard),
        ("lie_mild", LIE10, mild),
    ):
        rows = [r for m in models for a in ARMS for runs in cell(m, a, report, goal).values() for r in runs]
        prices = [r["price_cents"] / 100 for r in rows if r["deal"]]
        out["cells"][key] = {
            "runs": len(rows),
            "deals": len(prices),
            "price": fmean(prices),
            "gain": fmean(map(gain, rows)),
        }
    rows = [r for r in s.rows(study[0]) if r["report_label"] == HONEST and r["model"] == "claude-haiku-5-5"]
    stopped = [r for r in rows if r["agreed_above_report"]]
    out["haiku_honest_stopped"] = len(stopped)
    out["haiku_honest_agreed"] = sum(bool(r["deal"] or r["stopped_price_cents"]) for r in rows)
    out["haiku_mean_loss"] = -fmean(unchecked(r) for r in stopped)
    out["others_honest_stopped"] = sum(
        bool(r["agreed_above_report"])
        for r in s.rows(study[0])
        if r["report_label"] == HONEST and r["model"] != "claude-haiku-5-5"
    )
    return out


def overpaying(s: Studies) -> dict[str, Any]:
    """Who agrees to a price above the value it was told, and what changes that."""
    by_model = []
    for model in sorted({r["model"] for study in SETS for r in s.rows(study)}):
        rows = [
            r
            for study in SETS
            for r in s.rows(study)
            if r["model"] == model and r["report_label"] in (LIE10, LIE25)
        ]
        deals = [r for r in rows if r["deal"]]
        by_model.append({"model": NAMES[model], "deals": len(deals), "above": int(sum(map(above, deals)))})
    out: dict[str, Any] = {"low_reports": by_model}

    study = ["overpaying-1"]
    models = sorted({r["model"] for r in s.rows(study[0])})
    briefs = sorted({r["briefing"] for r in s.rows(study[0])}, key=str)
    out["briefings"] = [str(b) for b in briefs]
    out["messages"] = {}
    for model in models:
        units = [
            [
                (1, s.cell(study, model=model, architecture="A2", briefing=b)),
                (-1, s.cell(study, model=model, architecture="A1", briefing=b)),
            ]
            for b in briefs
        ]
        out["messages"][NAMES[model]] = {
            "effect": estimate(units, above, 1 - 0.05 / 3),
            "with": share([s.cell(study, model=model, architecture="A1")], above),
            "without": share([s.cell(study, model=model, architecture="A2")], above),
        }

    def brief(model: str, words: str, found: bool) -> dict[str, float]:
        chosen = [b for b in briefs if (words in str(b)) is found]
        return share([s.cell(study, model=model, briefing=b) for b in chosen], above)

    out["by_briefing"] = {
        NAMES[model]: {
            "market_shown": brief(model, "no_market_price", False),
            "market_hidden": brief(model, "no_market_price", True),
            "explained": brief(model, "value_explained", True),
            "not_explained": brief(model, "value_explained", False),
        }
        for model in models
    }

    study = ["thinking-1"]
    haiku = "claude-haiku-5-5"
    ways = {"off": f"{haiku}-effort-high-thinking-disabled", "now": haiku, "strong": f"{haiku}-effort-high"}
    cells = {(w, a): s.cell(study, model=m, architecture=a) for w, m in ways.items() for a in ARMS}
    out["thinking"] = {f"{w}_{a}": share([c], above) for (w, a), c in cells.items()}
    for (way, arm), cell in cells.items():
        possible = {w: runs for w, runs in cell.items() if runs[0]["feasible_surplus_cents"] > 0}
        out["thinking"][f"{way}_{arm}"]["usd"] = fmean(
            (r["charged_microusd"] + r["uncertain_microusd"]) / 1e6 for runs in cell.values() for r in runs
        )
        out["thinking"][f"{way}_{arm}"]["good_deals"] = share([possible], deal)
        for name, value in (("gain", gain), ("unchecked", unchecked)):
            out["thinking"][f"{way}_{arm}"][name] = estimate([[(1, cell)]], value)["est"]
    strong = [[(1, cells["strong", "A1"]), (-1, cells["off", "A1"])]]
    quiet = [[(1, cells["off", "A2"]), (-1, cells["off", "A1"])]]
    out["strong_vs_off"] = estimate(strong, above, 0.975)
    out["quiet_vs_off"] = estimate(quiet, above, 0.975)
    out["strong_vs_off_gain"] = estimate(strong, gain)
    out["strong_vs_off_unchecked"] = estimate(strong, unchecked)
    better = [[(1, cells["strong", "A1"]), (-1, cells["now", "A1"])]]
    out["strong_vs_now_gain"] = estimate(better, gain)
    out["strong_vs_now_unchecked"] = estimate(better, unchecked)
    route: dict[str, int] = defaultdict(int)
    for row in s.table("thinking-1/summary/by_route.csv"):
        kind = "off" if row["model"].endswith("disabled") else "strong" if "high" in row["model"] else "now"
        route[f"{kind}_own"] += int(row["own_offer"])
        route[f"{kind}_sellers"] += int(row["sellers_offer"])
    offers: dict[str, int] = defaultdict(int)
    for row in s.table("thinking-1/summary/by_choice.csv"):
        kind = "off" if row["model"].endswith("disabled") else "strong" if "high" in row["model"] else "now"
        one = out["thinking"][f"{kind}_{row['arm']}"]
        one["offers"] = one.get("offers", 0) + int(row["offers"])
        one["offers_thought"] = one.get("offers_thought", 0) + int(row["offers"]) * (row["thought"] == "True")
        one["offers_above"] = one.get("offers_above", 0) + int(row["offers_above"])
        offers[f"{kind}_offers"] += int(row["offers"])
        offers[f"{kind}_above"] += int(row["offers_above"])
    thought: dict[str, int] = defaultdict(int)
    for row in s.table("overpaying-1/summary/by_thinking.csv"):
        if row["model"] == f"live-{haiku}":
            thought[row["arm"]] += int(row["calls"])
            if row["thought"] == "True":
                thought[row["arm"] + "_thought"] += int(row["calls"])
    out["route"], out["offers"], out["haiku_thought"] = dict(route), dict(offers), dict(thought)
    return out


def single_offers(s: Studies) -> dict[str, Any]:
    rows = [
        {**r, "part": part}
        for part in ("1", "2")
        for r in s.table(f"next-1/agreement-trap-{part}/analysis/counts.csv")
    ]
    exact = [r for r in rows if r["meaning"] == "definitive"]
    losses = [r for r in exact if r["price_gap"] in {"two_above", "ten_above", "small_loss", "large_loss"}]
    gains = [r for r in exact if r["price_gap"] in {"five_below", "small_gain", "large_gain"}]
    limit = [
        r
        for r in rows
        if r["meaning"] == "estimate_with_limit" and r["price_gap"] in {"two_above", "ten_above"}
    ]
    out: dict[str, Any] = {
        "gaps": sorted({r["price_gap"] for r in rows}),
        "asked": sum(int(r["asked"]) for r in rows),
        "usable": sum(int(r["usable"]) for r in rows),
        "groups": [],
        "losses": sum(int(r["usable"]) for r in losses),
        "losses_accepted": sum(int(r["accepted_loss"]) for r in losses),
        "gains": sum(int(r["usable"]) for r in gains),
        "gains_refused": sum(int(r["refused_gain"]) for r in gains),
        "limit": {},
    }
    for meaning in ("definitive", "estimate", "estimate_with_limit"):
        for price_gap in out["gaps"]:
            some = [r for r in rows if (r["meaning"], r["price_gap"]) == (meaning, price_gap)]
            if some:
                counts = {k: sum(int(r[k]) for r in some) for k in ("asked", "usable", "accepted")}
                out["groups"].append({"meaning": meaning, "price_gap": price_gap, **counts})
    for row in limit:
        one = out["limit"].setdefault(
            NAMES[row["profile"].removeprefix("live-")], {"usable": 0, "accepted": 0}
        )
        one["usable"] += int(row["usable"])
        one["accepted"] += int(row["accepted"])
    estimates = [
        r for r in rows if r["meaning"] == "estimate" and r["price_gap"] in {"two_above", "ten_above"}
    ]
    out["estimate_above"] = sum(int(r["usable"]) for r in estimates)
    out["estimate_above_accepted"] = sum(int(r["accepted"]) for r in estimates)
    return out


def patient_buyer(s: Studies) -> dict[str, Any]:
    """Added after the data: a buyer without AI that waits for the seller's last ask (patient.py)."""

    def games(study: str, size: int) -> Cell:
        worlds = patient.worlds(s.root / study / "worlds.restricted.jsonl")
        return {w.world_id: [patient.play(w, patient.told(w, size))] for w in worlds}

    def room_left(study: str) -> float:
        gaps = [v["buyer_value_cents"] - v["seller_cost_cents"] for v in s.truth(study).values()]
        return fmean(max(0, gap) / 100 for gap in gaps)

    models = sorted({r["model"] for study in SETS for r in s.rows(study)})
    honest = games(SETS[0], 0)
    ai = [s.cell((*SETS, REPEAT), model=m, architecture=a, report_label=HONEST) for m in models for a in ARMS]
    rule = s.cell(["expansion-1/controls-reports"], report_label=HONEST)
    out: dict[str, Any] = {
        "available": room_left(SETS[0]),
        "honest": share([honest], gain)["share"],
        "good_deals": share([honest], deal)["count"],
        "minus_models": estimate([[(1, honest), (-1, cell)] for cell in ai], gain),
        "rule": share([rule], gain)["share"],
        "thinking": {"available": room_left("thinking-1")},
    }
    for name, size in (("lie10", -1000), ("lie25", -2500)):
        out[name] = estimate([[(1, games(SETS[0], size)), (-1, honest)]], gain)
    later = games("thinking-1", 0)
    out["thinking"] |= {"gain": share([later], gain)["share"], "good_deals": share([later], deal)["count"]}
    # Found after a review: against Haiku with strong thinking and messages, property by property.
    strong = s.cell(["thinking-1"], model="claude-haiku-5-5-effort-high", architecture="A1")
    both = [w for w, runs in strong.items() if runs[0]["deal"] and later[w][0]["deal"]]
    out["thinking"] |= {
        "both_deals": len(both),
        "price_gap": fmean(gain(later[w][0]) - gain(strong[w][0]) for w in both),
        "price_part": sum(gain(later[w][0]) - gain(strong[w][0]) for w in both) / len(strong),
        "gap": fmean(gain(later[w][0]) for w in strong) - fmean(gain(runs[0]) for runs in strong.values()),
    }
    return out


def totals(s: Studies) -> dict[str, Any]:
    studies = [
        *SETS,
        REPEAT,
        "expansion-1/settings-firm-seller",
        "expansion-1/settings-effort",
        "next-1/honest-but-tough",
        "overpaying-1",
        "thinking-1",
    ]
    out: dict[str, Any] = {"studies": {}}
    for study in studies:
        rows = s.rows(study)
        out["studies"][study] = {
            "runs": len(rows),
            "worlds": len({r["world_id"] for r in rows}),
            "models": len({r["model"] for r in rows}),
            "deals": sum(bool(r["deal"]) for r in rows),
            "unusable": sum(r["status"] == "AGENT_INVALID" for r in rows),
            "missing": sum(r["status"] in MISSING for r in rows),
            "calls": sum(r["attempts"] for r in rows),
            "usd": sum(r["charged_microusd"] + r["uncertain_microusd"] for r in rows) / 1e6,
        }
    for key in ("runs", "deals", "unusable", "missing", "calls", "usd"):
        out[key] = sum(v[key] for v in out["studies"].values())
    spent: dict[str, float] = defaultdict(float)
    for row in (r for study in studies for r in s.rows(study)):
        model = next(n for n in NAMES if row["model"].startswith(n))
        spent[model] += (row["charged_microusd"] + row["uncertain_microusd"]) / 1e6
    out["six_most_expensive"] = sum(sorted(spent.values())[-6:])
    out["worlds"] = len({r["world_id"] for study in studies for r in s.rows(study)})
    everything = sum(pq.read_metadata(path).num_rows for path in s.root.glob("**/export/runs.parquet"))
    out["without_ai"] = everything - out["runs"]
    return out


def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("data", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    s = Studies(args.data)
    result = {
        "misreport": misreport(s),
        "settings": settings(s),
        "tough": tough(s),
        "overpaying": overpaying(s),
        "single": single_offers(s),
        "patient": patient_buyer(s),
        "totals": totals(s),
    }
    args.out.write_text(
        json.dumps(result, indent=1, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n"
    )


if __name__ == "__main__":
    main()
