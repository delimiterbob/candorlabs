"""Executes one logical model call: reserve, send, retry within frozen limits, record (MI-02)."""

from __future__ import annotations

import asyncio
import time
from collections.abc import Awaitable, Callable
from typing import Any

from candorlabs.canonical import sha256_text
from candorlabs.config.manifest import FrozenStudy
from candorlabs.config.study import CallPolicy
from candorlabs.domain.models import Frozen
from candorlabs.orchestration.ledger import BudgetDeniedError, Reservation
from candorlabs.providers.base import (
    SETUP_ERRORS,
    Billing,
    Finish,
    ModelProvider,
    ModelRequest,
    ModelResponse,
    ProviderError,
    actual_cost_microusd,
    max_cost_microusd,
    timeout_error,
)
from candorlabs.storage.repository import Repository

Sleep = Callable[[float], Awaitable[Any]]


class StudyPause(Exception):
    """Stop the whole study now, leaving every run resumable or recorded."""

    def __init__(self, reason: str, *, budget: bool = False) -> None:
        super().__init__(reason)
        self.reason = reason
        self.budget = budget


class CallFailedError(Exception):
    """The logical call ended without a usable transport response."""

    def __init__(self, error_class: str) -> None:
        super().__init__(error_class)
        self.error_class = error_class


class LogicalCall(Frozen):
    """Identity of one question to one model. Repairs are separate logical calls."""

    study_id: str
    run_id: str
    turn_index: int
    repair: bool

    @property
    def id(self) -> str:
        return sha256_text(f"call|{self.run_id}|{self.turn_index}|{int(self.repair)}")

    def attempt_id(self, attempt_no: int) -> str:
        return sha256_text(f"attempt|{self.id}|{attempt_no}")[:32]


def backoff_seconds(policy: CallPolicy, attempt_id: str, attempt_no: int, retry_after: int | None) -> float:
    """Frozen delay plus up to 250 ms of jitter derived from the attempt, so schedules are repeatable."""
    jitter = int(attempt_id[:8], 16) % 250 / 1000
    return max(policy.backoff_s[attempt_no - 2], retry_after or 0) + jitter


class Gateway:
    """The only component that talks to providers."""

    def __init__(
        self, repo: Repository, providers: dict[str, ModelProvider], sleep: Sleep = asyncio.sleep
    ) -> None:
        self._repo = repo
        self._providers = providers
        self._sleep = sleep
        self._slots: dict[str, asyncio.Semaphore] = {}

    async def call(
        self, call: LogicalCall, request: ModelRequest, study: FrozenStudy
    ) -> tuple[str, ModelResponse]:
        """Return (attempt_id, response). Reuses a stored response after a crash instead of paying twice."""
        policy: CallPolicy = study.config.calls
        history = self._repo.attempts(call.id)
        for row in history:
            if row["status"] == "SUCCEEDED":
                return row["attempt_id"], ModelResponse.model_validate_json(row["body_json"])
            if row["status"] == "QUARANTINED":
                raise StudyPause("a quarantined response needs review")
            if row["status"] == "IN_FLIGHT":
                self._repo.abandon_attempt(row["attempt_id"])
        error_class, retry_after = "INTERRUPTED", None
        # A setup error says nothing about this call, so it does not use up one of the allowed attempts.
        counted = [r for r in history if r["error_class"] not in SETUP_ERRORS]
        if counted and counted[-1]["status"] == "FAILED":
            error_class = counted[-1]["error_class"]
            if not counted[-1]["retryable"]:
                raise CallFailedError(error_class)
        number = len(history)
        for tried in range(len(counted), policy.max_attempts):
            number += 1
            attempt_id = call.attempt_id(number)
            if tried:
                await self._sleep(backoff_seconds(policy, attempt_id, tried + 1, retry_after))
            try:
                async with self._slot(request.profile_id, study):
                    return attempt_id, await self._attempt(call, request, study, attempt_id, number)
            except ProviderError as error:
                error_class, retry_after = error.error_class, error.retry_after_s
                if error_class in SETUP_ERRORS:
                    raise StudyPause(f"{request.profile_id}: {error_class}; fix it and resume") from error
                if not error.retryable or (retry_after or 0) > policy.max_retry_after_s:
                    break
        raise CallFailedError(error_class)

    def _slot(self, profile_id: str, study: FrozenStudy) -> asyncio.Semaphore:
        """Limits requests in flight per model. Waiting here costs no reservation and no timeout."""
        limit = study.config.execution.calls_per_profile
        return self._slots.setdefault(profile_id, asyncio.Semaphore(limit))

    async def _attempt(
        self, call: LogicalCall, request: ModelRequest, study: FrozenStudy, attempt_id: str, number: int
    ) -> ModelResponse:
        request = request.model_copy(update={"request_id": attempt_id})
        profile = study.config.profile(request.profile_id)
        price = study.config.price_of(profile)
        bound = max_cost_microusd(
            price, *profile.token_bound(request.wire_bytes(), request.max_output_tokens)
        )
        reservation = Reservation(
            attempt_id=attempt_id,
            study_id=call.study_id,
            run_id=call.run_id,
            profile_id=request.profile_id,
            microusd=bound,
        )
        try:
            self._repo.start_attempt(
                request,
                run_id=call.run_id,
                turn_index=call.turn_index,
                logical_call_id=call.id,
                attempt_no=number,
                repair=call.repair,
                reservation=reservation,
                study=study,
            )
        except BudgetDeniedError as denied:
            raise StudyPause(str(denied), budget=True) from denied
        started = time.monotonic()

        def elapsed() -> int:
            return int((time.monotonic() - started) * 1000)

        try:
            response = await asyncio.wait_for(
                self._providers[request.profile_id].generate(request), timeout=request.timeout_s
            )
        except TimeoutError:
            error = timeout_error()
            self._repo.fail_attempt(attempt_id, error, elapsed())
            raise error from None
        except ProviderError as error:
            if self._repo.fail_attempt(attempt_id, error, elapsed()):
                raise StudyPause("actual cost exceeded the reservation", budget=True) from error
            raise
        except Exception as unexpected:
            # An adapter defect. Cost is unknown, so keep the reservation and stop.
            broken = ProviderError("ADAPTER_ERROR", retryable=False, billing=Billing.AMBIGUOUS)
            self._repo.fail_attempt(attempt_id, broken, elapsed())
            raise StudyPause(f"adapter error: {type(unexpected).__name__}") from unexpected

        problem = _identity_problem(response, profile.returned_model, attempt_id)
        response = response.model_copy(update={"request_id": attempt_id, "identity_problem": problem})
        usage = response.usage
        breach = self._repo.finish_attempt(
            response,
            latency_ms=elapsed(),
            # The recorded price may not apply to a model or route that was not asked for.
            charged=usage.charged_microusd if problem else actual_cost_microusd(price, usage),
            quarantined=problem is not None,
        )
        if problem is not None:
            raise StudyPause(f"a reply was quarantined: {problem}")
        if breach:
            raise StudyPause("actual cost exceeded the reservation", budget=True)
        return response


def _identity_problem(response: ModelResponse, expected_model: str, attempt_id: str) -> str | None:
    """Why this reply cannot be trusted to answer this request from the planned model, if so."""
    if response.request_id != attempt_id:
        return "it answers a different request"
    unnamed_refusal = response.finish_reason is Finish.REFUSAL and response.returned_model is None
    if response.returned_model != expected_model and not unnamed_refusal:
        return f"the provider answered as {response.returned_model}"
    return response.identity_problem
