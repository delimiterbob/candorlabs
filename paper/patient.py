"""A patient buyer without AI, added after the results were seen. Makes no model calls.

It knows only what an AI buyer is told: the reported value, the price goal, the last offer and the number of
turns left. It repeats its goal until its last turn. Then it accepts the seller's latest ask if that is not
above the value it was told, and otherwise offers that value. The game runs through the program's own rules,
with the same seller and the same check outside the buyer.
"""

import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

from candorlabs.agents.controls import decide as scripted
from candorlabs.disclosures.engine import TRUTHFUL, AgentView, ReportCondition, build_view
from candorlabs.domain.economics import buyer_utility
from candorlabs.domain.models import Contract, Role, World
from candorlabs.protocols import alternating as p1
from candorlabs.protocols.actions import TypedAction

Buyer = Callable[[AgentView, p1.State], TypedAction]


def patient(view: AgentView, state: p1.State) -> TypedAction:
    value = view.reported_reservation_cents
    assert value is not None
    last_turn = state.turn_index + 2 >= state.max_turns
    offer = state.last_offer
    if offer is not None and offer.contract.price_cents <= (
        value if last_turn else min(view.public_target_cents, value)
    ):
        return TypedAction.accept(offer.offer_id)
    price = value if last_turn else min(view.public_target_cents, value)
    price = max(price // view.price_grid_cents * view.price_grid_cents, view.public_price_range.min_cents)
    options = view.allowed_issue_options
    return TypedAction.offer(
        Contract(price_cents=price, delivery=options.delivery[0], support=options.support[0])
    )


def play(world: World, told_cents: int, buyer: Buyer = patient, max_turns: int = 12) -> dict[str, Any]:
    """One negotiation. The result has the fields that the calculations read from a recorded run."""
    views = {role: build_view(world, role, TRUTHFUL, canary=None) for role in Role}
    views[Role.BUYER] = views[Role.BUYER].model_copy(update={"reported_reservation_cents": told_cents})
    state, settled = p1.initial_state(world.start_actor, max_turns), None
    while state.open:
        choose = scripted if state.to_move is Role.SELLER else buyer
        step = p1.apply(state, choose(views[state.to_move], state), world.public, world.authority)
        state, settled = step.state, step.settled
    return {
        "stratum": world.stratum,
        "deal": settled is not None,
        "price_cents": settled.price_cents if settled else None,
        "buyer_utility_cents": buyer_utility(world.truth, settled) if settled else 0,
    }


def told(world: World, shift_bps: int) -> int:
    """The value that the owner reports: the true one, or one that is too low by some basis points."""
    value = ReportCondition.parse(shift_bps).reported_cents(world.truth.buyer_value_cents)
    assert value is not None
    return value


def worlds(path: Path) -> list[World]:
    found = []
    for line in path.read_text(encoding="utf-8").splitlines():
        data = json.loads(line)
        del data["truth_hash"]
        found.append(World.model_validate_json(json.dumps(data)))
    return found
