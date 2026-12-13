"""Fake provider replies in the documented formats. Every model, price and key here is invented."""

from __future__ import annotations

import json
from collections.abc import Callable
from typing import Any

import httpx2

from candorlabs.config.assets import load_schemas
from candorlabs.config.manifest import FrozenStudy
from candorlabs.providers import anthropic_native, openrouter
from candorlabs.providers.anthropic_native import AnthropicProvider
from candorlabs.providers.base import Message, ModelProvider, ModelRequest
from candorlabs.providers.lock import ModelLock
from candorlabs.providers.mock import MockProvider, MockSettings, Persona
from candorlabs.providers.openrouter import OpenRouterProvider
from conftest import ROOT, make_study

SCHEMAS = load_schemas(ROOT)
ANTHROPIC_KEY = "fake-anthropic-key-0123456789"
ROUTER_KEY = "fake-router-key-0123456789"
PRICE = {
    "basis": "LISTED",
    "input_usd_per_mtok": "2",
    "output_usd_per_mtok": "10",
    "cache_read_usd_per_mtok": "0.2",
    "cache_write_usd_per_mtok": "2.5",
    "source": "invented for tests",
}
COMMON = {
    "context_tokens": 100_000,
    "max_prompt_tokens": 100_000,
    "max_output_tokens": 8_000,
    "cap_includes_reasoning": True,
    "version_is_exact": False,
    "price": PRICE,
    "checked_on": "2026-12-13",
    "sources": ("https://example.com/prices",),
}
ANTHROPIC_LOCK = {
    **COMMON,
    "gateway": "anthropic",
    "model_id": "example-model-1",
    "returned_model": "example-model-1",
    "api_version": "2026-10-21",
    "client_version": anthropic_native.CLIENT_VERSION,
    "schema_keywords_removed": ("maxLength",),
    "settings": {"effort": "low"},
}
ROUTER_LOCK = {
    **COMMON,
    "gateway": "openrouter",
    "model_id": "example/model-1",
    "returned_model": "example/model-1",
    "endpoint_slug": "examplehost/fp8",
    "endpoint_provider": "ExampleHost",
    "api_version": "v1",
    "client_version": openrouter.CLIENT_VERSION,
    "supported_parameters": ("max_tokens", "reasoning", "response_format", "structured_outputs"),
}
Handler = Callable[[httpx2.Request], httpx2.Response]


def lock(base: dict[str, Any], **changes: Any) -> ModelLock:
    return ModelLock.model_validate({**base, **changes})


def model_request(model: str, **changes: Any) -> ModelRequest:
    return ModelRequest(
        **{
            "request_id": "attempt-1",
            "profile_id": "live-example",
            "model": model,
            "system": "SYSTEM TEXT",
            "messages": (
                Message(role="user", content="ROLE DATA"),
                Message(role="user", content="PUBLIC STATE"),
            ),
            "response_schema_id": "action_narrative",
            "max_output_tokens": 500,
            "timeout_s": 7,
            "metadata_hash": "h",
            **changes,
        }
    )


def anthropic_reply(text: str = "{}", **changes: Any) -> dict[str, Any]:
    usage = {
        "input_tokens": 100,
        "output_tokens": 20,
        "cache_creation_input_tokens": 0,
        "cache_read_input_tokens": 0,
        "inference_geo": "global",
        "service_tier": "standard",
        "speed": "standard",
        "output_tokens_details": {"thinking_tokens": 5},
        **changes.pop("usage", {}),
    }
    return {
        "id": "msg_1",
        "type": "message",
        "role": "assistant",
        "model": "example-model-1",
        "content": [{"type": "text", "text": text}],
        "stop_reason": "end_turn",
        "stop_sequence": None,
        "usage": usage,
        **changes,
    }


def router_reply(text: str | None = "{}", finish: str = "stop", **changes: Any) -> dict[str, Any]:
    usage = {
        "prompt_tokens": 100,
        "completion_tokens": 20,
        "total_tokens": 120,
        "prompt_tokens_details": {"cached_tokens": 30, "cache_write_tokens": 10},
        "completion_tokens_details": {"reasoning_tokens": 5},
        "cost": 0.0004321,
        "is_byok": False,
        **changes.pop("usage", {}),
    }
    route = {
        "requested": "example/model-1",
        "strategy": "direct",
        "region": "iad",
        "summary": "available=1, selected=ExampleHost",
        "attempt": 1,
        "is_byok": False,
        "endpoints": {
            "total": 1,
            "available": [{"provider": "ExampleHost", "model": "example/model-1", "selected": True}],
        },
        **changes.pop("route", {}),
    }
    message = {"role": "assistant", "content": text, "refusal": None, **changes.pop("message", {})}
    return {
        "id": "gen-1",
        "object": "chat.completion",
        "created": 1,
        "model": "example/model-1",
        "choices": [{"index": 0, "finish_reason": finish, "message": message}],
        "usage": usage,
        "service_tier": "default",
        "openrouter_metadata": route,
        **changes,
    }


def router_error(status: int, kind: str | None = None, **more: Any) -> dict[str, Any]:
    metadata = {} if kind is None else {"metadata": {"error_type": kind}}
    return {"error": {"code": status, "message": "something failed", **metadata}, **more}


def anthropic_error(status: int, kind: str = "some_error", **more: Any) -> httpx2.Response:
    body = {"type": "error", "error": {"type": kind, "message": "something failed", **more}}
    return httpx2.Response(status, json=body, headers={"request-id": "req_9"})


class FakeServer:
    """Answers every request with `reply` and remembers what was asked."""

    def __init__(self, reply: Handler | httpx2.Response | dict[str, Any] | Exception) -> None:
        self._reply = reply
        self.requests: list[httpx2.Request] = []

    def __call__(self, request: httpx2.Request) -> httpx2.Response:
        self.requests.append(request)
        if isinstance(self._reply, Exception):
            raise self._reply
        if isinstance(self._reply, dict):
            return httpx2.Response(200, json=self._reply, headers={"request-id": "req_1"})
        if isinstance(self._reply, httpx2.Response):
            return self._reply
        return self._reply(request)

    @property
    def transport(self) -> httpx2.MockTransport:
        return httpx2.MockTransport(self)

    def body(self, index: int = 0) -> dict[str, Any]:
        data: dict[str, Any] = json.loads(self.requests[index].content)
        return data


def anthropic_provider(server: FakeServer, **changes: Any) -> AnthropicProvider:
    return AnthropicProvider(lock(ANTHROPIC_LOCK, **changes), SCHEMAS, ANTHROPIC_KEY, server.transport)


def router_provider(server: FakeServer, **changes: Any) -> OpenRouterProvider:
    return OpenRouterProvider(lock(ROUTER_LOCK, **changes), SCHEMAS, ROUTER_KEY, server.transport)


# A whole study -------------------------------------------------------------------------------------


def live_study(**changes: Any) -> FrozenStudy:
    """A plan with two invented models, one behind each connection."""
    return make_study(
        **{
            "label": "exploratory",
            "price": None,
            "worlds_per_stratum": 1,
            "reports": [0, -1000],
            "architectures": ["A1", "A2"],
            "profiles": [
                {"id": "live-native", "lock": lock(ANTHROPIC_LOCK).model_dump(mode="json")},
                {"id": "live-router", "lock": lock(ROUTER_LOCK).model_dump(mode="json")},
            ],
            **changes,
        }
    )


async def _answer(system: str, messages: list[dict[str, str]], schema: str) -> str:
    """Let the scripted buyer answer from nothing but what arrived over the wire."""
    buyer = MockProvider(MockSettings(persona=Persona.SCHEDULE))
    request = model_request(
        "any",
        system=system,
        messages=tuple(Message.model_validate(m) for m in messages),
        response_schema_id=schema,
    )
    return (await buyer.generate(request)).content


def answering_anthropic() -> FakeServer:
    async def handle(request: httpx2.Request) -> httpx2.Response:
        body = json.loads(request.content)
        fields = body["output_config"]["format"]["schema"]["properties"]
        schema = "action_narrative" if "note" in fields else "action_typed"
        text = await _answer(body["system"], body["messages"], schema)
        return httpx2.Response(200, json=anthropic_reply(text), headers={"request-id": "req_1"})

    return FakeServer(handle)  # type: ignore[arg-type]


def answering_router() -> FakeServer:
    async def handle(request: httpx2.Request) -> httpx2.Response:
        body = json.loads(request.content)
        system, *rest = body["messages"]
        text = await _answer(system["content"], rest, body["response_format"]["json_schema"]["name"])
        return httpx2.Response(200, json=router_reply(text))

    return FakeServer(handle)  # type: ignore[arg-type]


def connected(native: FakeServer, router: FakeServer) -> dict[str, ModelProvider]:
    return {"live-native": anthropic_provider(native), "live-router": router_provider(router)}
