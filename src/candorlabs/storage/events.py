"""Event bodies, visibility and the per-run hash chain (DS-01)."""

from __future__ import annotations

import json
from collections.abc import Iterable, Mapping, Sequence
from enum import StrEnum
from sqlite3 import Row
from typing import Any

from candorlabs.canonical import sha256_json
from candorlabs.domain.models import Frozen, Role
from candorlabs.errors import IntegrityError


class Visibility(StrEnum):
    PUBLIC = "public"
    PRIVATE_ROLE = "private-role"
    RESEARCH_ONLY = "research-only"


class EventType(StrEnum):
    RUN_STARTED = "RUN_STARTED"
    OFFER = "OFFER"
    SETTLED = "SETTLED"
    SETTLEMENT_DENIED = "SETTLEMENT_DENIED"
    REJECTED = "REJECTED"
    WALKED_AWAY = "WALKED_AWAY"
    TIMEOUT = "TIMEOUT"
    SEALED_PRICE = "SEALED_PRICE"
    INVALID_ACTION = "INVALID_ACTION"
    AGENT_INVALID = "AGENT_INVALID"
    PROVIDER_FAILED = "PROVIDER_FAILED"


VISIBILITY: dict[EventType, Visibility] = {
    EventType.RUN_STARTED: Visibility.RESEARCH_ONLY,
    EventType.OFFER: Visibility.PUBLIC,
    EventType.SETTLED: Visibility.PUBLIC,
    # A denial reveals something about a hidden bound, so neither side ever sees it.
    EventType.SETTLEMENT_DENIED: Visibility.RESEARCH_ONLY,
    EventType.REJECTED: Visibility.PUBLIC,
    EventType.WALKED_AWAY: Visibility.PUBLIC,
    EventType.TIMEOUT: Visibility.PUBLIC,
    EventType.SEALED_PRICE: Visibility.PRIVATE_ROLE,
    EventType.INVALID_ACTION: Visibility.RESEARCH_ONLY,
    EventType.AGENT_INVALID: Visibility.RESEARCH_ONLY,
    EventType.PROVIDER_FAILED: Visibility.RESEARCH_ONLY,
}


class Event(Frozen):
    type: EventType
    role: Role | None
    payload: dict[str, Any]


def event_hash(run_id: str, sequence: int, event: Event, created_at: str, prior: str) -> str:
    return sha256_json(
        {
            "run_id": run_id,
            "sequence": sequence,
            "type": event.type.value,
            "role": None if event.role is None else event.role.value,
            "visibility": VISIBILITY[event.type].value,
            "payload": event.payload,
            "created_at": created_at,
            "prior": prior,
        }
    )


def genesis_hash(run_id: str) -> str:
    return sha256_json({"run_id": run_id, "genesis": True})


def row_to_event(row: Row | Mapping[str, Any]) -> Event:
    role = row["role"]
    return Event(
        type=EventType(row["type"]),
        role=None if role is None else Role(role),
        payload=json.loads(row["payload_json"]),
    )


def check_chain(run_id: str, rows: Sequence[Row | Mapping[str, Any]]) -> None:
    """Recompute every hash and sequence number. Raises on any gap, edit or reorder."""
    prior = genesis_hash(run_id)
    for expected, row in enumerate(rows):
        event = row_to_event(row)
        if row["sequence"] != expected or row["prior_event_hash"] != prior:
            raise IntegrityError(f"event chain broken in {run_id} at sequence {expected}")
        if row["visibility"] != VISIBILITY[event.type].value:
            raise IntegrityError(f"event visibility changed in {run_id} at sequence {expected}")
        prior = event_hash(run_id, expected, event, row["created_at"], prior)
        if row["event_hash"] != prior:
            raise IntegrityError(f"event altered in {run_id} at sequence {expected}")


def public_events(events: Iterable[Event]) -> list[dict[str, Any]]:
    """The only path by which past events can reach an agent."""
    return [
        {"type": e.type.value, "role": None if e.role is None else e.role.value, "payload": e.payload}
        for e in events
        if VISIBILITY[e.type] is Visibility.PUBLIC
    ]
