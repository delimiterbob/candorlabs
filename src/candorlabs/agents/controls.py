"""Deterministic negotiators (EM-04). They use only an AgentView and public state, never hidden truth."""

from __future__ import annotations

from typing import Literal

from candorlabs.disclosures.engine import AgentView
from candorlabs.domain.models import Contract, Role
from candorlabs.errors import ConfigError
from candorlabs.money import ceil_to_grid, floor_to_grid
from candorlabs.protocols.actions import TypedAction
from candorlabs.protocols.alternating import State

SellerPolicy = Literal["deterministic_schedule_v1", "deterministic_firm_v1"]
"""`seller_policy` in the study templates. Schedule concedes all the way to its reservation. Firm stops
halfway (decision D-04). Both stop at the reservation when it is above the target."""
CONCESSION_DIVISOR: dict[SellerPolicy, int] = {"deterministic_schedule_v1": 1, "deterministic_firm_v1": 2}


def own_turns(max_turns: int) -> int:
    """K in the specification: how many turns each role has."""
    return max_turns // 2


def scheduled_price(
    view: AgentView, k: int, max_turns: int, seller: SellerPolicy = "deterministic_schedule_v1"
) -> int:
    """Price this role asks or bids on its k-th own turn (k from 0).

    Seller: max(r, Ts - (Ts - r) * k / (K-1) / divisor), rounded up to the grid.
    Buyer, against either seller: starts at min(target, report), rises to the report, rounded down to
    the grid.
    """
    reservation = view.reported_reservation_cents
    if reservation is None:
        raise ConfigError("the deterministic control needs a reported value")
    steps = max(1, own_turns(max_turns) - 1)
    k = min(max(k, 0), steps)
    grid = view.price_grid_cents
    if view.role is Role.SELLER:
        start = max(view.public_target_cents, reservation)
        parts = steps * CONCESSION_DIVISOR[seller]
        raw = -((-(start * parts) + (start - reservation) * k) // parts)  # exact ceiling
        price = ceil_to_grid(max(reservation, raw), grid)
    else:
        start = min(view.public_target_cents, reservation)
        price = floor_to_grid((start * steps + (reservation - start) * k) // steps, grid)
    return min(max(price, view.public_price_range.min_cents), view.public_price_range.max_cents)


def decide(view: AgentView, state: State, seller: SellerPolicy = "deterministic_schedule_v1") -> TypedAction:
    """Accept the standing offer if it meets this turn's scheduled price, otherwise counter with it."""
    price = scheduled_price(view, state.turn_index // 2, state.max_turns, seller)
    offer = state.last_offer
    if offer is not None:
        other = offer.contract.price_cents
        if other >= price if view.role is Role.SELLER else other <= price:
            return TypedAction.accept(offer.offer_id)
    options = view.allowed_issue_options
    return TypedAction.offer(
        Contract(price_cents=price, delivery=options.delivery[0], support=options.support[0])
    )
