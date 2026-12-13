"""Native Anthropic Messages adapter (MI, ADR-27).

One call to `generate` sends exactly one request. The SDK's own retries are off, no model fallback is
requested, and no setting is taken from the environment.
"""

from __future__ import annotations

import json
import os
from typing import Any

import anthropic
import httpx2
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from candorlabs.errors import CapabilityError, ConfigError
from candorlabs.providers.base import (
    Finish,
    ModelRequest,
    ModelResponse,
    ProviderError,
    Usage,
    http_error,
)
from candorlabs.providers.lock import ModelLock
from candorlabs.providers.wire import (
    detail,
    malformed_reply,
    raw_record,
    require_key,
    retry_after,
    transport_error,
)

BASE_URL = "https://api.anthropic.com"
API_VERSION = "2026-10-21"
CLIENT_VERSION = f"anthropic {anthropic.__version__}"
REGION = "global"
"""The recorded prices are for this region. Others cost more."""

_FINISH = {
    "end_turn": Finish.STOP,
    "max_tokens": Finish.LENGTH,
    "model_context_window_exceeded": Finish.LENGTH,
    "refusal": Finish.REFUSAL,
}
_HIDDEN_BLOCKS = {"thinking", "redacted_thinking"}


class _Open(BaseModel):
    """Part of a reply. Unknown fields are ignored, because the API may add some at any time."""

    model_config = ConfigDict(frozen=True, extra="ignore", strict=True)


class _OutputDetails(_Open):
    thinking_tokens: int | None = None


class _Usage(_Open):
    input_tokens: int
    output_tokens: int
    cache_read_input_tokens: int | None = None
    cache_creation_input_tokens: int | None = None
    output_tokens_details: _OutputDetails | None = None
    inference_geo: str | None = None
    service_tier: str | None = None
    speed: str | None = None


class _Block(_Open):
    type: str
    text: str | None = None


class _Reply(_Open):
    id: str
    model: str
    stop_reason: str
    content: list[_Block] = Field(default_factory=list)
    usage: _Usage


class AnthropicProvider:
    """Sends one locked model the canonical request. `transport` exists so tests can replace the network."""

    def __init__(
        self,
        lock: ModelLock,
        schemas: dict[str, dict[str, Any]],
        api_key: str,
        transport: httpx2.AsyncBaseTransport | None = None,
    ) -> None:
        if lock.gateway != "anthropic":
            raise ConfigError("this adapter needs a lock for the native Anthropic API")
        if lock.client_version != CLIENT_VERSION or lock.api_version != API_VERSION:
            raise CapabilityError(
                f"the lock was made for {lock.client_version}, API {lock.api_version}, "
                f"not {CLIENT_VERSION}, API {API_VERSION}"
            )
        if os.environ.get("ANTHROPIC_CUSTOM_HEADERS"):
            raise CapabilityError("ANTHROPIC_CUSTOM_HEADERS is set and would change the requests; unset it")
        self._key = require_key(api_key, "ANTHROPIC_API_KEY")
        self._lock = lock
        self._schemas = {name: lock.transmitted_schema(schema) for name, schema in schemas.items()}
        self._client = anthropic.AsyncAnthropic(
            api_key=self._key,
            base_url=BASE_URL,
            max_retries=0,
            default_headers={"anthropic-version": API_VERSION},
            http_client=httpx2.AsyncClient(transport=transport, trust_env=False),
        )

    async def aclose(self) -> None:
        await self._client.close()

    def body(self, request: ModelRequest) -> dict[str, Any]:
        """The request as keyword arguments of `messages.create`. Anything unset is left out."""
        if request.model != self._lock.model_id:
            raise ConfigError("the request names a model other than the locked one")
        chosen = self._lock.settings
        output: dict[str, Any] = {
            "format": {"type": "json_schema", "schema": self._schemas[request.response_schema_id]}
        }
        if chosen.effort is not None:
            output["effort"] = chosen.effort
        body: dict[str, Any] = {
            "model": self._lock.model_id,
            "max_tokens": request.max_output_tokens,
            "system": request.system,
            "messages": [m.model_dump() for m in request.messages],
            "output_config": output,
            "service_tier": "standard_only",
        }
        if chosen.thinking is not None:
            body["thinking"] = {"type": chosen.thinking}
        return body

    async def generate(self, request: ModelRequest) -> ModelResponse:
        body = self.body(request)
        try:
            reply = await self._client.messages.with_raw_response.create(**body, timeout=request.timeout_s)
            text = await reply.text()
        except anthropic.APIStatusError as error:
            raise self._status_error(error) from None
        except anthropic.APIConnectionError as error:
            raise transport_error(error.__cause__, self._key) from None
        except httpx2.RequestError as error:
            raise transport_error(error, self._key) from None
        return self._read(request, text, reply.status_code, reply.headers.get("request-id"))

    def _status_error(self, error: anthropic.APIStatusError) -> ProviderError:
        """Classify an HTTP failure. A reached spending limit is an account problem, whatever its status."""
        envelope = error.body if isinstance(error.body, dict) else {}
        inner = envelope.get("error")
        facts = inner if isinstance(inner, dict) else {}
        more = facts.get("details")
        code = more.get("error_code") if isinstance(more, dict) else None
        headers = error.response.headers
        record = detail(
            self._key,
            type=facts.get("type"),
            code=code,
            message=facts.get("message"),
            request_id=headers.get("request-id"),
        )
        limit_reached = isinstance(code, str) and "spend_limit" in code
        failure = http_error(402 if limit_reached else error.status_code, retry_after(headers), detail=record)
        failure.http_status = error.status_code
        if headers.get("x-should-retry") == "false":
            failure.retryable = False
        return failure

    def _read(self, request: ModelRequest, text: str, status: int, request_id: str | None) -> ModelResponse:
        try:
            data = json.loads(text)
            reply = _Reply.model_validate(data)
        except ValidationError as error:
            fields = ", ".join(".".join(map(str, e["loc"])) or "body" for e in error.errors())
            raise malformed_reply(status, self._key, f"unexpected {fields}") from None
        except ValueError:
            raise malformed_reply(status, self._key, "not JSON") from None
        usage = reply.usage
        data["content"] = [
            {"type": b["type"], "omitted": True} if b["type"] in _HIDDEN_BLOCKS else b
            for b in data.get("content", [])
        ]
        return ModelResponse(
            request_id=request.request_id,
            provider_request_id=request_id or reply.id,
            requested_model=request.model,
            returned_model=reply.model,
            selected_endpoint=None,
            finish_reason=_FINISH.get(reply.stop_reason, Finish.STOP),
            content="".join(b.text or "" for b in reply.content if b.type == "text"),
            usage=Usage(
                input_tokens=usage.input_tokens,
                output_tokens=usage.output_tokens,
                cache_read_tokens=usage.cache_read_input_tokens,
                cache_write_tokens=usage.cache_creation_input_tokens,
                reasoning_tokens=None
                if usage.output_tokens_details is None
                else usage.output_tokens_details.thinking_tokens,
            ),
            http_status=status,
            identity_problem=_problem(reply),
            raw_json=raw_record(data, self._key),
        )


def _problem(reply: _Reply) -> str | None:
    """Anything that shows the request was not served as locked. The study pauses on it."""
    usage = reply.usage
    if reply.stop_reason not in _FINISH:
        return f"unexpected stop reason {reply.stop_reason}"
    if extra := {b.type for b in reply.content} - _HIDDEN_BLOCKS - {"text"}:
        return f"unexpected content {', '.join(sorted(extra))}"
    for name, value, expected in (
        ("region", usage.inference_geo, REGION),
        ("service tier", usage.service_tier, "standard"),
        ("speed", usage.speed, "standard"),
    ):
        if value is not None and value != expected:
            return f"the recorded price does not cover {name} {value}"
    return None
