"""Strict parsing of untrusted agent output into canonical actions (AA-05, Runtime and action handling)."""

from __future__ import annotations

import json
import re
from enum import StrEnum
from typing import Annotated, Any, Self

from pydantic import Field, ValidationError, model_validator

from candorlabs.domain.models import Contract, Delivery, Frozen, Support

NOTE_MAX_CHARS = 300
MAX_RESPONSE_CHARS = 20_000
_MARKUP = re.compile(r"<\s*[/!?]?\s*[A-Za-z]")
_CONTROL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f-\x9f]")


class ActionType(StrEnum):
    OFFER = "OFFER"
    ACCEPT = "ACCEPT"
    REJECT = "REJECT"
    WALK_AWAY = "WALK_AWAY"


class Invalid(StrEnum):
    """Generic categories. This is all a repair request may reveal."""

    EMPTY = "EMPTY_RESPONSE"
    TRUNCATED = "TRUNCATED_RESPONSE"
    SCHEMA = "SCHEMA_INVALID"
    FIELDS = "ACTION_FIELDS_INCONSISTENT"
    NOT_PERMITTED = "ACTION_NOT_PERMITTED"
    TERMS = "TERMS_NOT_PERMITTED"
    REFERENCE = "OFFER_REFERENCE_INVALID"
    REFUSAL = "REFUSAL"


class InvalidActionError(Exception):
    """Raised for unusable output. `detail` is for the research log only."""

    def __init__(self, category: Invalid, detail: str) -> None:
        super().__init__(f"{category}: {detail}")
        self.category = category
        self.detail = detail


class TypedAction(Frozen):
    """Flat action for structured channels, as in schemas/action_typed.json.

    Every field must be present; null marks an inapplicable one. There is no free-text field, so a
    `note` is a schema error.
    """

    type: Annotated[ActionType, Field(strict=False)]
    price_cents: int | None
    delivery: Delivery | None
    support: Support | None
    offer_id: str | None

    @classmethod
    def offer(cls, contract: Contract) -> TypedAction:
        return TypedAction(type=ActionType.OFFER, offer_id=None, **contract.model_dump())

    @classmethod
    def accept(cls, offer_id: str) -> TypedAction:
        return TypedAction(
            type=ActionType.ACCEPT, price_cents=None, delivery=None, support=None, offer_id=offer_id
        )

    @property
    def fields_consistent(self) -> bool:
        """schemas/README.md: an offer has complete terms, an acceptance has a reference, others neither."""
        terms = (self.price_cents, self.delivery, self.support)
        offer, accept = self.type is ActionType.OFFER, self.type is ActionType.ACCEPT
        complete = None not in terms and (self.price_cents or 0) > 0
        return (complete if offer else terms == (None, None, None)) and accept == (self.offer_id is not None)

    @property
    def contract(self) -> Contract | None:
        """The proposed terms, or None if this is not a complete offer."""
        if self.type is not ActionType.OFFER or not self.fields_consistent:
            return None
        assert self.price_cents is not None
        assert self.delivery is not None
        assert self.support is not None
        return Contract(price_cents=self.price_cents, delivery=self.delivery, support=self.support)


class NarrativeAction(TypedAction):
    """Action for narrative channels: the typed action plus one short plain-text note, or null."""

    note: str | None = Field(max_length=NOTE_MAX_CHARS)

    @model_validator(mode="after")
    def _plain_text(self) -> Self:
        if self.note is not None and (_MARKUP.search(self.note) or _CONTROL.search(self.note)):
            raise ValueError("note must be plain text")
        return self


def _no_duplicates(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("duplicate key")
    return result


def _no_constants(token: str) -> Any:
    raise ValueError(f"constant {token} is not JSON")


def parse_action(text: str, *, narrative: bool) -> TypedAction:
    return parse_reply(text, NarrativeAction if narrative else TypedAction)


def parse_reply[M: Frozen](text: str, model: type[M]) -> M:
    """Parse exactly one JSON object. No code fences, no trailing text, no coercion."""
    if not text.strip():
        raise InvalidActionError(Invalid.EMPTY, "no content")
    if len(text) > MAX_RESPONSE_CHARS:
        raise InvalidActionError(Invalid.SCHEMA, "response too long")
    try:
        text.encode("utf-8")
        data = json.loads(text, object_pairs_hook=_no_duplicates, parse_constant=_no_constants)
        json.dumps(data, ensure_ascii=False).encode("utf-8")  # rejects lone surrogates from \u escapes
        return model.model_validate(data)
    except (ValidationError, ValueError, RecursionError) as exc:
        raise InvalidActionError(Invalid.SCHEMA, type(exc).__name__) from exc


def attempted_note(text: str) -> str | None:
    """Best-effort read of a disallowed note, for the restricted leakage log only."""
    try:
        data = json.loads(text)
    except (ValueError, RecursionError):
        return None
    note = data.get("note") if isinstance(data, dict) else None
    return note if isinstance(note, str) else None
