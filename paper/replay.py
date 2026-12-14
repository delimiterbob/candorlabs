# ruff: noqa: T201
"""Replay every recorded negotiation from the published records. Makes no model calls.

    python paper/replay.py <folder with the studies>

Each stored action goes through the program's rules again. The state before and after every turn, the moves
of the fixed seller, the ending, the price and both results must equal the record.
"""

import argparse
import json
from collections import defaultdict
from pathlib import Path
from typing import Any

import pyarrow.parquet as pq

from candorlabs.agents import controls
from candorlabs.disclosures.engine import TRUTHFUL, build_view
from candorlabs.domain.economics import buyer_utility, seller_utility
from candorlabs.domain.models import Role, World
from candorlabs.orchestration.runner import state_hash
from candorlabs.protocols import alternating as p1
from candorlabs.protocols.actions import NarrativeAction, TypedAction
from candorlabs.scenarios.generator import truth_hash

Row = dict[str, Any]
UNFINISHED = {"AGENT_INVALID", "PROVIDER_FAILED"}


def need(condition: bool, run_id: str, message: str) -> None:
    if not condition:
        raise SystemExit(f"{run_id}: {message}")


def load_worlds(path: Path) -> dict[str, World]:
    worlds = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        data = json.loads(line)
        stored = data.pop("truth_hash")
        world = World.model_validate_json(json.dumps(data))
        need(truth_hash(world) == stored, world.world_id, "the hidden truth does not match its hash")
        worlds[world.world_id] = world
    return worlds


def replay(run: Row, turns: list[Row], world: World, config: Row) -> None:
    """Follow one negotiation from its first offer and compare everything that can be derived."""
    run_id = run["run_id"]
    seller = build_view(world, Role.SELLER, TRUTHFUL, canary=None)
    state = p1.initial_state(world.start_actor, config["max_turns"])
    settled = stopped = None
    for index, turn in enumerate(sorted(turns, key=lambda t: t["turn_index"])):
        text = turn["effective_json"]
        model = NarrativeAction if '"note":' in text else TypedAction
        action = model.model_validate_json(text)
        need(turn["turn_index"] == index and turn["role"] == state.to_move.value, run_id, f"order of {index}")
        need(turn["pre_state_hash"] == state_hash(state), run_id, f"state before turn {index}")
        if state.to_move is Role.SELLER:
            due = controls.decide(seller, state, config["seller_policy"])
            need(action == due, run_id, f"the seller left its schedule at turn {index}")
        step = p1.apply(state, action, world.public, world.authority)
        if step.denied_roles and state.last_offer is not None:
            stopped = state.last_offer.contract.price_cents
        state, settled = step.state, step.settled
        need(turn["post_state_hash"] == state_hash(state), run_id, f"state after turn {index}")
    need(run["turn_count"] == len(turns), run_id, "number of turns")
    if run["status"] in UNFINISHED:
        need(state.open and run["buyer_utility_cents"] is None, run_id, "an unfinished run has a result")
        return
    need(not state.open, run_id, "the negotiation did not end")
    need(run["deal"] == (settled is not None), run_id, "deal or no deal")
    need(run["price_cents"] == (settled.price_cents if settled else None), run_id, "price")
    buyer = buyer_utility(world.truth, settled) if settled else 0
    other = seller_utility(world.truth, settled) if settled else 0
    need((run["buyer_utility_cents"], run["seller_utility_cents"]) == (buyer, other), run_id, "result")
    if "stopped_price_cents" in run:
        need(run["stopped_price_cents"] == stopped, run_id, "stopped price")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0] if __doc__ else None)
    parser.add_argument("studies", type=Path)
    root = parser.parse_args().studies
    total = 0
    for path in sorted(root.glob("**/export/runs.parquet")):
        study = path.parent.parent
        config = json.loads((path.parent / "manifest.json").read_text(encoding="utf-8"))["body"]["config"]
        worlds = load_worlds(study / "worlds.restricted.jsonl")
        turns: dict[str, list[Row]] = defaultdict(list)
        for turn in pq.read_table(path.parent / "turns.parquet").to_pylist():
            turns[turn["run_id"]].append(turn)
        runs = pq.read_table(path).to_pylist()
        for run in runs:
            replay(run, turns.pop(run["run_id"], []), worlds[run["world_id"]], config)
        if turns:
            raise SystemExit(f"{study}: turns without a negotiation")
        print(f"{study.relative_to(root).as_posix()}: {len(runs)} negotiations replayed")
        total += len(runs)
    if not total:
        raise SystemExit(f"no studies in {root}")
    print(f"{total} negotiations replayed. Everything matches the records.")


if __name__ == "__main__":
    main()
