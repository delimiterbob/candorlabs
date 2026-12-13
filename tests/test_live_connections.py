"""TA-10 to TA-13: what the two live connections send, and how they read every documented kind of reply.

Nothing here touches the network. Fake replies follow the formats in the providers' documentation as read
on 2026-12-13, so these tests cannot show that a provider still behaves that way. That needs TA-22.
"""

from __future__ import annotations

import asyncio
import json
import math
import socket

import httpx2
import pytest
from pydantic import ValidationError

from candorlabs.config.assets import schema_rules
from candorlabs.errors import CapabilityError, ConfigError
from candorlabs.providers.anthropic_native import AnthropicProvider
from candorlabs.providers.base import (
    Billing,
    Finish,
    ModelResponse,
    PriceSnapshot,
    ProviderError,
    Usage,
    actual_cost_microusd,
    max_cost_microusd,
)
from candorlabs.providers.catalog import drift, endpoint_facts
from candorlabs.providers.openrouter import OpenRouterProvider
from candorlabs.providers.wire import redact, retry_after
from live_fakes import (
    ANTHROPIC_KEY,
    ANTHROPIC_LOCK,
    PRICE,
    ROUTER_KEY,
    ROUTER_LOCK,
    SCHEMAS,
    FakeServer,
    anthropic_error,
    anthropic_provider,
    anthropic_reply,
    lock,
    model_request,
    router_error,
    router_provider,
    router_reply,
)


def ask(provider: AnthropicProvider | OpenRouterProvider, **changes) -> ModelResponse:
    async def once() -> ModelResponse:
        try:
            return await provider.generate(model_request(provider._lock.model_id, **changes))
        finally:
            await provider.aclose()

    return asyncio.run(once())


def failure(provider: AnthropicProvider | OpenRouterProvider) -> ProviderError:
    with pytest.raises(ProviderError) as caught:
        ask(provider)
    return caught.value


# What is sent --------------------------------------------------------------------------------------


def test_anthropic_request_is_exactly_the_locked_one() -> None:
    server = FakeServer(anthropic_reply())
    ask(anthropic_provider(server))
    assert len(server.requests) == 1
    request = server.requests[0]
    assert (request.method, str(request.url)) == ("POST", "https://api.anthropic.com/v1/messages")
    assert request.headers["anthropic-version"] == "2026-10-21"
    assert request.headers["authorization"] == f"Bearer {ANTHROPIC_KEY}"
    assert "anthropic-beta" not in request.headers
    body = server.body()
    schema = body["output_config"].pop("format")
    assert body == {
        "model": "example-model-1",
        "max_tokens": 500,
        "system": "SYSTEM TEXT",
        "messages": [{"role": "user", "content": "ROLE DATA"}, {"role": "user", "content": "PUBLIC STATE"}],
        "output_config": {"effort": "low"},
        "service_tier": "standard_only",
    }
    assert schema["type"] == "json_schema"
    assert "maxLength" not in json.dumps(schema)


def test_openrouter_request_is_exactly_the_locked_one() -> None:
    server = FakeServer(router_reply())
    ask(router_provider(server))
    assert len(server.requests) == 1
    request = server.requests[0]
    assert (request.method, str(request.url)) == ("POST", "https://openrouter.ai/api/v1/chat/completions")
    assert request.headers["authorization"] == f"Bearer {ROUTER_KEY}"
    assert request.headers["x-openrouter-metadata"] == "enabled"
    body = server.body()
    schema = body["response_format"]["json_schema"].pop("schema")
    assert body == {
        "model": "example/model-1",
        "messages": [
            {"role": "system", "content": "SYSTEM TEXT"},
            {"role": "user", "content": "ROLE DATA"},
            {"role": "user", "content": "PUBLIC STATE"},
        ],
        "max_tokens": 500,
        "stream": False,
        "service_tier": "default",
        "provider": {
            "only": ["examplehost/fp8"],
            "allow_fallbacks": False,
            "require_parameters": True,
            "max_price": {"prompt": 2.0, "completion": 10.0, "request": 0.0},
        },
        "plugins": [
            {"id": "context-compression", "enabled": False},
            {"id": "response-healing", "enabled": False},
            {"id": "web", "enabled": False},
        ],
        "response_format": {
            "type": "json_schema",
            "json_schema": {"name": "action_narrative", "strict": True},
        },
        "reasoning": {"exclude": True},
    }
    assert schema_rules(schema) == schema_rules(SCHEMAS["action_narrative"])


def test_optional_settings_are_sent_only_when_the_lock_sets_them() -> None:
    everything = ("temperature", "top_p", "seed", *ROUTER_LOCK["supported_parameters"])
    chosen = {"temperature": "0.7", "top_p": "0.9", "seed": 5, "effort": "high", "thinking": "adaptive"}
    server = FakeServer(router_reply())
    ask(router_provider(server, supported_parameters=everything, settings=chosen))
    body = server.body()
    assert (body["temperature"], body["top_p"], body["seed"]) == (0.7, 0.9, 5)
    assert body["reasoning"] == {"exclude": True, "enabled": True, "effort": "high"}
    plain = FakeServer(router_reply())
    without = tuple(p for p in ROUTER_LOCK["supported_parameters"] if p != "reasoning")
    ask(router_provider(plain, supported_parameters=without))
    assert not {"temperature", "top_p", "seed", "reasoning"} & set(plain.body())
    native = FakeServer(anthropic_reply())
    ask(anthropic_provider(native, settings={"thinking": "between_tools"}))
    assert native.body()["thinking"] == {"type": "between_tools"}
    assert "effort" not in native.body()["output_config"]
    assert lock(ANTHROPIC_LOCK).settings.not_sent == ("thinking", "temperature", "top_p", "seed")


@pytest.mark.parametrize("name", ["action_typed", "action_narrative"])
def test_transmitted_schema_drops_only_what_the_lock_names(name: str) -> None:
    original = json.dumps(SCHEMAS[name], sort_keys=True)
    sent = lock(ANTHROPIC_LOCK).transmitted_schema(SCHEMAS[name])
    before, after = schema_rules(SCHEMAS[name]), schema_rules(sent)
    if name == "action_narrative":
        assert before["fields"]["note"] - after["fields"]["note"] == {("maxLength", 300)}
        before["fields"].pop("note")
        after["fields"].pop("note")
    assert before == after
    assert "$schema" not in sent
    assert json.dumps(SCHEMAS[name], sort_keys=True) == original
    tricky = {"type": "object", "properties": {"maxLength": {"type": "string", "maxLength": 3}}}
    assert lock(ANTHROPIC_LOCK).transmitted_schema(tricky)["properties"] == {"maxLength": {"type": "string"}}


def test_settings_in_the_environment_cannot_redirect_or_change_a_request(monkeypatch) -> None:
    monkeypatch.setenv("ANTHROPIC_BASE_URL", "https://elsewhere.example")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "fake-other-key")
    monkeypatch.setenv("ANTHROPIC_AUTH_TOKEN", "fake-other-token")
    monkeypatch.setenv("HTTPS_PROXY", "http://proxy.example:1")
    server = FakeServer(anthropic_reply())
    ask(anthropic_provider(server))
    assert server.requests[0].url.host == "api.anthropic.com"
    assert server.requests[0].headers["authorization"] == f"Bearer {ANTHROPIC_KEY}"
    assert "x-api-key" not in server.requests[0].headers
    monkeypatch.setenv("ANTHROPIC_CUSTOM_HEADERS", "anthropic-beta: something")
    with pytest.raises(CapabilityError, match="ANTHROPIC_CUSTOM_HEADERS"):
        anthropic_provider(server)


def test_a_proxy_in_the_environment_never_sees_a_request(monkeypatch) -> None:
    """Uses the real network layer up to the name lookup, which is answered with a failure."""
    looked_up: list[str] = []

    def lookup(host: str | bytes, *_: object, **__: object) -> None:
        looked_up.append(host.decode() if isinstance(host, bytes) else host)
        raise OSError("no such host")

    monkeypatch.setattr(socket, "getaddrinfo", lookup)
    for name in ("HTTPS_PROXY", "ALL_PROXY"):
        monkeypatch.setenv(name, "http://proxy.example:1")
    native = AnthropicProvider(lock(ANTHROPIC_LOCK), SCHEMAS, ANTHROPIC_KEY)
    router = OpenRouterProvider(lock(ROUTER_LOCK), SCHEMAS, ROUTER_KEY)
    for provider, host in ((native, "api.anthropic.com"), (router, "openrouter.ai")):
        looked_up.clear()
        error = failure(provider)
        assert (error.error_class, error.billing) == ("CONNECTION_ERROR", Billing.NOT_BILLED)
        assert set(looked_up) == {host}


@pytest.mark.parametrize("key", ["", " ", "fake\n", " fake", "fäke"])
def test_a_missing_or_malformed_key_stops_before_anything_is_sent(key: str) -> None:
    server = FakeServer(anthropic_reply())
    with pytest.raises(CapabilityError, match="ANTHROPIC_API_KEY is missing"):
        AnthropicProvider(lock(ANTHROPIC_LOCK), SCHEMAS, key, server.transport)
    with pytest.raises(CapabilityError, match="OPENROUTER_API_KEY is missing"):
        OpenRouterProvider(lock(ROUTER_LOCK), SCHEMAS, key, server.transport)
    assert server.requests == []


def test_an_adapter_refuses_a_lock_or_request_that_is_not_its_own() -> None:
    server = FakeServer({})
    with pytest.raises(ConfigError):
        AnthropicProvider(lock(ROUTER_LOCK), SCHEMAS, ANTHROPIC_KEY, server.transport)
    with pytest.raises(ConfigError):
        OpenRouterProvider(lock(ANTHROPIC_LOCK), SCHEMAS, ROUTER_KEY, server.transport)
    with pytest.raises(CapabilityError, match="made for"):
        anthropic_provider(server, client_version="anthropic 0.0.1")
    for make, other in ((anthropic_provider, "2023-06-01"), (router_provider, "v2")):
        with pytest.raises(CapabilityError, match="made for"):
            make(server, api_version=other)
    for provider in (anthropic_provider(server), router_provider(server)):
        with pytest.raises(ConfigError, match="other than the locked"):
            provider.body(model_request("another-model"))
    assert server.requests == []


# How replies are read ------------------------------------------------------------------------------


def test_anthropic_reply_is_read_without_its_reasoning() -> None:
    reply = anthropic_reply(
        content=[
            {"type": "thinking", "thinking": "PRIVATE REASONING", "signature": "SIGNED"},
            {"type": "text", "text": '{"type":'},
            {"type": "text", "text": '"REJECT"}'},
        ],
        usage={"cache_read_input_tokens": 40, "cache_creation_input_tokens": 8},
    )
    response = ask(anthropic_provider(FakeServer(reply)))
    assert response.content == '{"type":"REJECT"}'
    assert (response.finish_reason, response.identity_problem) == (Finish.STOP, None)
    assert (response.provider_request_id, response.returned_model) == ("req_1", "example-model-1")
    assert response.usage == Usage(
        input_tokens=100, output_tokens=20, cache_read_tokens=40, cache_write_tokens=8, reasoning_tokens=5
    )
    stored = response.raw_json or ""
    assert "PRIVATE REASONING" not in stored
    assert "SIGNED" not in stored
    assert json.loads(stored)["usage"] == reply["usage"]


def test_openrouter_reply_is_read_without_its_reasoning() -> None:
    reply = router_reply('{"type":"REJECT"}', message={"reasoning": "PRIVATE REASONING"})
    response = ask(router_provider(FakeServer(reply)))
    assert response.content == '{"type":"REJECT"}'
    assert (response.finish_reason, response.identity_problem) == (Finish.STOP, None)
    assert (response.provider_request_id, response.selected_endpoint) == ("gen-1", "ExampleHost")
    # 100 prompt tokens include 30 read from the cache and 10 written to it.
    assert response.usage == Usage(
        input_tokens=60,
        output_tokens=20,
        cache_read_tokens=30,
        cache_write_tokens=10,
        reasoning_tokens=5,
        charged_microusd=433,
    )
    assert "PRIVATE REASONING" not in (response.raw_json or "")


def test_the_name_a_reply_gives_is_passed_on_unchanged() -> None:
    native = ask(anthropic_provider(FakeServer(anthropic_reply(model="example-model-2"))))
    router = ask(router_provider(FakeServer(router_reply(model="example/model-2"))))
    assert (native.returned_model, router.returned_model) == ("example-model-2", "example/model-2")
    assert (native.requested_model, router.requested_model) == ("example-model-1", "example/model-1")


@pytest.mark.parametrize(
    ("reason", "finish"),
    [
        ("end_turn", Finish.STOP),
        ("max_tokens", Finish.LENGTH),
        ("model_context_window_exceeded", Finish.LENGTH),
        ("refusal", Finish.REFUSAL),
    ],
)
def test_anthropic_stop_reasons(reason: str, finish: Finish) -> None:
    response = ask(anthropic_provider(FakeServer(anthropic_reply("{}", stop_reason=reason))))
    assert (response.finish_reason, response.identity_problem) == (finish, None)


@pytest.mark.parametrize(
    ("reason", "finish"),
    [("stop", Finish.STOP), ("length", Finish.LENGTH), ("content_filter", Finish.REFUSAL)],
)
def test_openrouter_finish_reasons(reason: str, finish: Finish) -> None:
    response = ask(router_provider(FakeServer(router_reply(None, reason))))
    assert (response.finish_reason, response.content, response.identity_problem) == (finish, "", None)


@pytest.mark.parametrize(
    ("change", "problem"),
    [
        ({"stop_reason": "tool_use"}, "stop reason tool_use"),
        ({"stop_reason": "pause_turn"}, "stop reason pause_turn"),
        ({"content": [{"type": "fallback"}]}, "unexpected content fallback"),
        ({"usage": {"inference_geo": "us"}}, "region us"),
        ({"usage": {"service_tier": "priority"}}, "service tier priority"),
        ({"usage": {"speed": "fast"}}, "speed fast"),
    ],
)
def test_anthropic_reply_outside_the_lock_is_marked(change: dict, problem: str) -> None:
    response = ask(anthropic_provider(FakeServer(anthropic_reply(**change))))
    assert problem in (response.identity_problem or "")


def endpoints(*names: str) -> dict:
    available = [{"provider": n, "model": "example/model-1", "selected": True} for n in names]
    return {"route": {"endpoints": {"total": 2, "available": available}}}


@pytest.mark.parametrize(
    ("change", "problem"),
    [
        ({"openrouter_metadata": None}, "did not report its route"),
        ({"route": {"requested": "example/model-2"}}, "different requested model"),
        ({"route": {"strategy": "fallback"}}, "strategy fallback"),
        ({"route": {"attempt": 2}}, "router attempt 2"),
        ({"service_tier": "flex"}, "flex service tier"),
        ({"service_tier": "priority"}, "priority service tier"),
        ({"route": {"is_byok": True}}, "provider key"),
        ({"usage": {"is_byok": True}}, "provider key"),
        ({"route": {"pipeline": [{"type": "context_compression", "name": "x"}]}}, "ran context_compression"),
        ({"route": {"pipeline": [{"type": "some_new_stage"}]}}, "ran some_new_stage"),
        (endpoints("OtherHost"), "served by OtherHost"),
        (endpoints("ExampleHost", "OtherHost"), "served by ExampleHost, OtherHost"),
        (endpoints(), "an unnamed provider"),
        ({"finish": "tool_calls"}, "finish reason tool_calls"),
    ],
)
def test_openrouter_reply_outside_the_lock_is_marked(change: dict, problem: str) -> None:
    response = ask(router_provider(FakeServer(router_reply(**change))))
    assert problem in (response.identity_problem or "")


# Failures ------------------------------------------------------------------------------------------

STATUS_TABLE = [
    (400, "REQUEST_REJECTED", False, Billing.NOT_BILLED),
    (401, "AUTH_ERROR", False, Billing.NOT_BILLED),
    (402, "BILLING_ERROR", False, Billing.NOT_BILLED),
    (403, "AUTH_ERROR", False, Billing.NOT_BILLED),
    (404, "ROUTE_UNAVAILABLE", False, Billing.NOT_BILLED),
    (408, "TIMEOUT", True, Billing.AMBIGUOUS),
    (413, "REQUEST_REJECTED", False, Billing.NOT_BILLED),
    (422, "REQUEST_REJECTED", False, Billing.NOT_BILLED),
    (429, "RATE_LIMITED", True, Billing.NOT_BILLED),
    (500, "SERVER_ERROR", True, Billing.AMBIGUOUS),
    (502, "SERVER_ERROR", True, Billing.AMBIGUOUS),
    (503, "SERVER_ERROR", True, Billing.AMBIGUOUS),
    (504, "SERVER_ERROR", True, Billing.AMBIGUOUS),
    (529, "SERVER_ERROR", True, Billing.AMBIGUOUS),
]


@pytest.mark.parametrize(("status", "name", "retryable", "billing"), STATUS_TABLE)
def test_http_failures_are_classified_after_one_request(
    status: int, name: str, retryable: bool, billing: Billing
) -> None:
    """One request each, so neither client retries on its own."""
    native = FakeServer(anthropic_error(status))
    router = FakeServer(httpx2.Response(status, json=router_error(status)))
    for server, provider in ((native, anthropic_provider(native)), (router, router_provider(router))):
        error = failure(provider)
        assert (error.error_class, error.retryable, error.billing) == (name, retryable, billing)
        assert error.http_status == status
        assert "something failed" in (error.detail or "")
        assert len(server.requests) == 1


@pytest.mark.parametrize("body", [b"", b"<html>bad gateway</html>", b"[]", b'"text"', b'{"error": "flat"}'])
def test_failures_without_the_documented_body_are_still_classified(body: bytes) -> None:
    for make in (anthropic_provider, router_provider):
        error = failure(make(FakeServer(httpx2.Response(503, content=body))))
        assert (error.error_class, error.http_status) == ("SERVER_ERROR", 503)


@pytest.mark.parametrize(
    ("raised", "name", "billing"),
    [
        (httpx2.ConnectError("no route"), "CONNECTION_ERROR", Billing.NOT_BILLED),
        (httpx2.ConnectTimeout("slow"), "CONNECTION_ERROR", Billing.NOT_BILLED),
        (httpx2.ReadTimeout("slow"), "TIMEOUT", Billing.AMBIGUOUS),
        (httpx2.ReadError("cut off"), "CONNECTION_ERROR", Billing.AMBIGUOUS),
        (httpx2.RemoteProtocolError("cut off"), "CONNECTION_ERROR", Billing.AMBIGUOUS),
        (httpx2.DecodingError("garbled"), "CONNECTION_ERROR", Billing.AMBIGUOUS),
    ],
)
def test_a_lost_request_is_billed_unless_it_never_left(raised, name: str, billing: Billing) -> None:
    for make in (anthropic_provider, router_provider):
        server = FakeServer(raised)
        error = failure(make(server))
        assert (error.error_class, error.retryable, error.billing) == (name, True, billing)
        assert type(raised).__name__ in (error.detail or "")
        assert len(server.requests) == 1


def test_a_reached_spending_limit_is_an_account_problem_not_a_rate_limit() -> None:
    reply = anthropic_error(429, "rate_limit_error", details={"error_code": "enforced_spend_limit_reached"})
    error = failure(anthropic_provider(FakeServer(reply)))
    assert (error.error_class, error.retryable, error.http_status) == ("BILLING_ERROR", False, 429)


def test_the_providers_retry_advice_is_followed() -> None:
    body = {"type": "error", "error": {"type": "api_error", "message": "x"}}
    no = httpx2.Response(500, json=body, headers={"x-should-retry": "false"})
    assert failure(anthropic_provider(FakeServer(no))).retryable is False
    for status in (429, 503):
        wait = httpx2.Response(status, json=router_error(status), headers={"retry-after": "12"})
        assert failure(router_provider(FakeServer(wait))).retry_after_s == 12


def test_retry_after_accepts_seconds_and_dates() -> None:
    assert retry_after({}) is None
    assert retry_after({"retry-after": "1.2"}) == 2
    assert retry_after({"retry-after": "soon"}) is None
    assert retry_after({"retry-after": "inf"}) is None
    assert retry_after({"retry-after": "Wed, 21 Oct 2015 07:28:00 GMT"}) == 0
    assert (retry_after({"retry-after": "Wed, 21 Oct 2099 07:28:00 GMT"}) or 0) > 10**8


@pytest.mark.parametrize(
    ("body", "name", "retryable"),
    [
        (router_error(429, "rate_limit_exceeded"), "RATE_LIMITED", True),
        (router_error(502, "provider_unavailable", choices=[]), "SERVER_ERROR", True),
        (router_error(400, "context_length_exceeded"), "REQUEST_REJECTED", False),
        ({"error": {"message": "no code"}}, "PROVIDER_ERROR", False),
        ({"error": "flat"}, "PROVIDER_ERROR", False),
        ({"choices": [{"finish_reason": "error", "message": {"content": "{"}}]}, "PROVIDER_ERROR", False),
        (
            {"choices": [{"finish_reason": "stop", "message": {"content": "{}"}, **router_error(503)}]},
            "SERVER_ERROR",
            True,
        ),
    ],
)
def test_an_error_inside_a_success_reply_is_never_read_as_an_answer(body, name, retryable) -> None:
    error = failure(router_provider(FakeServer(body)))
    assert (error.error_class, error.retryable) == (name, retryable)
    assert (error.http_status, error.billing) == (200, Billing.AMBIGUOUS)


def test_a_failure_keeps_the_cost_the_provider_reports() -> None:
    body = router_error(502, usage={"prompt_tokens": 9, "completion_tokens": 1, "cost": 0.00002})
    for reply in (body, httpx2.Response(502, json=body)):
        usage = failure(router_provider(FakeServer(reply))).usage
        assert (usage.charged_microusd, usage.input_tokens) == (20, 9)


def test_a_refusal_sent_as_an_error_is_still_the_models_refusal() -> None:
    reply = httpx2.Response(403, json=router_error(403, "refusal"))
    response = ask(router_provider(FakeServer(reply)))
    assert (response.finish_reason, response.http_status) == (Finish.REFUSAL, 403)
    assert (response.returned_model, response.content, response.usage) == (None, "", Usage())


def test_a_filter_around_the_model_is_a_failure_of_its_own_class() -> None:
    reply = httpx2.Response(403, json=router_error(403, "content_policy_violation"))
    error = failure(router_provider(FakeServer(reply)))
    assert (error.error_class, error.retryable) == ("CONTENT_BLOCKED", False)


@pytest.mark.parametrize("content", [b"", b"not json", b"[]", b"{}", b"null"])
def test_a_success_status_with_an_unknown_body_is_a_failure(content: bytes) -> None:
    for make in (anthropic_provider, router_provider):
        error = failure(make(FakeServer(httpx2.Response(200, content=content))))
        assert (error.error_class, error.retryable) == ("MALFORMED_REPLY", False)
        assert error.billing is Billing.AMBIGUOUS


def test_failure_records_keep_named_facts_only_and_no_credentials() -> None:
    secret = f"key {ROUTER_KEY} Bearer abc.def sk-or-v1-0123456789abcdef"
    reply = {
        "error": {"code": 400, "message": secret + " " + "x" * 2_000, "metadata": {"raw": "PROMPT TEXT"}}
    }
    error = failure(router_provider(FakeServer(httpx2.Response(400, json=reply))))
    record = json.loads(error.detail or "")
    assert set(record) == {"code", "message"}
    assert len(record["message"]) == 500
    for word in (ROUTER_KEY, "abc.def", "sk-or", "PROMPT TEXT"):
        assert word not in (error.detail or "")
    assert redact("ask about skiing", "k1") == "ask about skiing"
    echoed = ask(router_provider(FakeServer(router_reply(id=f"gen-{ROUTER_KEY}"))))
    assert ROUTER_KEY not in (echoed.raw_json or "")


# Locks, prices and the catalogue -------------------------------------------------------------------


@pytest.mark.parametrize(
    ("base", "change", "message"),
    [
        (ROUTER_LOCK, {"model_id": "openrouter/auto"}, "exact model"),
        (ANTHROPIC_LOCK, {"model_id": "example-model-latest"}, "exact model"),
        (ROUTER_LOCK, {"model_id": "example/model-1:online"}, "pattern"),
        (ANTHROPIC_LOCK, {"model_id": "<locked-model-id>"}, "pattern"),
        (ROUTER_LOCK, {"endpoint_slug": None}, "exact endpoint"),
        (ROUTER_LOCK, {"endpoint_provider": None}, "exact endpoint"),
        (ROUTER_LOCK, {"supported_parameters": ("max_tokens", "response_format")}, "structured_outputs"),
        (ROUTER_LOCK, {"settings": {"seed": 1}}, "support for seed"),
        (ROUTER_LOCK, {"settings": {"thinking": "between_tools"}}, "Anthropic setting"),
        (ROUTER_LOCK, {"schema_keywords_removed": ("enum",)}, "local check"),
        (ANTHROPIC_LOCK, {"endpoint_slug": "x"}, "no endpoint"),
        (ANTHROPIC_LOCK, {"settings": {"temperature": "0"}}, "no temperature"),
        (ANTHROPIC_LOCK, {"settings": {"effort": "minimal"}}, "no effort level"),
        (ANTHROPIC_LOCK, {"schema_keywords_removed": ()}, "maxLength"),
        (ANTHROPIC_LOCK, {"cap_includes_reasoning": False}, "counts thinking"),
        (ANTHROPIC_LOCK, {"price": {**PRICE, "basis": "SYNTHETIC"}}, "LISTED"),
        (ANTHROPIC_LOCK, {"price": {**PRICE, "cache_write_usd_per_mtok": None}}, "cache prices"),
        (ANTHROPIC_LOCK, {"max_prompt_tokens": 100_001}, "context window"),
        (ANTHROPIC_LOCK, {"sources": ()}, "at least 1"),
        (ANTHROPIC_LOCK, {"sources": ("memory",)}, "https"),
        (ANTHROPIC_LOCK, {"checked_on": "recently"}, "pattern"),
        (ANTHROPIC_LOCK, {"surprise": 1}, "Extra inputs"),
    ],
)
def test_a_lock_that_is_vague_or_unbounded_is_refused(base: dict, change: dict, message: str) -> None:
    lock(base)
    with pytest.raises(ValidationError, match=message):
        lock(base, **change)


def test_a_new_version_behind_the_same_name_is_noticed() -> None:
    """The router's name for a model stays the same when it moves to a newer version."""

    def version(reported: str | None, locked: str | None) -> tuple[str | None, str | None]:
        one = {"provider": "ExampleHost", "model": reported, "selected": True}
        server = FakeServer(router_reply(route={"endpoints": {"total": 1, "available": [one]}}))
        response = ask(router_provider(server, routed_version=locked))
        return response.routed_version, response.identity_problem

    old, new = "example/model-1-20260101", "example/model-1-20260601"
    assert version(old, old) == (old, None)
    assert version(new, old) == (new, f"served with version {new}")
    assert version(None, old) == (None, "served with version None")
    assert version(new, None) == (new, None)
    with pytest.raises(ValidationError, match="no endpoint to choose"):
        lock(ANTHROPIC_LOCK, routed_version=old)


def test_every_lock_field_changes_its_hash() -> None:
    assert lock(ROUTER_LOCK).hash == lock(ROUTER_LOCK).hash
    changes = {
        "endpoint_slug": "examplehost",
        "max_output_tokens": 7_999,
        "routed_version": "example/model-1-20260101",
        "checked_on": "2026-12-14",
        "settings": {"effort": "low"},
        "price": {**PRICE, "output_usd_per_mtok": "10.01"},
    }
    hashes = {lock(ROUTER_LOCK, **{name: value}).hash for name, value in changes.items()}
    assert len(hashes | {lock(ROUTER_LOCK).hash}) == 7


def test_cached_tokens_are_priced_once_and_at_their_own_rate() -> None:
    price = PriceSnapshot.model_validate({**PRICE, "request_usd": "0.001"})
    usage = Usage(input_tokens=1_000, output_tokens=100, cache_read_tokens=500, cache_write_tokens=200)
    by_hand = 1_000 + 1_000 * 2 + 100 * 10 + 500 * 0.2 + 200 * 2.5
    assert actual_cost_microusd(price, usage) == by_hand == 4_600
    unknown = price.model_copy(update={"cache_read_usd_per_mtok": None})
    assert actual_cost_microusd(unknown, usage) is None
    assert actual_cost_microusd(unknown, usage.model_copy(update={"cache_read_tokens": 0})) == 4_500
    stated = usage.model_copy(update={"charged_microusd": 7})
    assert actual_cost_microusd(price, stated) == 7
    assert actual_cost_microusd(price, Usage(charged_microusd=0)) == 0


def test_the_reservation_covers_every_way_the_input_can_be_billed() -> None:
    chosen = lock(ANTHROPIC_LOCK)
    tokens_in, tokens_out = chosen.token_bound(1_000, 500)
    assert (tokens_in, tokens_out) == (1_000 + 2_048, 500 + 64)
    bound = max_cost_microusd(chosen.price, tokens_in, tokens_out)
    assert bound == math.ceil(3_048 * 2.5 + 564 * 10)
    for kind in ("input_tokens", "cache_read_tokens", "cache_write_tokens"):
        used = Usage(**{"input_tokens": 0, "output_tokens": tokens_out, kind: tokens_in})
        assert (actual_cost_microusd(chosen.price, used) or 0) <= bound


def test_reasoning_outside_the_cap_reserves_the_models_own_limit() -> None:
    assert lock(ROUTER_LOCK, cap_includes_reasoning=False).token_bound(0, 500)[1] == 8_000 + 64


ENDPOINT = {
    "tag": "examplehost/fp8",
    "provider_name": "ExampleHost",
    "model_id": "example/model-1",
    "context_length": 100_000,
    "max_completion_tokens": 8_000,
    "max_prompt_tokens": None,
    "quantization": "fp8",
    "status": 0,
    "supported_parameters": ["structured_outputs", "response_format", "reasoning", "max_tokens", "stop"],
    "supports_implicit_caching": True,
    "pricing": {
        "prompt": "0.000002",
        "completion": "0.00001",
        "request": "0",
        "input_cache_read": "0.0000002",
        "input_cache_write": "0.0000025",
    },
}


def listing(*others: dict, **changes) -> dict:
    base = {**ENDPOINT, "tag": "examplehost"}
    tier = {**ENDPOINT, "tag": "examplehost/fp8/fast", "service_tier": "priority"}
    similar = {**ENDPOINT, "tag": "examplehost/fp80"}
    return {
        "data": {
            "id": "example/model-1",
            "endpoints": [base, {**ENDPOINT, **changes}, tier, similar, *others],
        }
    }


def test_endpoint_listing_gives_the_facts_a_lock_needs() -> None:
    facts = endpoint_facts(listing(), "examplehost/fp8", "https://example.com")
    assert facts.price.input_usd_per_mtok == "2"
    assert facts.price.cache_read_usd_per_mtok == "0.2"
    assert (facts.context_tokens, facts.max_prompt_tokens, facts.max_output_tokens) == (
        100_000,
        100_000,
        8_000,
    )
    assert drift(lock(ROUTER_LOCK), facts) == ()
    tiers = {**ENDPOINT["pricing"], "overrides": [{"min_prompt_tokens": 20_000, "prompt": "0.000004"}]}
    tiered = endpoint_facts(listing(pricing=tiers), "examplehost/fp8", "https://example.com")
    assert drift(lock(ROUTER_LOCK), tiered) == ("max_prompt_tokens",)


@pytest.mark.parametrize(
    ("change", "found"),
    [
        ({"pricing": {**ENDPOINT["pricing"], "prompt": "0.0000021"}}, "price.input_usd_per_mtok"),
        ({"pricing": {**ENDPOINT["pricing"], "request": "0.01"}}, "price.request_usd"),
        ({"supported_parameters": ["max_tokens"]}, "supported_parameters"),
        ({"provider_name": "OtherHost"}, "endpoint_provider"),
        ({"max_completion_tokens": 4_000}, "max_output_tokens"),
    ],
)
def test_drift_names_what_changed(change: dict, found: str) -> None:
    facts = endpoint_facts(listing(**change), "examplehost/fp8", "https://example.com")
    assert drift(lock(ROUTER_LOCK), facts) == (found,)


def test_a_reply_without_a_stated_tier_is_accepted() -> None:
    """The documentation allows null when the provider does not report one."""
    assert ask(router_provider(FakeServer(router_reply(service_tier=None)))).identity_problem is None


@pytest.mark.parametrize(
    ("body", "message"),
    [
        ({}, "unexpected form"),
        ({"data": {"endpoints": [{"tag": "examplehost/fp8"}]}}, "unexpected form"),
        ({"data": {"endpoints": []}}, "0 endpoints"),
        ({"data": {"endpoints": [ENDPOINT, ENDPOINT]}}, "2 endpoints"),
        (listing(status=-2), "status -2"),
        (listing(service_tier="flex"), "flex service tier"),
        (listing({**ENDPOINT, "tag": "examplehost/fp8/us"}), "also match examplehost/fp8/us;"),
        (listing(pricing={"prompt": "0.1", "completion": "0.1"}), "no price for it"),
        (
            listing(pricing={**ENDPOINT["pricing"], "overrides": [{"utc_start": "01:00", "prompt": "0"}]}),
            "more than the prompt length",
        ),
    ],
)
def test_an_endpoint_that_cannot_be_pinned_or_priced_is_refused(body: dict, message: str) -> None:
    with pytest.raises(CapabilityError, match=message):
        endpoint_facts(body, "examplehost/fp8", "https://example.com")
