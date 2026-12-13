"""Reads a saved OpenRouter endpoint listing and compares it with a model lock (MI-01).

The listing is public metadata from GET /models/{author}/{slug}/endpoints. This module takes the parsed
JSON and never fetches it.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from pydantic import BaseModel, ConfigDict, ValidationError

from candorlabs.domain.models import Frozen
from candorlabs.errors import CapabilityError
from candorlabs.providers.base import PriceSnapshot
from candorlabs.providers.lock import ModelLock

TOKENS_PER_MTOK = 1_000_000


class _Open(BaseModel):
    model_config = ConfigDict(frozen=True, extra="ignore", strict=True)


class _Pricing(_Open):
    """USD per token, or per request for `request`."""

    prompt: str
    completion: str
    request: str = "0"
    input_cache_read: str | None = None
    input_cache_write: str | None = None
    overrides: list[dict[str, Any]] = []


class _Endpoint(_Open):
    tag: str
    provider_name: str
    model_id: str
    context_length: int
    max_completion_tokens: int | None = None
    max_prompt_tokens: int | None = None
    quantization: str | None = None
    status: int = 0
    service_tier: str | None = None
    supported_parameters: list[str]
    supports_implicit_caching: bool
    pricing: _Pricing


class EndpointFacts(Frozen):
    """What one endpoint offers, in the units a lock uses."""

    model_id: str
    endpoint_slug: str
    endpoint_provider: str
    quantization: str | None
    context_tokens: int
    max_prompt_tokens: int
    max_output_tokens: int
    supported_parameters: tuple[str, ...]
    price: PriceSnapshot


def _per_mtok(usd_per_token: str) -> str:
    """The one place where a per-token price becomes a price per million tokens."""
    return format((Decimal(usd_per_token) * TOKENS_PER_MTOK).normalize(), "f")


def endpoint_facts(listing: dict[str, Any], tag: str, source: str) -> EndpointFacts:
    """Pick exactly one endpoint. Refuse one that cannot be pinned, or whose cost cannot be bounded.

    A slug also matches every longer slug that starts with it, for example another region or precision.
    Service tiers are the exception, because each request asks for the standard one.
    """
    try:
        everything = listing["data"]["endpoints"]
        found = [_Endpoint.model_validate(e) for e in everything if e.get("tag") == tag]
        also = [e["tag"] for e in everything if e["tag"].startswith(f"{tag}/") and not e.get("service_tier")]
    except (KeyError, TypeError, AttributeError, ValidationError) as error:
        raise CapabilityError(
            f"the endpoint listing has an unexpected form: {type(error).__name__}"
        ) from None
    if len(found) != 1:
        raise CapabilityError(f"{len(found)} endpoints are called {tag}; exactly one is needed")
    endpoint = found[0]
    if also:
        raise CapabilityError(f"{tag} would also match {', '.join(sorted(also))}; choose an exact endpoint")
    if endpoint.service_tier is not None:
        raise CapabilityError(f"endpoint {tag} is the {endpoint.service_tier} service tier, not the standard")
    if endpoint.status != 0:
        raise CapabilityError(f"endpoint {tag} is listed with status {endpoint.status}")
    prices, prompt_limit = endpoint.pricing, endpoint.max_prompt_tokens or endpoint.context_length
    for override in prices.overrides:
        threshold = override.get("min_prompt_tokens")
        if not isinstance(threshold, int | float) or any(k.startswith("utc_") for k in override):
            raise CapabilityError(f"endpoint {tag} has prices that depend on more than the prompt length")
        prompt_limit = min(prompt_limit, int(threshold))
    if endpoint.supports_implicit_caching and prices.input_cache_read is None:
        raise CapabilityError(f"endpoint {tag} caches input but lists no price for it")
    # Without a separate price, cached input is an ordinary input token.
    read, write = prices.input_cache_read or prices.prompt, prices.input_cache_write or prices.prompt
    return EndpointFacts(
        model_id=endpoint.model_id,
        endpoint_slug=endpoint.tag,
        endpoint_provider=endpoint.provider_name,
        quantization=endpoint.quantization,
        context_tokens=endpoint.context_length,
        max_prompt_tokens=min(prompt_limit, endpoint.context_length),
        max_output_tokens=min(
            endpoint.max_completion_tokens or endpoint.context_length, endpoint.context_length
        ),
        supported_parameters=tuple(sorted(endpoint.supported_parameters)),
        price=PriceSnapshot(
            basis="LISTED",
            input_usd_per_mtok=_per_mtok(prices.prompt),
            output_usd_per_mtok=_per_mtok(prices.completion),
            cache_read_usd_per_mtok=_per_mtok(read),
            cache_write_usd_per_mtok=_per_mtok(write),
            request_usd=prices.request,
            source=source,
        ),
    )


def endpoint_prices(listing: dict[str, Any]) -> dict[str, Any]:
    """Every endpoint of one model with its prices as listed, for choosing one."""
    try:
        return {e["tag"]: e["pricing"] for e in listing["data"]["endpoints"]}
    except (KeyError, TypeError) as error:
        raise CapabilityError(
            f"the endpoint listing has an unexpected form: {type(error).__name__}"
        ) from None


def drift(lock: ModelLock, facts: EndpointFacts) -> tuple[str, ...]:
    """What has changed since the lock was made. Any entry means a new lock and a new approval."""
    changed = [
        name
        for name in (
            "model_id",
            "endpoint_slug",
            "endpoint_provider",
            "context_tokens",
            "max_prompt_tokens",
            "max_output_tokens",
        )
        if getattr(lock, name) != getattr(facts, name)
    ]
    if not set(lock.supported_parameters) <= set(facts.supported_parameters):
        changed.append("supported_parameters")
    changed += [
        f"price.{name}"
        for name in PriceSnapshot.model_fields
        if name.endswith(("_mtok", "_usd"))
        and Decimal(getattr(lock.price, name) or 0) != Decimal(getattr(facts.price, name) or 0)
    ]
    return tuple(changed)
