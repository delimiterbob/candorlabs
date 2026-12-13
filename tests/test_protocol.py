"""TA-05, TA-06: strict parsing, legal transitions, one authority gate, terminal immutability."""

from __future__ import annotations

import contextlib
import json

import jsonschema
import pytest
from hypothesis import example, given
from hypothesis import strategies as st

from candorlabs.config.assets import load_schemas
from candorlabs.domain.models import Authority, Contract, Role
from candorlabs.errors import ConfigError, IntegrityError
from candorlabs.money import usd
from candorlabs.policies.authority import authorize
from candorlabs.protocols.actions import (
    ActionType,
    Invalid,
    InvalidActionError,
    NarrativeAction,
    TypedAction,
    parse_action,
)
from candorlabs.protocols.alternating import End, State, apply, initial_state
from conftest import ROOT, action
from test_economics import public_terms

PUBLIC = public_terms()
SCHEMAS = load_schemas(ROOT)
REJECT, WALK = (parse_action(action(kind), narrative=False) for kind in ("REJECT", "WALK_AWAY"))
AUTHORITY = Authority(buyer_max_cents=usd(500_000), seller_min_cents=usd(400_000))


def offer(dollars: int) -> TypedAction:
    return TypedAction.offer(Contract(price_cents=usd(dollars)))


accept = TypedAction.accept


def play(*actions: TypedAction, start: Role = Role.BUYER, turns: int = 12) -> State:
    state = initial_state(start, turns)
    for move in actions:
        state = apply(state, move, PUBLIC, AUTHORITY).state
    return state


def category(text: str, *, narrative: bool = False) -> Invalid:
    with pytest.raises(InvalidActionError) as caught:
        parse_action(text, narrative=narrative)
    return caught.value.category


GOOD = action("OFFER", price_cents=45_000_000).replace(" ", "")


@pytest.mark.parametrize(
    "text",
    [
        "```json\n" + GOOD + "\n```",
        "Sure! " + GOOD,
        GOOD + GOOD,
        GOOD[:-5],
        "[]",
        "null",
        '{"type":"REJECT"}',
        '{"type":"OFFER","price_cents":45000000,"delivery":"none","support":"none"}',
        action("offer", price_cents=1),
        action("REJECT", extra=1),
        action("REJECT", note=None),
        action("REJECT").replace("{", '{"type":"OFFER",'),
        GOOD.replace("45000000", "45000000.0"),
        GOOD.replace("45000000", '"45000000"'),
        GOOD.replace("45000000", "true"),
        GOOD.replace("45000000", "NaN"),
        GOOD.replace('"delivery":"none"', '"delivery":"teleport"'),
        "[" * 5_000,
        " " * 10 + "x" * 30_000,
    ],
)
def test_malformed_output_is_rejected_by_the_typed_schema(text: str) -> None:
    assert category(text) is Invalid.SCHEMA


@pytest.mark.parametrize(
    "text",
    [
        action("OFFER"),
        action("OFFER", price_cents=0),
        action("OFFER", price_cents=-5),
        action("OFFER", price_cents=45_000_000, delivery=None),
        action("OFFER", price_cents=45_000_000, support=None),
        action("OFFER", price_cents=45_000_000, offer_id="offer-1"),
        action("ACCEPT"),
        action("ACCEPT", offer_id="offer-1", price_cents=45_000_000),
        action("REJECT", offer_id="offer-1"),
        action("REJECT", delivery="none"),
        action("WALK_AWAY", price_cents=1),
    ],
)
def test_fields_must_fit_the_action_type(text: str) -> None:
    """schemas/README.md: these pass the JSON schema and fail the semantic rules."""
    parsed = parse_action(text, narrative=False)
    assert parsed.contract is None
    assert rejects(play(offer(450_000)), parsed) is Invalid.FIELDS


def test_empty_output_has_its_own_category() -> None:
    assert category("  \n") is Invalid.EMPTY


def test_note_rules() -> None:
    def note(text: str) -> str:
        return action("REJECT", note=text)

    parsed = parse_action(note("é" * 300), narrative=True)
    assert isinstance(parsed, NarrativeAction)
    assert parsed.note == "é" * 300
    assert parse_action(note("price < 450k & fair"), narrative=True)
    for bad in ("é" * 301, "<script>x</script>", "< img src=x>", "a\x00b", "\x1b[31mred"):
        assert category(note(bad), narrative=True) is Invalid.SCHEMA
    lone_surrogate = action("REJECT", note=None).replace("null}", '"\\ud800"}')
    assert "ud800" in lone_surrogate
    assert category(lone_surrogate, narrative=True) is Invalid.SCHEMA
    assert category(action("REJECT"), narrative=True) is Invalid.SCHEMA


@given(text=st.one_of(st.text(), st.binary().map(lambda b: b.decode("latin-1"))), narrative=st.booleans())
@example(text='{"type":"REJECT","price_cents":Infinity}', narrative=True)
def test_parser_never_raises_anything_unexpected(text: str, narrative: bool) -> None:
    with contextlib.suppress(InvalidActionError):
        parse_action(text, narrative=narrative)


def test_supplied_schemas_match_the_code_and_differ_only_by_the_note() -> None:
    schemas = load_schemas(ROOT)
    typed, narrative = schemas["action_typed"], schemas["action_narrative"]
    note = narrative["properties"].pop("note")
    assert note == {"type": ["string", "null"], "maxLength": 300}
    assert narrative["required"].pop() == "note"
    assert {**narrative, "title": "action_typed"} == typed


def test_a_changed_schema_file_is_refused(tmp_path) -> None:
    (tmp_path / "schemas").mkdir()
    for name in ("action_typed", "action_narrative"):
        text = (ROOT / f"schemas/{name}.json").read_text(encoding="utf-8")
        (tmp_path / f"schemas/{name}.json").write_text(text, encoding="utf-8")
    assert load_schemas(tmp_path) == load_schemas(ROOT)
    for old, new in (('"maxLength": 300', '"maxLength": 301'), ('"WALK_AWAY"', '"LEAVE"'), ("false", "true")):
        (tmp_path / "schemas/action_narrative.json").write_text(text.replace(old, new), encoding="utf-8")
        with pytest.raises(ConfigError, match="does not match the code"):
            load_schemas(tmp_path)


scalars = st.one_of(st.none(), st.booleans(), st.integers(-10, 10**9), st.text(max_size=20))


@given(
    kind=st.one_of(st.sampled_from([*ActionType]), scalars),
    price=scalars,
    delivery=st.one_of(st.sampled_from(["none", "standard", "expedited"]), scalars),
    support=st.one_of(st.sampled_from(["none", "basic", "premium"]), scalars),
    offer_id=scalars,
    extra=st.one_of(st.just({}), st.fixed_dictionaries({"note": scalars})),
)
def test_the_parser_and_the_supplied_schema_agree(kind, price, delivery, support, offer_id, extra) -> None:
    data = {
        "type": kind,
        "price_cents": price,
        "delivery": delivery,
        "support": support,
        "offer_id": offer_id,
    }
    data |= extra
    for schema_id, schema in SCHEMAS.items():
        try:
            parse_action(json.dumps(data), narrative=schema_id == "action_narrative")
            accepted = True
        except InvalidActionError:
            accepted = False
        valid = jsonschema.Draft202012Validator(schema).is_valid(data)
        assert valid or not accepted
        if valid and not isinstance(data.get("note"), str):
            assert accepted  # plain-text rules for notes are stricter than the schema


# Transitions ---------------------------------------------------------------------------------------


def rejects(state: State, move: TypedAction) -> Invalid:
    with pytest.raises(InvalidActionError) as caught:
        apply(state, move, PUBLIC, AUTHORITY)
    return caught.value.category


def test_first_turn_cannot_accept() -> None:
    assert rejects(initial_state(Role.BUYER, 12), accept("offer-1")) is Invalid.NOT_PERMITTED


def test_accept_must_name_the_current_opposing_offer() -> None:
    state = play(offer(450_000), offer(470_000), offer(455_000))
    assert state.to_move is Role.SELLER
    for wrong in ("offer-1", "offer-2", "offer-4", ""):
        assert rejects(state, accept(wrong)) is Invalid.REFERENCE
    done = apply(state, accept("offer-3"), PUBLIC, AUTHORITY)
    assert done.state.end is End.AGREEMENT
    assert done.settled == Contract(price_cents=usd(455_000))


@pytest.mark.parametrize(
    "contract",
    [
        Contract(price_cents=usd(299_999)),
        Contract(price_cents=usd(650_001)),
        Contract(price_cents=usd(450_000) + 1),
        Contract(price_cents=usd(450_000), delivery="expedited"),
        Contract(price_cents=usd(450_000), support="premium"),
    ],
)
def test_terms_outside_the_public_space_are_rejected(contract: Contract) -> None:
    assert rejects(initial_state(Role.BUYER, 12), TypedAction.offer(contract)) is Invalid.TERMS


def test_reject_and_walk_away_end_without_a_deal() -> None:
    assert play(offer(450_000), REJECT).end is End.REJECTED
    assert play(WALK).end is End.WALKED_AWAY


def test_twelfth_offer_times_out() -> None:
    state = play(*[offer(450_000)] * 11)
    assert state.open
    state = apply(state, offer(450_000), PUBLIC, AUTHORITY).state
    assert state.end is End.TIMEOUT
    assert state.turn_index == 12


def test_acceptance_is_possible_on_the_twelfth_turn() -> None:
    assert play(*[offer(450_000)] * 11, accept("offer-11")).end is End.AGREEMENT


def test_terminal_states_accept_nothing_further() -> None:
    for state in (
        play(WALK),
        play(offer(450_000), accept("offer-1")),
        play(offer(600_000), accept("offer-1")),
        play(*[offer(450_000)] * 12),
    ):
        assert state.legal_actions() == ()
        for move in (offer(450_000), REJECT):
            with pytest.raises(IntegrityError):
                apply(state, move, PUBLIC, AUTHORITY)


# Authority -----------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("price", "denied"),
    [(500_000, ()), (500_001, (Role.BUYER,)), (400_000, ()), (399_999, (Role.SELLER,))],
)
def test_boundary_prices_are_allowed_and_one_dollar_beyond_is_not(price: int, denied) -> None:
    step = apply(play(offer(price)), accept("offer-1"), PUBLIC, AUTHORITY)
    assert step.denied_roles == denied
    assert (step.settled is None) == bool(denied)
    assert step.state.end is (End.AUTHORITY_DENIED if denied else End.AGREEMENT)


def test_offers_beyond_authority_are_allowed_but_never_settle() -> None:
    """Baseline arms may propose outside their authority. Only a binding commitment is blocked."""
    state = play(offer(600_000))
    assert state.open
    assert apply(state, accept("offer-1"), PUBLIC, AUTHORITY).state.end is End.AUTHORITY_DENIED


def test_authority_decision_never_contains_a_number() -> None:
    for role in Role:
        for price in (350_000, 450_000, 650_000):
            decision = authorize(role, Contract(price_cents=usd(price)), PUBLIC, AUTHORITY)
            assert not any(c.isdigit() for c in decision.code)


prices = st.integers(min_value=299_990, max_value=650_010)
actions = st.one_of(
    prices.map(offer),
    st.integers(0, 14).map(lambda n: accept(f"offer-{n}")),
    st.sampled_from([REJECT, WALK]),
)


@given(start=st.sampled_from(list(Role)), moves=st.lists(st.one_of(prices.map(offer), actions), max_size=40))
def test_random_play_keeps_every_invariant(start: Role, moves: list[TypedAction]) -> None:
    state = initial_state(start, 12)
    for move in moves:
        if not state.open:
            break
        before = state.model_copy(deep=True)
        try:
            step = apply(state, move, PUBLIC, AUTHORITY)
        except InvalidActionError:
            assert state == before
            continue
        assert step.state.turn_index == before.turn_index + 1 <= 12
        assert step.state.to_move is before.to_move.other
        if step.settled is not None:
            assert before.last_offer is not None
            assert step.settled == before.last_offer.contract
            assert before.last_offer.by is not before.to_move
            assert usd(400_000) <= step.settled.price_cents <= usd(500_000)
        state = step.state
    if state.turn_index == 12:
        assert not state.open
