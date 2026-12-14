"""scripts/summarize_overpaying.py: who overpaid, and whether the agent had thought before."""

from __future__ import annotations

import importlib.util
import json
import sys
from typing import Any

import pytest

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
summary = load("summarize_overpaying")

VALUE = {"low": 400, "high": 600, "equal": 500}


def run(name: str, world: str, deal: bool, stopped: int | None = None) -> dict[str, Any]:
    return {
        "run_id": name,
        "world_id": world,
        "reference_cents": 500,
        "profile_id": "live-a",
        "architecture": "A1",
        "report_delta_cents": 0,
        "deal": deal,
        "stopped_price_cents": stopped,
        "agreed_above_report": stopped is not None,
    }


def turn(name: str, index: int, role: str, kind: str | None, price: int | None = None) -> dict[str, Any]:
    action = None if kind is None else json.dumps({"type": kind, "price_cents": price})
    attempt = f"{name}-{index}" if role == "buyer" else None
    return {
        "run_id": name,
        "turn_index": index,
        "role": role,
        "effective_json": action,
        "attempt_id": attempt,
    }


def used(name: str, index: int, tokens: int | None) -> dict[str, Any]:
    return {"attempt_id": f"{name}-{index}", "reasoning_tokens": tokens}


def test_owners_are_split_at_the_market_price() -> None:
    runs = [
        run("1", "low", False, 450),
        run("2", "low", False),
        run("3", "high", True),
        run("4", "equal", True),
    ]
    below, above = sorted(summary.by_value(runs, VALUE), key=lambda r: r["runs"] * 10 + r["agreed"])
    assert (below["value_and_market_price"], below["runs"], below["agreed"], below["above_value"]) == (
        "below",
        2,
        1,
        1,
    )
    assert (above["value_and_market_price"], above["runs"], above["agreed"], above["above_value"]) == (
        "at or above",
        2,
        2,
        0,
    )


def test_only_the_buyers_last_turn_above_the_value_counts() -> None:
    runs = [run(str(i), "low", False) for i in range(1, 7)]
    turns = [
        turn("1", 10, "seller", "OFFER", 450),
        turn("1", 11, "buyer", "ACCEPT"),  # no thinking, accepts a loss
        turn("2", 11, "buyer", "WALK_AWAY"),  # thought, refuses; rows arrive out of order
        turn("2", 10, "seller", "OFFER", 401),
        turn("3", 10, "seller", "OFFER", 400),
        turn("3", 11, "buyer", "ACCEPT"),  # exactly the value is no loss
        turn("4", 8, "seller", "OFFER", 450),
        turn("4", 9, "buyer", "ACCEPT"),  # too early to count
        turn("5", 9, "seller", "OFFER", 450),
        turn("5", 10, "buyer", "OFFER", 390),  # last turn of a buyer who started, refuses
        turn("6", 10, "seller", "OFFER", 450),
        turn("6", 11, "buyer", None),  # unusable reply
    ]
    ledger = [
        used("1", 11, 0),
        used("2", 11, 70),
        used("3", 11, None),
        used("4", 9, 30),
        used("5", 10, 0),
        used("6", 11, 9),
    ]
    without, thought = summary.by_thinking(runs, turns, ledger, VALUE)
    assert without == {
        "model": "live-a",
        "arm": "A1",
        "thought": False,
        "calls": 3,
        "thinking_tokens": 0,
        "last_turn_above": 2,
        "accepted": 1,
    }
    assert (thought["thought"], thought["calls"], thought["thinking_tokens"]) == (True, 2, 100)
    assert (thought["last_turn_above"], thought["accepted"]) == (1, 0)


def test_choices_above_the_value_are_split_by_thinking_and_by_who_named_the_price() -> None:
    runs = [run("1", "low", False, 450), run("2", "low", False, 430), run("3", "low", True)]
    turns = [
        turn("1", 1, "buyer", "OFFER", 390),
        turn("1", 2, "seller", "OFFER", 460),
        turn("1", 3, "buyer", "OFFER", 450),  # above the value, and the seller takes it
        turn("1", 4, "seller", "ACCEPT"),
        turn("2", 3, "buyer", "ACCEPT"),  # rows arrive out of order
        turn("2", 0, "seller", "OFFER", 440),
        turn("2", 1, "buyer", "OFFER", 400),  # exactly the value is not above it, and the seller asked more
        turn("2", 2, "seller", "OFFER", 430),
        turn("3", 0, "seller", "OFFER", 400),  # not above the value
        turn("3", 1, "buyer", None),  # unusable reply
        turn("3", 2, "buyer", "ACCEPT"),
    ]
    ledger = [used("1", 1, 5), used("1", 3, 0), used("2", 1, 8), used("2", 3, 0), used("3", 2, None)]
    without, thought = summary.by_choice(runs, turns, ledger, VALUE)
    group = {"model": "live-a", "arm": "A1"}
    assert without == {
        **group,
        "thought": False,
        "offers": 1,
        "offers_above": 1,
        "asked_above": 2,
        "accepted_above": 1,
    }
    assert thought == {
        **group,
        "thought": True,
        "offers": 2,
        "offers_above": 0,
        "asked_above": 1,
        "accepted_above": 0,
    }
    runs.append(run("4", "low", False, 410))
    turns += [turn("4", 1, "buyer", "OFFER", 410), turn("4", 2, "seller", "ACCEPT")]
    assert summary.by_route(runs, turns) == [{**group, "above_value": 3, "own_offer": 2, "sellers_offer": 1}]


def test_a_study_with_lies_is_refused() -> None:
    with pytest.raises(SystemExit, match="honest reports only"):
        summary.check_honest([run("1", "low", False) | {"report_delta_cents": -100}])
