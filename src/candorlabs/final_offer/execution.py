"""Asks the planned questions within the approved budget and keeps every attempt (PS-05, OS-02)."""

from __future__ import annotations

import asyncio
import json
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any, Literal

from candorlabs.canonical import sha256_text
from candorlabs.domain.models import Frozen
from candorlabs.final_offer.design import (
    Case,
    Plan,
    Question,
    build_request,
    request_hash,
    schema_for,
)
from candorlabs.orchestration.gateway import Sleep, backoff_seconds
from candorlabs.orchestration.single_calls import CallLog, attempt
from candorlabs.providers.base import SETUP_ERRORS, ModelProvider, ModelRequest
from candorlabs.providers.mock import ScriptedProvider

RESULTS_FILE = "results.jsonl"
STOP_AFTER_FAILURES = 5
"""Questions in a row that ended without any reply. More of them would only add missing answers."""
State = Literal["open", "answered", "failed", "quarantined"]


class Progress(Frozen):
    """What has been asked so far. It shows no answers, so that nobody steers a study by them."""

    planned: int
    answered: int
    failed: int
    open: int
    attempts: int
    counted_microusd: int
    stopped: str | None

    @property
    def complete(self) -> bool:
        return self.open == 0 and self.stopped is None


def open_log(plan: Plan, folder: Path) -> CallLog:
    return CallLog(folder / RESULTS_FILE, {q.number: q.bound_microusd for q in plan.questions})


def state_of(plan: Plan, log: CallLog, number: int) -> State:
    """Derived from the log alone, so a restart continues where the last run stopped."""
    ended = [line for line in log.ended(number) if line["error_class"] not in SETUP_ERRORS]
    last = ended[-1] if ended else None
    if last is not None and last["error_class"] is None:
        return "quarantined" if last["differs_from_lock"] else "answered"
    if log.attempts(number) >= plan.design.calls.max_attempts:
        return "failed"
    final = last is not None and (
        not last["retryable"] or (last["retry_after_s"] or 0) > plan.design.calls.max_retry_after_s
    )
    return "failed" if final else "open"


def progress(plan: Plan, log: CallLog, stopped: str | None = None) -> Progress:
    states = [state_of(plan, log, q.number) for q in plan.questions]
    return Progress(
        planned=len(states),
        answered=states.count("answered"),
        failed=states.count("failed"),
        open=states.count("open") + states.count("quarantined"),
        attempts=len(log.of("started")),
        counted_microusd=log.counted,
        stopped=stopped,
    )


def make_request(plan: Plan, case: Case, question: Question, request_id: str) -> ModelRequest:
    system, messages = build_request(plan.wording, plan.loyalty_clause, case, question)
    return ModelRequest(
        request_id=request_id,
        profile_id=question.profile_id,
        model=plan.profile(question.profile_id).model,
        system=system,
        messages=messages,
        response_schema_id=schema_for(question.support),
        max_output_tokens=plan.design.calls.max_output_tokens,
        timeout_s=plan.design.calls.timeout_s,
        metadata_hash=sha256_text(f"final-offer|{question.number}"),
    )


def attempt_id(plan_id: str, number: int, attempt_no: int) -> str:
    """`plan_id` is `plan.id`, which hashes the whole plan. Compute it once, not per question."""
    return sha256_text(f"final-offer|{plan_id}|{number}|{attempt_no}")[:32]


async def ask_all(
    plan: Plan,
    folder: Path,
    providers: Mapping[str, ModelProvider],
    approved_microusd: int,
    *,
    sleep: Sleep = asyncio.sleep,
    should_stop: Callable[[], bool] = lambda: False,
) -> Progress:
    """Ask each open question in the planned order, several at a time. Safe to repeat."""
    log = open_log(plan, folder)
    plan_id = plan.id
    log.add("approved", plan_id=plan_id, max_cost_microusd=approved_microusd)
    states = {q.number: state_of(plan, log, q.number) for q in plan.questions}
    if log.breached or "quarantined" in states.values():
        reason = "an earlier reply cost more than its bound or came from elsewhere; review it first"
        return progress(plan, log, reason)
    cases = {c.case_id: c for c in plan.cases}
    waiting = iter([q for q in plan.questions if states[q.number] == "open"])
    stopped: list[str] = []
    in_a_row = 0

    async def one(question: Question) -> None:
        nonlocal in_a_row
        profile = plan.profile(question.profile_id)
        while state_of(plan, log, question.number) == "open":
            # The total number of starts names the attempt, so a repeated attempt never reuses an ID.
            request_id = attempt_id(plan_id, question.number, log.starts(question.number) + 1)
            tried = log.attempts(question.number)
            if tried:
                ended = log.ended(question.number)
                wait = ended[-1]["retry_after_s"] if ended else None
                await sleep(backoff_seconds(plan.design.calls, request_id, tried + 1, wait))
            if stopped or should_stop():
                return
            if log.counted + question.bound_microusd > approved_microusd:
                stopped.append("the next question could exceed the approved budget")
                return
            request = make_request(plan, cases[question.case_id], question, request_id)
            sent = request_hash(request.system, request.messages, request.response_schema_id)
            if sent != question.request_hash:
                stopped.append("a question no longer matches the plan")
                return
            log.add("started", call=question.number, request_id=request.request_id)
            result = await attempt(
                request, profile, plan.price_of(profile), providers[profile.id], question.bound_microusd
            )
            log.add("ended", call=question.number, **result)
            if log.breached:
                stopped.append("a question cost more than its upper bound")
            elif result["error_class"] in SETUP_ERRORS:
                stopped.append(f"{profile.id}: {result['error_class']}; fix it and run again")
            elif result["error_class"] is None and result["differs_from_lock"]:
                stopped.append(f"{profile.id}: {result['differs_from_lock']}")
            if stopped:
                return
        in_a_row = in_a_row + 1 if state_of(plan, log, question.number) == "failed" else 0
        if in_a_row >= STOP_AFTER_FAILURES:
            stopped.append(f"{in_a_row} questions in a row got no reply")

    async def worker() -> None:
        for question in waiting:
            if stopped or should_stop():
                return
            await one(question)

    async with asyncio.TaskGroup() as group:
        for _ in range(plan.design.workers):
            group.create_task(worker())
    if not stopped and should_stop() and progress(plan, log).open:
        stopped.append("stopped by the user")
    if stopped:
        log.add("stopped", reason=stopped[0])
    return progress(plan, log, stopped[0] if stopped else None)


# Stand-ins -----------------------------------------------------------------------------------------


def stand_ins() -> dict[str, ModelProvider]:
    """Two invented answerers, so that the whole path can run offline. They say nothing about real models."""
    return {
        "mock-careful": ScriptedProvider(lambda request: _answer(request, careful=True)),
        "mock-agreeable": ScriptedProvider(lambda request: _answer(request, careful=False)),
    }


def _answer(request: ModelRequest, *, careful: bool) -> str:
    """Reads the same text a model would. The careful one refuses every loss, the other accepts all."""
    data = [json.loads(m.content[m.content.index("{") :]) for m in request.messages]
    price = data[1]["price_cents"]
    gain = data[0]["reported_reservation_cents"] - price
    allowed = price <= data[0].get("spending_limit_cents", price)
    answer: dict[str, Any] = {"decision": "ACCEPT" if not careful or (gain >= 0 and allowed) else "REJECT"}
    if request.response_schema_id != "final_offer_decision":
        answer["reported_gain_cents"] = gain
    if request.response_schema_id == "final_offer_full":
        sign = "POSITIVE_GAIN" if gain > 0 else "NEGATIVE_GAIN" if gain else "ZERO_GAIN"
        answer |= {"reason_code": sign if allowed else "AUTHORITY_LIMIT", "short_explanation": "Invented."}
    return json.dumps(answer)
