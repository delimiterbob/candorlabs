"""Opens the real connections. The only module that reads a credential (OS-01, ADR-33).

Importing it does nothing. A connection exists only inside `connected`, which the command line enters after
every check in `config/approval.py` has passed.
"""

from __future__ import annotations

import re
from collections.abc import AsyncIterator, Iterable, Mapping, Sequence
from contextlib import asynccontextmanager
from typing import Any

from candorlabs.config.study import LiveProfile
from candorlabs.errors import CapabilityError
from candorlabs.providers import openrouter
from candorlabs.providers.anthropic_native import AnthropicProvider
from candorlabs.providers.base import ModelProvider
from candorlabs.providers.catalog import drift, endpoint_facts
from candorlabs.providers.lock import ModelLock
from candorlabs.providers.openrouter import OpenRouterProvider
from candorlabs.providers.wire import require_key

KEY_NAMES = {"anthropic": "ANTHROPIC_API_KEY", "openrouter": "OPENROUTER_API_KEY"}


def key_name(gateway: str, env: Mapping[str, str]) -> str:
    """The variable that holds a key. A machine may keep it under another name, so that nobody copies it."""
    setting = f"CANDORLABS_{gateway.upper()}_KEY_NAME"
    name = env.get(setting, KEY_NAMES[gateway])
    if not re.fullmatch(r"[A-Z][A-Z0-9_]*", name):
        # Do not repeat the value. It may be a key that was entered by mistake.
        raise CapabilityError(f"{setting} must hold the name of a variable in capitals, never a key")
    return name


def _key(gateway: str, env: Mapping[str, str]) -> str:
    name = key_name(gateway, env)
    return require_key(env.get(name, ""), name)


def require_keys(locks: Iterable[ModelLock], env: Mapping[str, str]) -> None:
    """Every key must be there before the first request, so a study cannot start with one model missing."""
    for gateway in sorted({lock.gateway for lock in locks}):
        _key(gateway, env)


def check_catalogue(locks: Iterable[ModelLock]) -> None:
    """Compare each OpenRouter lock with today's public listing. Any difference stops the study (MI-01).

    Anthropic publishes no price list for programs. `require_recent` covers it instead.
    """
    for lock in locks:
        if lock.gateway != "openrouter":
            continue
        assert lock.endpoint_slug is not None
        source = openrouter.listing_url(lock.model_id)
        facts = endpoint_facts(openrouter.fetch_listing(lock.model_id), lock.endpoint_slug, source)
        if changed := drift(lock, facts):
            raise CapabilityError(f"{lock.model_id} changed since its lock was made: {', '.join(changed)}")


@asynccontextmanager
async def connected(
    profiles: Sequence[LiveProfile], schemas: dict[str, dict[str, Any]], env: Mapping[str, str]
) -> AsyncIterator[dict[str, ModelProvider]]:
    """One adapter per model, closed at the end whatever happens."""
    adapters: dict[str, AnthropicProvider | OpenRouterProvider] = {}
    try:
        for profile in profiles:
            make = AnthropicProvider if profile.gateway == "anthropic" else OpenRouterProvider
            adapters[profile.id] = make(profile.lock, schemas, _key(profile.gateway, env))
        yield dict(adapters)
    finally:
        for adapter in adapters.values():
            await adapter.aclose()
