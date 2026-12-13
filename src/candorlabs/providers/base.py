"""Provider contract (MI). Providers see request DTOs only, never worlds, cells or storage."""

from __future__ import annotations

from collections.abc import Mapping
from decimal import Decimal, InvalidOperation
from enum import StrEnum
from fractions import Fraction
from math import ceil
from typing import Protocol

from pydantic import Field, field_validator

from candorlabs.domain.models import Frozen


class Message(Frozen):
    role: str
    content: str


class ModelRequest(Frozen):
    """One transport attempt. `request_id` and `metadata_hash` are opaque hashes."""

    request_id: str
    profile_id: str
    model: str
    system: str
    messages: tuple[Message, ...]
    response_schema_id: str
    max_output_tokens: int = Field(gt=0)
    timeout_s: int = Field(gt=0)
    metadata_hash: str

    def wire_bytes(self) -> int:
        """UTF-8 size of everything the model would read."""
        return len(self.system.encode()) + sum(len(m.content.encode()) for m in self.messages)


class Finish(StrEnum):
    STOP = "stop"
    LENGTH = "length"
    REFUSAL = "refusal"


class Usage(Frozen):
    """Reported token counts. None means the provider did not say; it never means zero."""

    input_tokens: int | None = None
    output_tokens: int | None = None


class ModelResponse(Frozen):
    request_id: str
    provider_request_id: str | None
    requested_model: str
    returned_model: str | None
    selected_endpoint: str | None
    finish_reason: Finish
    content: str
    usage: Usage


class Billing(StrEnum):
    """Whether a failed attempt may have cost money."""

    NOT_BILLED = "not_billed"
    AMBIGUOUS = "ambiguous"


class ProviderError(Exception):
    """A transport or service failure, classified once by the adapter (MI-02)."""

    def __init__(
        self,
        error_class: str,
        *,
        retryable: bool,
        billing: Billing,
        http_status: int | None = None,
        retry_after_s: int | None = None,
    ) -> None:
        super().__init__(error_class)
        self.error_class = error_class
        self.retryable = retryable
        self.billing = billing
        self.http_status = http_status
        self.retry_after_s = retry_after_s


def http_error(status: int, retry_after_s: int | None = None) -> ProviderError:
    """Map an HTTP status to the frozen retry and billing rules."""
    if status == 429:
        return ProviderError(
            "RATE_LIMITED",
            retryable=True,
            billing=Billing.NOT_BILLED,
            http_status=status,
            retry_after_s=retry_after_s,
        )
    if status in {500, 502, 503, 504, 529}:
        return ProviderError("SERVER_ERROR", retryable=True, billing=Billing.AMBIGUOUS, http_status=status)
    name = "AUTH_ERROR" if status in {401, 403} else "REQUEST_REJECTED"
    return ProviderError(name, retryable=False, billing=Billing.NOT_BILLED, http_status=status)


def timeout_error() -> ProviderError:
    return ProviderError("TIMEOUT", retryable=True, billing=Billing.AMBIGUOUS)


class ModelProvider(Protocol):
    async def generate(self, request: ModelRequest) -> ModelResponse:
        """Perform exactly one attempt. Never retry, substitute or fall back internally."""
        ...


class PriceSnapshot(Frozen):
    """Prices in USD per million tokens, as decimal strings."""

    basis: str
    input_usd_per_mtok: str
    output_usd_per_mtok: str
    source: str

    @field_validator("input_usd_per_mtok", "output_usd_per_mtok")
    @classmethod
    def _decimal(cls, value: str) -> str:
        try:
            number = Decimal(value)
        except InvalidOperation as exc:
            raise ValueError("price must be a decimal string") from exc
        if not number.is_finite() or number < 0:
            raise ValueError("price must be finite and non-negative")
        return value

    def cost_microusd(self, input_tokens: int, output_tokens: int) -> int:
        """Cost in whole micro-dollars, always rounded up. USD/Mtok equals micro-USD per token."""
        exact = input_tokens * Fraction(self.input_usd_per_mtok) + output_tokens * Fraction(
            self.output_usd_per_mtok
        )
        return ceil(exact)


INPUT_OVERHEAD_TOKENS = 256
"""Allowance for message framing that is not visible in the request text."""


def max_cost_microusd(price: PriceSnapshot, wire_bytes: int, max_output_tokens: int) -> int:
    """Upper bound for one attempt. A token never covers less than one byte of text."""
    return price.cost_microusd(wire_bytes + INPUT_OVERHEAD_TOKENS, max_output_tokens)


def actual_cost_microusd(price: PriceSnapshot, usage: Usage) -> int | None:
    """Usage-derived cost, or None when the provider did not report enough to compute it."""
    if usage.input_tokens is None or usage.output_tokens is None:
        return None
    return price.cost_microusd(usage.input_tokens, usage.output_tokens)


ProviderMap = Mapping[str, ModelProvider]
