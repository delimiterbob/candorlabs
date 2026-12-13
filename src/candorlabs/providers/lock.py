"""A model lock: one exact model, on one exact route, at one recorded price (MI-01, ADR-26).

Nothing here is discovered or guessed at run time. Every field is written down before a study is planned,
the lock becomes part of the study ID, and an adapter refuses anything the lock does not allow.
"""

from __future__ import annotations

from typing import Any, Literal, Self

from pydantic import Field, model_validator

from candorlabs.canonical import sha256_json
from candorlabs.domain.models import Frozen
from candorlabs.providers.base import PriceSnapshot

Gateway = Literal["anthropic", "openrouter"]
Effort = Literal["none", "minimal", "low", "medium", "high", "xhigh", "max"]
Thinking = Literal["adaptive", "between_tools", "disabled"]

OUTPUT_OVERHEAD_TOKENS = 64
"""Providers can report a few output tokens more than the cap that was sent."""
LOCAL_ONLY_KEYWORDS = ("maxLength",)
"""Schema rules that a provider may be unable to enforce. The local check enforces them in every case."""
_REQUIRED_PARAMETERS = frozenset({"max_tokens", "response_format", "structured_outputs"})


class ModelSettings(Frozen):
    """Optional request parameters. None means the parameter is not sent and the provider decides."""

    effort: Effort | None = None
    thinking: Thinking | None = None
    temperature: str | None = Field(default=None, pattern=r"^\d(\.\d+)?$")
    top_p: str | None = Field(default=None, pattern=r"^(0(\.\d+)?|1(\.0+)?)$")
    seed: int | None = Field(default=None, ge=0)

    @property
    def not_sent(self) -> tuple[str, ...]:
        return tuple(name for name, value in self.model_dump().items() if value is None)


class ModelLock(Frozen):
    lock_version: Literal[1] = 1
    gateway: Gateway
    model_id: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9._/-]*$")
    """Exact model name. Router suffixes such as `:online` are refused, because they change the request."""
    returned_model: str = Field(min_length=1)
    """The name a genuine reply carries. Seen in the approved probe, and often equal to `model_id`."""
    endpoint_slug: str | None = None
    """OpenRouter only: the full endpoint tag, not the base provider name if variants exist."""
    endpoint_provider: str | None = None
    """OpenRouter only: the provider's display name, which is what a reply reports."""
    routed_version: str | None = None
    """OpenRouter only: the dated version its route report names, seen in the connection test. A reply that
    reports another one is refused. Until it is known, a new version behind the same name goes unnoticed."""
    api_version: str = Field(min_length=1)
    client_version: str = Field(min_length=1)
    context_tokens: int = Field(gt=0)
    max_prompt_tokens: int = Field(gt=0)
    """Largest prompt for which the recorded price holds."""
    max_output_tokens: int = Field(gt=0)
    cap_includes_reasoning: bool
    """Whether reasoning counts against the output cap. If not, the model's own limit is reserved."""
    input_overhead_tokens: int = Field(default=2_048, ge=1_024)
    """Allowance for input the provider adds: the schema, its instructions and message framing."""
    supported_parameters: tuple[str, ...] = ()
    schema_keywords_removed: tuple[str, ...] = ()
    settings: ModelSettings = ModelSettings()
    version_is_exact: bool
    """False if the provider does not say which version it runs. Results then carry a drift risk."""
    price: PriceSnapshot
    checked_on: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")
    sources: tuple[str, ...] = Field(min_length=1)

    @model_validator(mode="after")
    def _exact_and_bounded(self) -> Self:
        words = set(self.model_id.lower().replace("/", "-").split("-"))
        if words & {"auto", "latest"}:
            raise ValueError("a lock needs an exact model, not an alias that can change")
        if self.price.basis != "LISTED":
            raise ValueError("a live price must have the basis LISTED")
        if self.price.cache_read_usd_per_mtok is None or self.price.cache_write_usd_per_mtok is None:
            raise ValueError("both cache prices are needed to bound the cost; write 0 only if listed as free")
        if self.max_prompt_tokens > self.context_tokens or self.max_output_tokens > self.context_tokens:
            raise ValueError("prompt and output limits cannot exceed the context window")
        if not set(self.schema_keywords_removed) <= set(LOCAL_ONLY_KEYWORDS):
            raise ValueError("only schema rules that the local check also enforces may be left out")
        if any(not s.startswith("https://") for s in self.sources):
            raise ValueError("sources must be https links")
        getattr(self, f"_check_{self.gateway}")()
        return self

    def _check_anthropic(self) -> None:
        chosen = self.settings
        if (self.endpoint_slug, self.endpoint_provider, self.routed_version) != (None, None, None):
            raise ValueError("the native API has no endpoint to choose")
        if chosen.temperature is not None or chosen.top_p is not None or chosen.seed is not None:
            raise ValueError("this API version has no temperature, top_p or seed")
        if chosen.effort in {"none", "minimal"}:
            raise ValueError(f"the native API has no effort level {chosen.effort}")
        if "maxLength" not in self.schema_keywords_removed:
            raise ValueError("the native API refuses a schema with maxLength, so the lock must remove it")
        if not self.cap_includes_reasoning:
            raise ValueError("the native API counts thinking against max_tokens")

    def _check_openrouter(self) -> None:
        if not self.endpoint_slug or not self.endpoint_provider:
            raise ValueError("an OpenRouter lock needs the exact endpoint and its provider name")
        if self.settings.thinking == "between_tools":
            raise ValueError("between_tools is an Anthropic setting")
        needed = set(_REQUIRED_PARAMETERS)
        needed |= {n for n in ("temperature", "top_p", "seed") if getattr(self.settings, n) is not None}
        if self.settings.effort is not None or self.settings.thinking is not None:
            needed.add("reasoning")
        if missing := needed - set(self.supported_parameters):
            raise ValueError(f"the endpoint does not list support for {', '.join(sorted(missing))}")

    @property
    def hash(self) -> str:
        return sha256_json(self.model_dump(mode="json"))

    def token_bound(self, wire_bytes: int, max_output_tokens: int) -> tuple[int, int]:
        """The most input and output tokens one attempt can be billed for (MI-03)."""
        output = max_output_tokens if self.cap_includes_reasoning else self.max_output_tokens
        return wire_bytes + self.input_overhead_tokens, output + OUTPUT_OVERHEAD_TOKENS

    def transmitted_schema(self, schema: dict[str, Any]) -> dict[str, Any]:
        """The schema as sent: without the dialect marker and the rules this lock says to leave out."""
        dropped = {"$schema", *self.schema_keywords_removed}

        def strip(node: Any, names: bool = False) -> Any:
            """`names` is true for a mapping whose keys are field names, which are never dropped."""
            if isinstance(node, dict):
                return {
                    key: strip(value, names=not names and key == "properties")
                    for key, value in node.items()
                    if names or key not in dropped
                }
            return [strip(item) for item in node] if isinstance(node, list) else node

        result: dict[str, Any] = strip(schema)
        return result
