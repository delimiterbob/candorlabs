"""Single paid questions to a model, outside a negotiation: the call log, its budget, and one attempt.

The connection test and the final-offer experiments share this. Each keeps its own plan and its own rules
about repeating a call. A negotiation study uses the database and `gateway.py` instead.
"""

from __future__ import annotations

import asyncio
import json
import os
import time
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from candorlabs.canonical import canonical_json
from candorlabs.config.study import Profile
from candorlabs.errors import IntegrityError
from candorlabs.orchestration.gateway import identity_problem
from candorlabs.providers.base import (
    SETUP_ERRORS,
    Billing,
    ModelProvider,
    ModelRequest,
    PriceSnapshot,
    ProviderError,
    actual_cost_microusd,
    timeout_error,
)
from candorlabs.storage.repository import utc_now


class CallLog:
    """Append-only record. Every line reaches the disk before the next step, so a crash loses nothing.

    `bounds` gives the most that each planned call can cost, by call number.
    """

    def __init__(self, path: Path, bounds: Mapping[int, int]) -> None:
        self._path = path
        self._bounds = bounds
        text = path.read_text(encoding="utf-8") if path.exists() else ""
        try:
            self.lines: list[dict[str, Any]] = [json.loads(line) for line in text.splitlines()]
        except ValueError:
            raise IntegrityError(f"{path} is damaged; review it before any further call") from None
        self._by_call: dict[int, list[dict[str, Any]]] = {}
        self._counted = 0
        self.breached = False
        """Whether a call cost more than planned. Then no bound in this plan can be trusted any more."""
        for line in self.lines:
            self._index(line)

    def _index(self, line: dict[str, Any]) -> None:
        """Keep the running total. A call without a recorded end keeps its whole reservation."""
        if line["type"] not in {"started", "ended"}:
            return
        bound = self._bounds[line["call"]]
        self._by_call.setdefault(line["call"], []).append(line)
        if line["type"] == "started":
            self._counted += bound
        else:
            cost = int(line["counted_microusd"])
            self._counted += cost - bound
            self.breached |= cost > bound

    def add(self, kind: str, **facts: Any) -> None:
        line = {"type": kind, "at": utc_now(), **facts}
        with self._path.open("a", encoding="utf-8", newline="\n") as handle:
            handle.write(canonical_json(line) + "\n")
            handle.flush()
            os.fsync(handle.fileno())
        self.lines.append(line)
        self._index(line)

    def of(self, kind: str) -> list[dict[str, Any]]:
        return [line for line in self.lines if line["type"] == kind]

    def ended(self, number: int) -> list[dict[str, Any]]:
        return [line for line in self._by_call.get(number, ()) if line["type"] == "ended"]

    def starts(self, number: int) -> int:
        return sum(line["type"] == "started" for line in self._by_call.get(number, ()))

    @property
    def counted(self) -> int:
        """Money spent or possibly spent, in micro-dollars."""
        return self._counted

    def attempts(self, number: int) -> int:
        """Attempts that used up a chance. A failure of the account or the route can be tried again."""
        return self.starts(number) - sum(line["error_class"] in SETUP_ERRORS for line in self.ended(number))


async def attempt(
    request: ModelRequest, profile: Profile, price: PriceSnapshot, provider: ModelProvider, bound: int
) -> dict[str, Any]:
    """Ask once and describe what happened, including what it cost. Never raises for a failed call."""
    started = time.monotonic()
    try:
        reply = await asyncio.wait_for(provider.generate(request), timeout=request.timeout_s)
    except (TimeoutError, ProviderError) as raised:
        error = raised if isinstance(raised, ProviderError) else timeout_error()
        known = error.usage.charged_microusd
        maybe_billed = bound if error.billing is Billing.AMBIGUOUS else 0
        return {
            "latency_ms": int((time.monotonic() - started) * 1000),
            "error_class": error.error_class,
            "error": error.detail,
            "http_status": error.http_status,
            "retryable": error.retryable,
            "retry_after_s": error.retry_after_s,
            "counted_microusd": maybe_billed if known is None else known,
            "route_problem": None,
        }
    charged = reply.usage.charged_microusd
    computed = actual_cost_microusd(price, reply.usage.model_copy(update={"charged_microusd": None}))
    route_problem = reply.identity_problem or (
        "it answers a different request" if reply.request_id != request.request_id else None
    )
    cost = charged if charged is not None else None if route_problem else computed
    return {
        "latency_ms": int((time.monotonic() - started) * 1000),
        "error_class": None,
        "counted_microusd": bound if cost is None else cost,
        "charged_microusd": charged,
        "computed_microusd": computed,
        "differs_from_lock": identity_problem(reply, profile.returned_model, request.request_id),
        "route_problem": route_problem,
        "reply": reply.model_dump(mode="json"),
    }
