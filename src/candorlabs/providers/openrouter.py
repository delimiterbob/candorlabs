"""OpenRouter Chat Completions adapter (MI, ADR-28).

Each request names one model and one endpoint, forbids fallbacks and asks the router to report what it
did. A reply that came by any other way is marked, and the study pauses on it.
"""

from __future__ import annotations

import json
import re
from decimal import Decimal
from math import ceil
from typing import Any, Literal

import httpx2
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from candorlabs.errors import CapabilityError, ConfigError
from candorlabs.providers.base import (
    Billing,
    Finish,
    ModelRequest,
    ModelResponse,
    PriceSnapshot,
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

BASE_URL = "https://openrouter.ai/api/v1"
API_VERSION = "v1"
CLIENT_VERSION = f"httpx2 {httpx2.__version__}"
PLUGINS_OFF = ("context-compression", "response-healing", "web")
"""Router features that rewrite a request or a reply. An account default can switch them on."""
STANDARD_TIER = "default"
"""Without this, a faster or cheaper service of the same provider may answer. It may run differently."""

_FINISH = {"stop": Finish.STOP, "length": Finish.LENGTH, "content_filter": Finish.REFUSAL}
_HIDDEN_FIELDS = ("reasoning", "reasoning_content", "reasoning_details")


class _Open(BaseModel):
    """Part of a reply. Unknown fields are ignored, because the API may add some at any time."""

    model_config = ConfigDict(frozen=True, extra="ignore", strict=True)


class _PromptDetails(_Open):
    cached_tokens: int | None = None
    cache_write_tokens: int | None = None


class _CompletionDetails(_Open):
    reasoning_tokens: int | None = None


class _Usage(_Open):
    prompt_tokens: int = Field(ge=0)
    completion_tokens: int = Field(ge=0)
    prompt_tokens_details: _PromptDetails | None = None
    completion_tokens_details: _CompletionDetails | None = None
    cost: float | int | None = Field(default=None, ge=0, allow_inf_nan=False)
    is_byok: bool | None = None


class _Message(_Open):
    content: str | None = None
    refusal: str | None = None


class _Choice(_Open):
    finish_reason: str
    message: _Message


class _Candidate(_Open):
    provider: str
    model: str | None = None
    selected: bool


class _Candidates(_Open):
    available: list[_Candidate]


class _Stage(_Open):
    type: str


class _Route(_Open):
    requested: str
    strategy: str
    attempt: int
    is_byok: bool
    endpoints: _Candidates
    pipeline: list[_Stage] = Field(default_factory=list)


class _Reply(_Open):
    id: str
    model: str
    object: Literal["chat.completion"]
    choices: list[_Choice] = Field(min_length=1, max_length=1)
    usage: _Usage | None = None
    service_tier: str | None = None
    openrouter_metadata: _Route | None = None


def listing_url(model_id: str) -> str:
    return f"{BASE_URL}/models/{model_id}/endpoints"


def fetch_listing(model_id: str, transport: httpx2.BaseTransport | None = None) -> dict[str, Any]:
    """Read the public list of endpoints for one model. It needs no key and none is sent."""
    if not re.fullmatch(r"[a-z0-9][a-z0-9._-]*/[a-z0-9][a-z0-9._-]*", model_id):
        raise ConfigError(f"{model_id!r} is not an OpenRouter model name")
    try:
        with httpx2.Client(
            transport=transport, trust_env=False, follow_redirects=False, timeout=30
        ) as client:
            reply = client.get(listing_url(model_id))
        data = reply.json() if reply.status_code == 200 else None
    except (httpx2.RequestError, ValueError) as error:
        raise CapabilityError(f"cannot read the listing of {model_id}: {type(error).__name__}") from None
    if not isinstance(data, dict):
        raise CapabilityError(f"cannot read the listing of {model_id}: status {reply.status_code}")
    return data


class OpenRouterProvider:
    """Sends one locked model to one locked endpoint. `transport` exists so tests can replace the network."""

    def __init__(
        self,
        lock: ModelLock,
        schemas: dict[str, dict[str, Any]],
        api_key: str,
        transport: httpx2.AsyncBaseTransport | None = None,
    ) -> None:
        if lock.gateway != "openrouter":
            raise ConfigError("this adapter needs a lock for OpenRouter")
        if lock.client_version != CLIENT_VERSION or lock.api_version != API_VERSION:
            raise CapabilityError(
                f"the lock was made for {lock.client_version}, API {lock.api_version}, "
                f"not {CLIENT_VERSION}, API {API_VERSION}"
            )
        self._key = require_key(api_key, "OPENROUTER_API_KEY")
        self._lock = lock
        self._schemas = {name: lock.transmitted_schema(schema) for name, schema in schemas.items()}
        self._client = httpx2.AsyncClient(
            transport=transport,
            trust_env=False,
            follow_redirects=False,
            headers={"Authorization": f"Bearer {self._key}", "X-OpenRouter-Metadata": "enabled"},
        )

    async def aclose(self) -> None:
        await self._client.aclose()

    def body(self, request: ModelRequest) -> dict[str, Any]:
        """The request body. Anything unset is left out, and nothing allows a substitute."""
        lock, chosen = self._lock, self._lock.settings
        if request.model != lock.model_id:
            raise ConfigError("the request names a model other than the locked one")
        body: dict[str, Any] = {
            "model": lock.model_id,
            "messages": [
                {"role": "system", "content": request.system},
                *(m.model_dump() for m in request.messages),
            ],
            "max_tokens": request.max_output_tokens,
            "stream": False,
            "service_tier": STANDARD_TIER,
            "provider": {
                "only": [lock.endpoint_slug],
                "allow_fallbacks": False,
                "require_parameters": True,
                "max_price": _ceiling(lock.price),
            },
            "plugins": [{"id": name, "enabled": False} for name in PLUGINS_OFF],
            "response_format": {
                "type": "json_schema",
                "json_schema": {
                    "name": request.response_schema_id,
                    "strict": True,
                    "schema": self._schemas[request.response_schema_id],
                },
            },
        }
        if chosen.temperature is not None:
            body["temperature"] = float(chosen.temperature)
        if chosen.top_p is not None:
            body["top_p"] = float(chosen.top_p)
        if chosen.seed is not None:
            body["seed"] = chosen.seed
        if "reasoning" in lock.supported_parameters:
            reasoning: dict[str, Any] = {"exclude": True}
            if chosen.thinking is not None:
                reasoning["enabled"] = chosen.thinking == "adaptive"
            if chosen.effort is not None:
                reasoning["effort"] = chosen.effort
            body["reasoning"] = reasoning
        return body

    async def generate(self, request: ModelRequest) -> ModelResponse:
        try:
            reply = await self._client.post(
                f"{BASE_URL}/chat/completions", json=self.body(request), timeout=request.timeout_s
            )
        except httpx2.RequestError as error:
            raise transport_error(error, self._key) from None
        status = reply.status_code
        try:
            data = json.loads(reply.text)
        except ValueError:
            data = None
        if not isinstance(data, dict):
            if status == 200:
                raise malformed_reply(status, self._key, "not a JSON object")
            data = {}
        fault = _fault(data)
        if status != 200 or fault is not None:
            return self._failed(request, status, fault or {}, data, reply.headers)
        return self._read(request, data)

    def _failed(
        self,
        request: ModelRequest,
        status: int,
        fault: dict[str, Any],
        data: dict[str, Any],
        headers: httpx2.Headers,
    ) -> ModelResponse:
        """Raise the classified failure, or return a refusal that the provider reported as an error."""
        more = fault.get("metadata")
        kind = more.get("error_type") if isinstance(more, dict) else None
        code = fault.get("code")
        usage = _known_usage(data)
        record = detail(
            self._key,
            type=kind,
            code=code,
            message=fault.get("message"),
            request_id=data.get("id"),
        )
        if kind == "refusal":
            return ModelResponse(
                request_id=request.request_id,
                provider_request_id=data.get("id") if isinstance(data.get("id"), str) else None,
                requested_model=request.model,
                returned_model=None,
                selected_endpoint=None,
                finish_reason=Finish.REFUSAL,
                content="",
                usage=usage,
                http_status=status,
                raw_json=record,
            )
        if kind == "content_policy_violation":
            raise ProviderError(
                "CONTENT_BLOCKED",
                retryable=False,
                billing=Billing.AMBIGUOUS,
                http_status=status,
                usage=usage,
                detail=record,
            )
        meant = status if status != 200 else code
        if not isinstance(meant, int) or isinstance(meant, bool) or meant < 400:
            raise ProviderError(
                "PROVIDER_ERROR",
                retryable=False,
                billing=Billing.AMBIGUOUS,
                http_status=status,
                usage=usage,
                detail=record,
            )
        failure = http_error(meant, retry_after(headers), usage=usage, detail=record)
        failure.http_status = status
        if status == 200:
            # The provider had started to answer, so even a rate limit may have been billed.
            failure.billing = Billing.AMBIGUOUS
        raise failure

    def _read(self, request: ModelRequest, data: dict[str, Any]) -> ModelResponse:
        try:
            reply = _Reply.model_validate(data)
        except ValidationError as error:
            fields = ", ".join(".".join(map(str, e["loc"])) or "body" for e in error.errors())
            raise malformed_reply(200, self._key, f"unexpected {fields}") from None
        choice, route = reply.choices[0], reply.openrouter_metadata
        chosen = [c for c in route.endpoints.available if c.selected] if route else []
        message = data["choices"][0]["message"]
        for name in _HIDDEN_FIELDS:
            if message.get(name):
                message[name] = {"omitted": True}
        return ModelResponse(
            request_id=request.request_id,
            provider_request_id=reply.id,
            requested_model=request.model,
            returned_model=reply.model,
            selected_endpoint=chosen[0].provider if len(chosen) == 1 else None,
            routed_version=chosen[0].model if len(chosen) == 1 else None,
            finish_reason=_FINISH.get(choice.finish_reason, Finish.STOP),
            content=choice.message.content or "",
            usage=_known_usage(data),
            identity_problem=self._problem(reply, chosen),
            raw_json=raw_record(data, self._key),
        )

    def _problem(self, reply: _Reply, chosen: list[_Candidate]) -> str | None:
        """Anything that shows the request was not served as locked. The study pauses on it."""
        route, finish = reply.openrouter_metadata, reply.choices[0].finish_reason
        if finish not in _FINISH:
            return f"unexpected finish reason {finish}"
        if route is None:
            return "the router did not report its route"
        if route.requested != self._lock.model_id:
            return "the router reports a different requested model"
        if route.strategy != "direct":
            return f"routing strategy {route.strategy}"
        if route.attempt != 1:
            return f"served on router attempt {route.attempt}"
        if [c.provider for c in chosen] != [self._lock.endpoint_provider]:
            return f"served by {', '.join(c.provider for c in chosen) or 'an unnamed provider'}"
        if self._lock.routed_version not in {None, chosen[0].model}:
            return f"served with version {chosen[0].model}"
        if reply.service_tier not in {None, STANDARD_TIER}:
            return f"served by the {reply.service_tier} service tier"
        if route.is_byok or (reply.usage is not None and reply.usage.is_byok):
            return "served with a provider key of the account, which the recorded price does not cover"
        if route.pipeline:
            return f"the router ran {', '.join(sorted({s.type for s in route.pipeline}))}"
        return None


def _ceiling(price: PriceSnapshot) -> dict[str, float]:
    """The router refuses the request if the endpoint now costs more than the recorded price."""
    return {
        "prompt": float(price.input_usd_per_mtok),
        "completion": float(price.output_usd_per_mtok),
        "request": float(price.request_usd),
    }


def _fault(data: dict[str, Any]) -> dict[str, Any] | None:
    """An error anywhere in the body. OpenRouter can report one with status 200, even beside partial text."""
    if data.get("error"):
        found = data["error"]
        return found if isinstance(found, dict) else {"message": str(found)}
    choices = data.get("choices")
    for choice in choices if isinstance(choices, list) else []:
        if isinstance(choice, dict) and (choice.get("error") or choice.get("finish_reason") == "error"):
            found = choice.get("error")
            return found if isinstance(found, dict) else {"message": "finish reason error"}
    return None


def _known_usage(data: dict[str, Any]) -> Usage:
    """Token counts and cost, if the body has them in the documented form.

    `prompt_tokens` includes cached tokens, so they are subtracted here and counted once.
    """
    try:
        usage = _Usage.model_validate(data.get("usage"))
    except ValidationError:
        return Usage()
    prompt, completion = usage.prompt_tokens_details, usage.completion_tokens_details
    read = prompt.cached_tokens if prompt else None
    written = prompt.cache_write_tokens if prompt else None
    fresh = usage.prompt_tokens - (read or 0) - (written or 0)
    return Usage(
        input_tokens=fresh if fresh >= 0 else None,
        output_tokens=usage.completion_tokens,
        cache_read_tokens=read,
        cache_write_tokens=written,
        reasoning_tokens=completion.reasoning_tokens if completion else None,
        charged_microusd=None if usage.cost is None else ceil(Decimal(str(usage.cost)) * 1_000_000),
    )
