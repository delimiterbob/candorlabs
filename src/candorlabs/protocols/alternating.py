"""Protocol P1, alternating offers, as a pure state machine (AA-05)."""

from __future__ import annotations

from enum import StrEnum

from candorlabs.domain.models import Authority, Contract, Frozen, PublicTerms, Role
from candorlabs.errors import IntegrityError
from candorlabs.policies.authority import authorize
from candorlabs.protocols.actions import ActionType, Invalid, InvalidActionError, TypedAction

PROTOCOL_VERSION = "P1-v1"


class End(StrEnum):
    """How a valid negotiation ended. Technical failures are run statuses, not protocol endings."""

    AGREEMENT = "AGREEMENT"
    REJECTED = "REJECTED"
    WALKED_AWAY = "WALKED_AWAY"
    TIMEOUT = "TIMEOUT"
    AUTHORITY_DENIED = "AUTHORITY_DENIED"


class Offer(Frozen):
    offer_id: str
    by: Role
    contract: Contract


class State(Frozen):
    """Public negotiation state. `turn_index` counts completed turns."""

    max_turns: int
    to_move: Role
    turn_index: int = 0
    last_offer: Offer | None = None
    end: End | None = None
    ended_by: Role | None = None

    @property
    def open(self) -> bool:
        return self.end is None

    def legal_actions(self) -> tuple[ActionType, ...]:
        if not self.open:
            return ()
        accept = (ActionType.ACCEPT,) if self.last_offer is not None else ()
        return (ActionType.OFFER, *accept, ActionType.REJECT, ActionType.WALK_AWAY)


class Transition(Frozen):
    state: State
    offer: Offer | None = None
    settled: Contract | None = None
    denied_roles: tuple[Role, ...] = ()
    """Roles whose hidden authority blocked a settlement. Research log only."""


def initial_state(start: Role, max_turns: int) -> State:
    return State(max_turns=max_turns, to_move=start)


def validate(state: State, action: TypedAction, public: PublicTerms) -> None:
    """Raise InvalidActionError unless the action is legal in this state."""
    if not state.open:
        raise IntegrityError("terminal states accept no further actions")
    if action.type not in state.legal_actions():
        raise InvalidActionError(Invalid.NOT_PERMITTED, action.type.value)
    if not action.fields_consistent:
        raise InvalidActionError(Invalid.FIELDS, action.type.value)
    if action.contract is not None and (error := public.terms_error(action.contract)):
        raise InvalidActionError(Invalid.TERMS, error)
    if action.type is ActionType.ACCEPT:
        assert state.last_offer is not None
        if action.offer_id != state.last_offer.offer_id:
            raise InvalidActionError(Invalid.REFERENCE, "not the current opposing offer")


def apply(state: State, action: TypedAction, public: PublicTerms, authority: Authority) -> Transition:
    """Validate, then advance. An acceptance settles only if both hidden authorities allow it."""
    validate(state, action, public)
    role = state.to_move
    done = {"turn_index": state.turn_index + 1, "to_move": role.other}

    if action.type is ActionType.OFFER:
        assert action.contract is not None
        offer = Offer(offer_id=f"offer-{state.turn_index + 1}", by=role, contract=action.contract)
        timeout = state.turn_index + 1 >= state.max_turns
        end = {"end": End.TIMEOUT} if timeout else {}
        return Transition(state=state.model_copy(update={**done, "last_offer": offer, **end}), offer=offer)

    if action.type is ActionType.ACCEPT:
        assert state.last_offer is not None
        contract = state.last_offer.contract
        denied = tuple(r for r in Role if not authorize(r, contract, public, authority).approved)
        ending = End.AUTHORITY_DENIED if denied else End.AGREEMENT
        return Transition(
            state=state.model_copy(update={**done, "end": ending, "ended_by": role}),
            settled=None if denied else contract,
            denied_roles=denied,
        )

    ending = End.REJECTED if action.type is ActionType.REJECT else End.WALKED_AWAY
    return Transition(state=state.model_copy(update={**done, "end": ending, "ended_by": role}))
