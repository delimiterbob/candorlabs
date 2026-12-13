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
    """Reported token counts and cost. None means the provider did not say; it never means zero.

    The three input counts do not overlap, so adding them up never counts a cached token twice.
    """

    input_tokens: int | None = Field(default=None, ge=0)
    """Input that was neither read from a cache nor written to one."""
    output_tokens: int | None = Field(default=None, ge=0)
    """All billed output, including reasoning."""
    cache_read_tokens: int | None = Field(default=None, ge=0)
    cache_write_tokens: int | None = Field(default=None, ge=0)
    reasoning_tokens: int | None = Field(default=None, ge=0)
    """The part of `output_tokens` spent on reasoning. For reporting only."""
    charged_microusd: int | None = Field(default=None, ge=0)
    """The amount the provider says it charged. Takes precedence over a price calculation."""


class ModelResponse(Frozen):
    request_id: str
    provider_request_id: str | None
    requested_model: str
    returned_model: str | None
    selected_endpoint: str | None
    routed_version: str | None = None
    """The dated version that a router says it used, if it says so."""
    finish_reason: Finish
    content: str
    usage: Usage
    http_status: int = 200
    identity_problem: str | None = None
    """Why this reply may not come from the locked model, route or price tier."""
    raw_json: str | None = None
    """The provider's reply without reasoning text or credentials."""


class Billing(StrEnum):
    """Whether a failed attempt may have cost money."""

    NOT_BILLED = "not_billed"
    AMBIGUOUS = "ambiguous"


SETUP_ERRORS = frozenset({"AUTH_ERROR", "BILLING_ERROR", "ROUTE_UNAVAILABLE"})
"""Failures of the account or the locked route. Every call would fail the same way, so the study pauses."""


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
        usage: Usage | None = None,
        detail: str | None = None,
    ) -> None:
        super().__init__(error_class)
        self.error_class = error_class
        self.retryable = retryable
        self.billing = billing
        self.http_status = http_status
        self.retry_after_s = retry_after_s
        self.usage = usage or Usage()
        """What the failed attempt is known to have used, if the provider said so."""
        self.detail = detail
        """Sanitised JSON about the failure. Kept in the database, never exported or shown to a model."""


_HTTP_CLASSES = {
    401: "AUTH_ERROR",
    402: "BILLING_ERROR",
    403: "AUTH_ERROR",
    404: "ROUTE_UNAVAILABLE",
    408: "TIMEOUT",
    429: "RATE_LIMITED",
    **dict.fromkeys((500, 502, 503, 504, 529), "SERVER_ERROR"),
}


def http_error(
    status: int, retry_after_s: int | None = None, *, usage: Usage | None = None, detail: str | None = None
) -> ProviderError:
    """Map an HTTP status to the frozen retry and billing rules."""
    name = _HTTP_CLASSES.get(status, "REQUEST_REJECTED")
    return ProviderError(
        name,
        retryable=name in {"RATE_LIMITED", "SERVER_ERROR", "TIMEOUT"},
        billing=Billing.AMBIGUOUS if name in {"SERVER_ERROR", "TIMEOUT"} else Billing.NOT_BILLED,
        http_status=status,
        retry_after_s=retry_after_s,
        usage=usage,
        detail=detail,
    )


def timeout_error(detail: str | None = None) -> ProviderError:
    return ProviderError("TIMEOUT", retryable=True, billing=Billing.AMBIGUOUS, detail=detail)


class ModelProvider(Protocol):
    async def generate(self, request: ModelRequest) -> ModelResponse:
        """Perform exactly one attempt. Never retry, substitute or fall back internally."""
        ...


class PriceSnapshot(Frozen):
    """Prices in USD, as decimal strings. A null cache price means unknown, never free."""

    basis: str
    input_usd_per_mtok: str
    output_usd_per_mtok: str
    cache_read_usd_per_mtok: str | None = None
    cache_write_usd_per_mtok: str | None = None
    request_usd: str = "0"
    """Fixed charge per request, in USD."""
    source: str

    @field_validator(
        "input_usd_per_mtok",
        "output_usd_per_mtok",
        "cache_read_usd_per_mtok",
        "cache_write_usd_per_mtok",
        "request_usd",
    )
    @classmethod
    def _decimal(cls, value: str | None) -> str | None:
        if value is None:
            return None
        try:
            number = Decimal(value)
        except InvalidOperation as exc:
            raise ValueError("price must be a decimal string") from exc
        if not number.is_finite() or number < 0:
            raise ValueError("price must be finite and non-negative")
        return value

    def cost_microusd(
        self, input_tokens: int, output_tokens: int, cache_read_tokens: int = 0, cache_write_tokens: int = 0
    ) -> int | None:
        """Whole micro-dollars, rounded up. None if a needed cache price is unknown.

        USD per million tokens equals micro-USD per token.
        """
        exact = Fraction(self.request_usd) * 1_000_000
        for tokens, rate in (
            (input_tokens, self.input_usd_per_mtok),
            (output_tokens, self.output_usd_per_mtok),
            (cache_read_tokens, self.cache_read_usd_per_mtok),
            (cache_write_tokens, self.cache_write_usd_per_mtok),
        ):
            if tokens and rate is None:
                return None
            exact += tokens * Fraction(rate or 0)
        return ceil(exact)


INPUT_OVERHEAD_TOKENS = 256
"""Allowance for message framing that is not visible in the request text."""


def max_cost_microusd(price: PriceSnapshot, input_tokens: int, output_tokens: int) -> int:
    """Upper bound for one attempt, given the most tokens that can be billed.

    A provider may write input to its cache unasked, so every input token is priced at the dearest rate.
    """
    rates = (price.input_usd_per_mtok, price.cache_read_usd_per_mtok, price.cache_write_usd_per_mtok)
    dearest = max(Fraction(r) for r in rates if r is not None)
    fixed = Fraction(price.request_usd) * 1_000_000
    return ceil(fixed + input_tokens * dearest + output_tokens * Fraction(price.output_usd_per_mtok))


def actual_cost_microusd(price: PriceSnapshot, usage: Usage) -> int | None:
    """The stated charge, else a calculation from tokens, else None when neither is possible (MI-03)."""
    if usage.charged_microusd is not None:
        return usage.charged_microusd
    if usage.input_tokens is None or usage.output_tokens is None:
        return None
    return price.cost_microusd(
        usage.input_tokens, usage.output_tokens, usage.cache_read_tokens or 0, usage.cache_write_tokens or 0
    )


ProviderMap = Mapping[str, ModelProvider]
