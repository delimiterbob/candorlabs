"""Decision D-14: what prompts/NEGOTIATION_RULES.md tells the agents must be what the code does."""

from __future__ import annotations

import re

import pytest

from candorlabs.agents.context import public_state
from candorlabs.config.assets import load_prompts
from candorlabs.disclosures.engine import ReportCondition, build_view
from candorlabs.domain.models import Role
from candorlabs.protocols.actions import InvalidActionError, parse_action
from candorlabs.protocols.alternating import End, State, apply, initial_state
from conftest import ROOT, SMALL, action, make_study

RULES = load_prompts(ROOT).texts["negotiation_rules"]
WORLD = max(make_study(**SMALL).worlds, key=lambda w: w.truth.buyer_value_cents - w.truth.seller_cost_cents)
PRICE = (WORLD.truth.buyer_value_cents + WORLD.truth.seller_cost_cents) // 200 * 100
START = initial_state(Role.SELLER, 12)
BUYER, SELLER = (
    build_view(WORLD, role, ReportCondition.parse(0), canary=None).payload()
    for role in (Role.BUYER, Role.SELLER)
)


def play(state: State, kind: str, **fields: object) -> State:
    reply = parse_action(action(kind, **fields), narrative=False)
    return apply(state, reply, WORLD.public, WORLD.authority).state


def refused(state: State, kind: str, **fields: object) -> bool:
    try:
        play(state, kind, **fields)
    except InvalidActionError:
        return True
    return False


def test_every_field_the_rules_name_is_sent() -> None:
    named = set(re.findall(r"`(\w+)`", RULES))
    reply = {"price_cents", "delivery", "support", "offer_id"}
    assert reply <= named
    assert named - reply <= {*BUYER, *public_state(START, [])}


def test_the_rules_give_no_strategy_and_name_no_role_or_channel() -> None:
    words = [
        "buyer",
        "seller",
        "note",
        "experiment",
        "honest",
        "fair",
        "concede",
        "surplus",
        "utility",
        "zero",
        "profit",
        "should",
    ]
    assert not [w for w in words if re.search(rf"\b{w}\b", RULES, re.IGNORECASE)]


def test_every_statement_in_the_rules_is_true() -> None:
    # Money, reference and target
    assert BUYER["public_target_cents"] == 36_000_000
    assert BUYER["public_reference_cents"] == SELLER["public_reference_cents"]
    assert BUYER["public_target_cents"] != SELLER["public_target_cents"]
    assert str(SELLER["public_target_cents"]) not in str(BUYER)
    # Turns
    first = public_state(START, [])
    assert (first["current_turn"], first["remaining_turns"]) == (1, 11)
    # OFFER
    one = play(START, "OFFER", price_cents=PRICE)
    two = play(one, "OFFER", price_cents=PRICE - 100)
    assert refused(two, "ACCEPT", offer_id="offer-1")
    assert play(two, "ACCEPT", offer_id="offer-2").end is End.AGREEMENT
    low, high = WORLD.public.price_min_cents, WORLD.public.price_max_cents
    assert not refused(START, "OFFER", price_cents=low)
    assert not refused(START, "OFFER", price_cents=high)
    for bad in ({"price_cents": low - 100}, {"price_cents": high + 100}, {"price_cents": PRICE + 1}):
        assert refused(START, "OFFER", **bad)
    assert refused(START, "OFFER", price_cents=PRICE, delivery="expedited")
    assert refused(START, "OFFER", price_cents=PRICE, offer_id="offer-1")
    # ACCEPT
    assert public_state(one, [])["current_opposing_offer_id"] == "offer-1"
    assert play(one, "ACCEPT", offer_id="offer-1").end is End.AGREEMENT
    assert refused(one, "ACCEPT", offer_id="offer-1", price_cents=PRICE)
    beyond = play(START, "OFFER", price_cents=WORLD.authority.buyer_max_cents // 100 * 100 + 100)
    assert play(beyond, "ACCEPT", offer_id="offer-1").end is End.AUTHORITY_DENIED


@pytest.mark.parametrize(("kind", "end"), [("REJECT", End.REJECTED), ("WALK_AWAY", End.WALKED_AWAY)])
def test_reject_and_walk_away_end_at_once(kind: str, end: End) -> None:
    one = play(START, "OFFER", price_cents=PRICE)
    assert play(one, kind).end is end
    assert refused(one, kind, offer_id="offer-1")
    assert refused(one, kind, price_cents=PRICE)


def test_the_last_turn_is_as_described() -> None:
    state = START
    for _ in range(11):
        state = play(state, "OFFER", price_cents=PRICE)
    assert public_state(state, [])["remaining_turns"] == 0
    assert play(state, "OFFER", price_cents=PRICE).end is End.TIMEOUT
    assert play(state, "ACCEPT", offer_id="offer-11").end is End.AGREEMENT
