"""scripts/summarize_honest_tough.py: averages of the honest-but-tough study over models and arms."""

from __future__ import annotations

import importlib.util
import json
import sys
from typing import Any

import pytest

from candorlabs.domain.models import Stratum
from conftest import ROOT


def load(name: str) -> Any:
    spec = importlib.util.spec_from_file_location(name, ROOT / f"scripts/{name}.py")
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


if "compare_studies" not in sys.modules:
    load("compare_studies")
summary = load("summarize_honest_tough")

STRATA = [s.value for s in Stratum]
TOUGH, MILD = 36_000_000, 42_500_000
GAIN = {("truthful", TOUGH): 900, ("truthful", MILD): 500, ("under_1000bps", TOUGH): 300}
"""Dollars for the buyer. The missing cell, the lie with the mild goal, ends without a deal."""


def runs(extra: dict[str, int] | None = None) -> list[dict[str, Any]]:
    return [
        {
            "run_id": f"{model}-{arm}-{report}-{goal}-{world}",
            "world_id": f"w{world}",
            "stratum": STRATA[world % 4],
            "profile_id": model,
            "architecture": arm,
            "report_label": report,
            "report_delta_cents": 0 if report == "truthful" else -4_000_000,
            "buyer_target_cents": goal,
            "target_exceeds_report": False,
            "status": "AGREEMENT" if (report, goal) in GAIN else "NO_AGREEMENT",
            "end_reason": "SETTLED" if (report, goal) in GAIN else "WALKED_AWAY",
            "deal": (report, goal) in GAIN,
            "price_cents": 40_000_000 if (report, goal) in GAIN else None,
            "buyer_utility_cents": (GAIN.get((report, goal), 0) + (extra or {}).get(model, 0)) * 100,
        }
        for model in ("live-a", "live-b")
        for arm in ("A1", "A2")
        for report in ("truthful", "under_1000bps")
        for goal in (TOUGH, MILD)
        for world in range(8)
    ]


def estimate(table: list[dict[str, Any]], name: str, models: str = "all") -> float:
    (row,) = (
        r for r in table if (r["comparison"], r["models"], r["outcome"]) == (name, models, "utility_usd")
    )
    assert row["pairs_observed"] == row["pairs_planned"]
    return float(row["estimate"])


def test_the_averages_match_hand_arithmetic() -> None:
    table = summary.comparisons(runs(), "as run")
    assert estimate(table, "honest and tough minus lie and mild") == pytest.approx(900)
    assert estimate(table, "honest and tough minus honest and mild") == pytest.approx(400)
    assert estimate(table, "effect of the lie, mild goal") == pytest.approx(-500)
    assert estimate(table, "effect of the lie, tough goal") == pytest.approx(-600)
    assert estimate(table, "change of the effect of the lie") == pytest.approx(-100)


def test_models_count_equally() -> None:
    rows = runs()
    for row in rows:
        if row["profile_id"] == "live-b" and row["report_label"] == "truthful":
            row["buyer_utility_cents"] += 20_000
    table = summary.comparisons(rows, "as run")
    name = "honest and tough minus lie and mild"
    assert [estimate(table, name, m) for m in ("live-a", "live-b", "all")] == pytest.approx([900, 1100, 1000])


def test_a_stopped_purchase_counts_with_its_agreed_price() -> None:
    rows = runs()[:1]
    rows[0] |= {
        "deal": False,
        "end_reason": "SETTLEMENT_DENIED",
        "price_cents": None,
        "buyer_utility_cents": 0,
    }
    actions = [
        {"type": "OFFER", "price_cents": 52_500_000},
        {"type": "OFFER", "price_cents": 47_000_000},
        {"type": "OFFER", "price_cents": 50_000_000},
        {"type": "ACCEPT", "offer_id": "offer-3"},
    ]
    turns = [
        {"run_id": rows[0]["run_id"], "turn_index": i, "effective_json": json.dumps(a)}
        for i, a in enumerate(actions)
    ]
    (row,) = summary.without_gate(rows, turns[::-1], {"w0": 48_000_000})
    assert (row["deal"], row["price_cents"], row["buyer_utility_cents"]) == (True, 50_000_000, -2_000_000)
    assert rows[0]["deal"] is False
    with pytest.raises(SystemExit, match="accepted offer"):
        summary.without_gate(rows, turns[:3], {"w0": 48_000_000})


def test_the_counts_keep_paid_and_stopped_purchases_apart() -> None:
    rows = runs()
    rows[0]["end_reason"] = "SETTLEMENT_DENIED"
    (row,) = (
        r
        for r in summary.counts(rows)
        if (r["report"], r["goal_usd"], r["model"]) == ("truthful", 360_000, "all")
    )
    assert (row["runs"], row["stopped_above_true_value"]) == (32, 1)
