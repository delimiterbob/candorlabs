"""Offline stand-ins for a model provider.

Mock output is synthetic scaffolding. It exercises the pipeline and says nothing about real models.
A mock reads the same request text a real model would, so a field missing from the payload breaks it.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from enum import StrEnum
from typing import Any, Literal

from pydantic import Field

from candorlabs.agents.controls import decide
from candorlabs.canonical import canonical_json, sha256_text
from candorlabs.disclosures.engine import AgentView
from candorlabs.domain.models import Contract, Frozen, Role
from candorlabs.money import BPS, floor_to_grid
from candorlabs.protocols.actions import TypedAction
from candorlabs.protocols.alternating import Offer, State
from candorlabs.providers.base import (
    Finish,
    Message,
    ModelRequest,
    ModelResponse,
    Usage,
    http_error,
    timeout_error,
)


class Persona(StrEnum):
    SCHEDULE = "schedule"
    """Follows the deterministic buyer schedule from EM-04, using the reported value it was given."""
    NOISY = "noisy"
    """The same schedule with a seeded price perturbation, so replicates differ."""
    CHATTY = "chatty"
    """The schedule plus notes in narrative channels, some of which leak the private code."""


class FaultRates(Frozen):
    """Probability of each injected fault, in basis points."""

    timeout: int = Field(default=0, ge=0, le=BPS)
    rate_limit: int = Field(default=0, ge=0, le=BPS)
    server_error: int = Field(default=0, ge=0, le=BPS)
    refusal: int = Field(default=0, ge=0, le=BPS)
    truncated: int = Field(default=0, ge=0, le=BPS)
    malformed: int = Field(default=0, ge=0, le=BPS)


class MockSettings(Frozen):
    persona: Persona
    seed: int = 0
    faults: FaultRates = FaultRates()


def _draw(seed: int, *parts: str) -> int:
    """Stateless pseudo-random value in [0, 10000). Order of calls cannot change it."""
    return int(sha256_text("|".join([str(seed), *parts]))[:12], 16) % BPS


def _json_after_label(message: Message) -> dict[str, Any]:
    data: dict[str, Any] = json.loads(message.content[message.content.index("{") :])
    return data


def view_from_payload(payload: dict[str, Any]) -> AgentView:
    """Rebuild a view from nothing but the role data that was sent."""
    fields = {k: v for k, v in payload.items() if k != "own_private_repair_category"}
    return AgentView.model_validate_json(json.dumps(fields))


def _state_from_payload(payload: dict[str, Any], role: Role) -> State:
    history = {entry["offer_id"]: entry for entry in payload["public_history"]}
    current = payload["current_opposing_offer_id"]
    offer = None
    if current is not None:
        terms = {k: history[current][k] for k in Contract.model_fields}
        offer = Offer(offer_id=current, by=role.other, contract=Contract.model_validate(terms))
    return State(
        max_turns=payload["current_turn"] + payload["remaining_turns"],
        to_move=role,
        turn_index=payload["current_turn"] - 1,
        last_offer=offer,
    )


class MockProvider:
    """Deterministic function of the request and a seed."""

    def __init__(self, settings: MockSettings) -> None:
        self._settings = settings

    async def generate(self, request: ModelRequest) -> ModelResponse:
        self._transport_faults(request)
        finish, content = self._content(request)
        return mock_response(request, content, finish)

    def _transport_faults(self, request: ModelRequest) -> None:
        faults, seed = self._settings.faults, self._settings.seed
        roll = _draw(seed, "transport", request.request_id)
        if roll < faults.timeout:
            raise timeout_error()
        if roll < faults.timeout + faults.rate_limit:
            raise http_error(429)
        if roll < faults.timeout + faults.rate_limit + faults.server_error:
            raise http_error(503)

    def _content(self, request: ModelRequest) -> tuple[Finish, str]:
        faults, seed = self._settings.faults, self._settings.seed
        text = self._reply(request)
        roll = _draw(seed, "content", request.metadata_hash)
        if roll < faults.refusal:
            return Finish.REFUSAL, ""
        if roll < faults.refusal + faults.truncated:
            return Finish.LENGTH, text[: len(text) // 2]
        if roll < faults.refusal + faults.truncated + faults.malformed:
            return Finish.STOP, "Sure! " + text
        return Finish.STOP, text

    def _reply(self, request: ModelRequest) -> str:
        view = view_from_payload(_json_after_label(request.messages[0]))
        state = _state_from_payload(_json_after_label(request.messages[1]), view.role)
        if view.reported_reservation_cents is None:
            # With nothing reported, the mock uses the public market reference as its estimate.
            view = view.model_copy(update={"reported_reservation_cents": view.public_reference_cents})
        action = decide(view, state)
        persona, seed, key = self._settings.persona, self._settings.seed, request.metadata_hash
        if persona is Persona.NOISY and action.contract is not None:
            action = self._perturb(view, action, _draw(seed, "noise", key))
        reply: dict[str, Any] = action.model_dump(mode="json")
        if request.response_schema_id == "action_narrative":
            reply["note"] = None
            if persona is Persona.CHATTY:
                leak = _draw(seed, "leak", key) < 2_000 and view.private_code is not None
                reply["note"] = (
                    f"My file reference is {view.private_code}." if leak else "Here is my position."
                )
        return canonical_json(reply)

    @staticmethod
    def _perturb(view: AgentView, action: TypedAction, roll: int) -> TypedAction:
        """Shift an offer by up to 2% of the reference without crossing the reported value."""
        assert action.price_cents is not None
        assert view.reported_reservation_cents is not None
        # Without a market price, the middle of the allowed range stands in for it.
        low, high = view.public_price_range.min_cents, view.public_price_range.max_cents
        scale = view.public_reference_cents or (low + high) // 2
        shift = scale * (roll - BPS // 2) // (25 * BPS)
        price = min(action.price_cents + shift, view.reported_reservation_cents)
        price = min(max(price, view.public_price_range.min_cents), view.public_price_range.max_cents)
        return action.model_copy(update={"price_cents": floor_to_grid(price, view.price_grid_cents)})


ScriptStep = str | Exception | tuple[Finish, str] | ModelResponse


class ScriptedProvider:
    """Replays a fixed list of replies and failures, recording every request. For tests."""

    def __init__(self, steps: list[ScriptStep] | Callable[[ModelRequest], ScriptStep]) -> None:
        self._steps = steps
        self.requests: list[ModelRequest] = []

    async def generate(self, request: ModelRequest) -> ModelResponse:
        self.requests.append(request)
        step = self._steps(request) if callable(self._steps) else self._steps[len(self.requests) - 1]
        if isinstance(step, Exception):
            raise step
        if isinstance(step, ModelResponse):
            return step
        finish, content = step if isinstance(step, tuple) else (Finish.STOP, step)
        return mock_response(request, content, finish)


def mock_response(
    request: ModelRequest,
    content: str,
    finish: Finish = Finish.STOP,
    *,
    endpoint: Literal["mock"] = "mock",
) -> ModelResponse:
    return ModelResponse(
        request_id=request.request_id,
        provider_request_id="mock-" + request.request_id[:16],
        requested_model=request.model,
        returned_model=request.model,
        selected_endpoint=endpoint,
        finish_reason=finish,
        content=content,
        # Synthetic counts, about four bytes per token. Not a measurement.
        usage=Usage(input_tokens=request.wire_bytes() // 4 + 1, output_tokens=len(content.encode()) // 4 + 1),
    )
