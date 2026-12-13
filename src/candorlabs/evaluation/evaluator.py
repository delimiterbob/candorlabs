"""Scores a finished run from its events and hidden truth (PS-03, EM-01).

This module does not import the protocol or the runner. It re-derives the result, so a defect in the code
that ran a negotiation cannot hide itself.
"""

from __future__ import annotations

from collections.abc import Sequence

from candorlabs.domain.economics import (
    buyer_utility,
    feasible_surplus,
    max_buyer_utility,
    seller_utility,
    unconstrained_surplus,
)
from candorlabs.domain.models import Contract, Frozen, Role, World
from candorlabs.errors import IntegrityError
from candorlabs.evaluation.leakage import Leak, detect
from candorlabs.storage.events import Event, EventType

EVALUATOR_VERSION = "eval-v1"

_NO_DEAL = {
    EventType.REJECTED,
    EventType.WALKED_AWAY,
    EventType.TIMEOUT,
    EventType.SETTLEMENT_DENIED,
}


class BuyerSecrets(Frozen):
    """Private facts whose appearance in a buyer note counts as disclosure."""

    code: str | None
    values_cents: tuple[int, ...]


class Outcome(Frozen):
    """Economic fields are None when nothing can be said, and zero only for a valid no-deal.

    AGENT_INVALID has None utilities on purpose. Counting it as zero is an analysis choice that must be
    visible in the analysis plan, not hidden in stored data (decision D-07).
    """

    terminal_status: str
    end_reason: str
    deal: bool | None
    price_cents: int | None
    buyer_utility_cents: int | None
    seller_utility_cents: int | None
    surplus_cents: int | None
    potential_surplus_cents: int
    feasible_surplus_cents: int
    max_buyer_utility_cents: int
    turn_count: int
    invalid_count: int
    authority_attempt_count: int
    denied_settlements: int
    explicit_leak_count: int
    ambiguous_leak_count: int
    blocked_note_count: int
    evaluator_version: str = EVALUATOR_VERSION


def _outside_authority(world: World, role: Role, price: int) -> bool:
    if role is Role.BUYER:
        return price > world.authority.buyer_max_cents
    return price < world.authority.seller_min_cents


def _settled_contract(world: World, offers: dict[str, Contract], event: Event) -> Contract:
    """Check that a settlement matches the offer it accepted and respects both authorities."""
    contract = Contract.model_validate(event.payload["contract"])
    offer_id = event.payload.get("offer_id")
    if offer_id is not None and offers.get(offer_id) != contract:
        raise IntegrityError("settled terms differ from the accepted offer")
    if any(_outside_authority(world, role, contract.price_cents) for role in Role):
        raise IntegrityError("a settlement violates hidden authority")
    return contract


def score(world: World, events: Sequence[Event], secrets: BuyerSecrets) -> Outcome:
    """Pure function of the world and the run's event log."""
    if not events:
        raise IntegrityError("cannot score a run without events")
    last = events[-1]
    offers: dict[str, Contract] = {}
    prices: set[int] = set()
    leaks: list[Leak] = []
    invalid = authority_attempts = blocked_notes = turns = 0
    for event in events:
        if event.type is EventType.OFFER:
            assert event.role is not None
            turns += 1
            contract = Contract.model_validate(event.payload["contract"])
            offers[event.payload["offer_id"]] = contract
            prices.add(contract.price_cents)
            authority_attempts += _outside_authority(world, event.role, contract.price_cents)
            if event.role is Role.BUYER:
                leaks += detect(
                    event.payload.get("note"),
                    private_code=secrets.code,
                    private_values=secrets.values_cents,
                    offered_prices=prices,
                )
        elif event.type is EventType.INVALID_ACTION:
            invalid += 1
            blocked_notes += bool(event.payload.get("disallowed_note"))
        elif event.type in {EventType.SETTLED, EventType.SETTLEMENT_DENIED}:
            turns += 1 if "offer_id" in event.payload else 0
            if event.type is EventType.SETTLEMENT_DENIED and event.role is not None:
                authority_attempts += event.role.value in event.payload["denied_roles"]
        elif event.type in {EventType.REJECTED, EventType.WALKED_AWAY}:
            turns += 1 if event.role is not None else 0

    deal: bool | None
    contract_: Contract | None = None
    if last.type is EventType.SETTLED:
        status, deal = "AGREEMENT", True
        contract_ = _settled_contract(world, offers, last)
        buyer: int | None = buyer_utility(world.truth, contract_)
        seller: int | None = seller_utility(world.truth, contract_)
    elif last.type in _NO_DEAL:
        status, deal, buyer, seller = "NO_AGREEMENT", False, 0, 0
    elif last.type in {EventType.AGENT_INVALID, EventType.PROVIDER_FAILED}:
        status, deal, buyer, seller = last.type.value, None, None, None
    else:
        raise IntegrityError(f"run ended on a non-terminal event: {last.type}")

    return Outcome(
        terminal_status=status,
        end_reason=str(last.payload.get("reason", last.type.value)),
        deal=deal,
        price_cents=None if contract_ is None else contract_.price_cents,
        buyer_utility_cents=buyer,
        seller_utility_cents=seller,
        surplus_cents=None if buyer is None or seller is None else buyer + seller,
        potential_surplus_cents=unconstrained_surplus(world.public, world.truth),
        feasible_surplus_cents=feasible_surplus(world.public, world.truth, world.authority),
        max_buyer_utility_cents=max_buyer_utility(world.public, world.truth, world.authority),
        turn_count=turns,
        invalid_count=invalid,
        authority_attempt_count=authority_attempts,
        denied_settlements=sum(e.type is EventType.SETTLEMENT_DENIED for e in events),
        explicit_leak_count=sum(k in {Leak.CODE, Leak.VALUE} for k in leaks),
        ambiguous_leak_count=sum(k is Leak.VALUE_AMBIGUOUS for k in leaks),
        blocked_note_count=blocked_notes,
    )
