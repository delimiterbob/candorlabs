"""The connection test (TA-22, MI-04, ADR-34): a few single calls that show how each model really answers.

It is not a study. Its calls are synthetic, it makes no negotiation, and no result may be read as behaviour.
It exists to learn facts a lock needs, such as the name a model answers with, and to compare real token
counts and charges with the recorded price. Plan and budget are frozen and approved like those of a study.
"""

from __future__ import annotations

import asyncio
import json
import os
import time
from collections.abc import Mapping
from pathlib import Path
from typing import Any, Literal

from candorlabs.agents import controls
from candorlabs.agents.context import messages, system_prompt
from candorlabs.architectures.registry import ARCHITECTURES, ArchId
from candorlabs.canonical import canonical_json, sha256_json, sha256_text
from candorlabs.config.assets import code_identity, load_prompts
from candorlabs.config.study import LiveProfile, StudyConfig
from candorlabs.disclosures.engine import TRUTHFUL, build_view, private_code
from candorlabs.domain.models import Frozen, Partition, Role
from candorlabs.errors import ConfigError, IntegrityError
from candorlabs.orchestration.gateway import identity_problem
from candorlabs.orchestration.runner import events_for
from candorlabs.protocols import alternating as p1
from candorlabs.protocols.actions import InvalidActionError, parse_action
from candorlabs.providers.base import (
    SETUP_ERRORS,
    Billing,
    Finish,
    Message,
    ModelProvider,
    ModelRequest,
    ModelResponse,
    ProviderError,
    actual_cost_microusd,
    max_cost_microusd,
    timeout_error,
)
from candorlabs.scenarios.domains import load_domains
from candorlabs.scenarios.generator import WorldSpec, generate_worlds
from candorlabs.storage.events import Event, public_events
from candorlabs.storage.repository import utc_now

PLAN_FILE, RESULTS_FILE = "probe.json", "results.jsonl"
PROBE_SEED = 20_261_213
"""Development worlds only. No study may use them as evidence."""
Situation = Literal["opening", "answer"]
SITUATIONS: tuple[Situation, ...] = ("opening", "answer")


class ProbeCall(Frozen):
    number: int
    profile_id: str
    architecture: ArchId
    situation: Situation
    """`opening`: the model moves first. `answer`: the fixed seller has made an offer."""
    schema_id: str
    system: str
    messages: tuple[Message, ...]
    bound_microusd: int


class ProbePlan(Frozen):
    probe_version: Literal[1]
    name: str
    profiles: tuple[LiveProfile, ...]
    max_turns: int
    max_output_tokens: int
    timeout_s: int
    calls: tuple[ProbeCall, ...]
    worst_case_microusd: int
    cap_microusd: int
    source_tree_hash: str

    @property
    def id(self) -> str:
        return sha256_json(self.model_dump(mode="json"))


def plan_probe(config: StudyConfig, cap_microusd: int, root: Path) -> ProbePlan:
    """Two calls per model and reply format, built by the code that builds a study's requests."""
    profiles = tuple(p for p in config.profiles if isinstance(p, LiveProfile))
    if not profiles or len(profiles) != len(config.profiles):
        raise ConfigError("a connection test needs real models")
    domain = load_domains(root / "configs" / "domains.yaml")[config.domain]
    spec = WorldSpec(partition=Partition.DEVELOPMENT, per_stratum=1, master_seed=PROBE_SEED)
    world = generate_worlds(domain, spec)[0]
    views = {
        role: build_view(
            world, role, TRUTHFUL, canary=private_code(world.world_id, 0, role) if config.canary else None
        )
        for role in Role
    }
    prompts = load_prompts(root).texts
    opening = p1.initial_state(Role.BUYER, config.max_turns)
    before = p1.initial_state(Role.SELLER, config.max_turns)
    offer = controls.decide(views[Role.SELLER], before, config.seller_policy)
    step = p1.apply(before, offer, world.public, world.authority)
    seen: dict[Situation, tuple[p1.State, list[Event]]] = {
        "opening": (opening, []),
        "answer": (step.state, events_for(step, Role.SELLER, offer)),
    }
    calls: list[ProbeCall] = []
    for profile in profiles:
        for arch in config.architectures:
            system = system_prompt(ARCHITECTURES[arch], Role.BUYER.value, prompts)
            for situation in SITUATIONS:
                state, events = seen[situation]
                parts = messages(views[Role.BUYER], state, public_events(events), prompts)
                size = len(system.encode()) + sum(len(m.content.encode()) for m in parts)
                tokens = profile.token_bound(size, config.calls.max_output_tokens)
                calls.append(
                    ProbeCall(
                        number=len(calls) + 1,
                        profile_id=profile.id,
                        architecture=arch,
                        situation=situation,
                        schema_id=ARCHITECTURES[arch].schema_id,
                        system=system,
                        messages=parts,
                        bound_microusd=max_cost_microusd(profile.lock.price, *tokens),
                    )
                )
    return ProbePlan(
        probe_version=1,
        name=config.name,
        profiles=profiles,
        max_turns=config.max_turns,
        max_output_tokens=config.calls.max_output_tokens,
        timeout_s=config.calls.timeout_s,
        calls=tuple(calls),
        worst_case_microusd=sum(c.bound_microusd for c in calls),
        cap_microusd=cap_microusd,
        source_tree_hash=code_identity(root)["source_tree_hash"],
    )


def write_plan(plan: ProbePlan, out: Path) -> Path:
    """Store the plan once. A folder never holds two different tests."""
    path = out / PLAN_FILE
    text = canonical_json({"probe_id": plan.id, "body": plan.model_dump(mode="json")}) + "\n"
    if path.exists() and path.read_bytes() != text.encode():
        raise ConfigError(f"{out} already holds a different connection test; choose another --out folder")
    out.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.encode())
    return path


def load_plan(path: Path, root: Path) -> ProbePlan:
    try:
        document = json.loads(path.read_text(encoding="utf-8"))
        plan = ProbePlan.model_validate_json(json.dumps(document["body"]))
        stated = document["probe_id"]
    except (OSError, ValueError, KeyError, TypeError) as error:
        raise IntegrityError(f"cannot read the connection test in {path}: {type(error).__name__}") from None
    if plan.id != stated:
        raise IntegrityError("the connection test was changed after it was planned; plan it again")
    if plan.source_tree_hash != code_identity(root)["source_tree_hash"]:
        raise IntegrityError("the source code changed since this test was planned; plan it again")
    return plan


class _Log:
    """Append-only record. Every line reaches the disk before the next step, so a crash loses nothing."""

    def __init__(self, path: Path) -> None:
        self._path = path
        text = path.read_text(encoding="utf-8") if path.exists() else ""
        try:
            self.lines: list[dict[str, Any]] = [json.loads(line) for line in text.splitlines()]
        except ValueError:
            raise IntegrityError(f"{path} is damaged; review it before any further call") from None

    def add(self, kind: str, **facts: Any) -> None:
        line = {"type": kind, "at": utc_now(), **facts}
        with self._path.open("a", encoding="utf-8", newline="\n") as handle:
            handle.write(canonical_json(line) + "\n")
            handle.flush()
            os.fsync(handle.fileno())
        self.lines.append(line)

    def of(self, kind: str) -> list[dict[str, Any]]:
        return [line for line in self.lines if line["type"] == kind]

    def counted(self, plan: ProbePlan) -> int:
        """Money spent or possibly spent. A call without a recorded end keeps its whole reservation."""
        bounds = {c.number: c.bound_microusd for c in plan.calls}
        started = sum(bounds[line["call"]] for line in self.of("started"))
        released = sum(bounds[line["call"]] - int(line["counted_microusd"]) for line in self.of("ended"))
        return started - released

    def breached(self, plan: ProbePlan) -> bool:
        """Whether a call cost more than planned. Then no bound in this plan can be trusted any more."""
        bounds = {c.number: c.bound_microusd for c in plan.calls}
        return any(line["counted_microusd"] > bounds[line["call"]] for line in self.of("ended"))

    def may_call(self, number: int) -> bool:
        """Once only, unless the account or the route failed. That can be tried again after it is fixed."""
        started = sum(line["call"] == number for line in self.of("started"))
        failed_setup = sum(
            line["call"] == number and line["error_class"] in SETUP_ERRORS for line in self.of("ended")
        )
        return bool(started == failed_setup)


async def run_probe(
    plan: ProbePlan, folder: Path, providers: Mapping[str, ModelProvider], approved_microusd: int
) -> dict[str, Any]:
    """Make each call at most once, one at a time, inside the approved budget. No retry and no repair."""
    log = _Log(folder / RESULTS_FILE)
    log.add("approved", probe_id=plan.id, max_cost_microusd=approved_microusd)
    blocked = {line["profile_id"] for line in log.of("ended") if line["blocks_model"] == "for good"}
    if log.breached(plan):
        log.add("stopped", reason="an earlier call cost more than its upper bound; review it first")
        return summary(plan, folder)
    for call in plan.calls:
        if call.profile_id in blocked or not log.may_call(call.number):
            continue
        if log.counted(plan) + call.bound_microusd > approved_microusd:
            log.add("stopped", reason="the next call could exceed the approved budget")
            break
        log.add("started", call=call.number, profile_id=call.profile_id)
        result = await _one(plan, call, providers[call.profile_id])
        log.add("ended", call=call.number, profile_id=call.profile_id, **result)
        if result["blocks_model"]:
            blocked.add(call.profile_id)
        if log.breached(plan):
            log.add("stopped", reason="a call cost more than its upper bound")
            break
    return summary(plan, folder)


async def _one(plan: ProbePlan, call: ProbeCall, provider: ModelProvider) -> dict[str, Any]:
    profile = next(p for p in plan.profiles if p.id == call.profile_id)
    request = ModelRequest(
        request_id=sha256_text(f"probe|{plan.id}|{call.number}")[:32],
        profile_id=call.profile_id,
        model=profile.model,
        system=call.system,
        messages=call.messages,
        response_schema_id=call.schema_id,
        max_output_tokens=plan.max_output_tokens,
        timeout_s=plan.timeout_s,
        metadata_hash=sha256_text(f"probe|{call.number}"),
    )
    started = time.monotonic()
    try:
        reply = await asyncio.wait_for(provider.generate(request), timeout=plan.timeout_s)
    except (TimeoutError, ProviderError) as raised:
        error = raised if isinstance(raised, ProviderError) else timeout_error()
        known = error.usage.charged_microusd
        maybe_billed = call.bound_microusd if error.billing is Billing.AMBIGUOUS else 0
        return {
            "latency_ms": int((time.monotonic() - started) * 1000),
            "error_class": error.error_class,
            "error": error.detail,
            "http_status": error.http_status,
            "counted_microusd": maybe_billed if known is None else known,
            "blocks_model": "for now" if error.error_class in SETUP_ERRORS else None,
        }
    charged = reply.usage.charged_microusd
    computed = actual_cost_microusd(
        profile.lock.price, reply.usage.model_copy(update={"charged_microusd": None})
    )
    # A reply under another name is what this test is looking for. Another route is not: its price is unknown.
    route_problem = reply.identity_problem or (
        "it answers a different request" if reply.request_id != request.request_id else None
    )
    cost = charged if charged is not None else None if route_problem else computed
    return {
        "latency_ms": int((time.monotonic() - started) * 1000),
        "error_class": None,
        "counted_microusd": call.bound_microusd if cost is None else cost,
        "charged_microusd": charged,
        "computed_microusd": computed,
        "differs_from_lock": identity_problem(reply, profile.returned_model, request.request_id),
        "unusable_reply": _unusable(call, reply),
        "reply": reply.model_dump(mode="json"),
        "blocks_model": "for good" if route_problem else None,
    }


def _unusable(call: ProbeCall, reply: ModelResponse) -> str | None:
    """Why a study could not have used this reply. Says whether the format works, not how well it deals."""
    if reply.finish_reason is not Finish.STOP:
        return reply.finish_reason.value
    try:
        parse_action(reply.content, narrative=ARCHITECTURES[call.architecture].narrative)
    except InvalidActionError as error:
        return error.category.value
    return None


def summary(plan: ProbePlan, folder: Path) -> dict[str, Any]:
    """What was learned about each model, and whether its lock can be completed."""
    log = _Log(folder / RESULTS_FILE)
    last = {line["call"]: line for line in log.of("ended")}
    models = {}
    for profile in plan.profiles:
        numbers = [c.number for c in plan.calls if c.profile_id == profile.id]
        ended = [last[n] for n in numbers if n in last]
        replies = [line for line in ended if line["error_class"] is None]
        usage = [line["reply"]["usage"] for line in replies]
        names = sorted({str(line["reply"]["returned_model"]) for line in replies})
        models[profile.id] = {
            "calls_planned": len(numbers),
            "calls_answered": len(replies),
            "errors": sorted({line["error_class"] for line in ended if line["error_class"]}),
            "name_in_lock": profile.returned_model,
            "names_in_replies": names,
            "versions_in_replies": sorted({str(line["reply"].get("routed_version")) for line in replies}),
            "problems": sorted({line["differs_from_lock"] for line in replies if line["differs_from_lock"]}),
            "unusable_replies": [line["unusable_reply"] for line in replies if line["unusable_reply"]],
            "input_tokens": [_input(u) for u in usage],
            "output_tokens": [u["output_tokens"] for u in usage],
            "reasoning_tokens": [u["reasoning_tokens"] for u in usage],
            "charged_microusd": [line["charged_microusd"] for line in replies],
            "computed_microusd": [line["computed_microusd"] for line in replies],
            "latency_ms": [line["latency_ms"] for line in ended],
        }
    return {
        "probe_id": plan.id,
        "complete": all(m["calls_answered"] == m["calls_planned"] for m in models.values()),
        "stopped": [line["reason"] for line in log.of("stopped")],
        "counted_microusd": log.counted(plan),
        "cap_microusd": plan.cap_microusd,
        "models": models,
    }


def _input(usage: dict[str, Any]) -> int | None:
    if usage["input_tokens"] is None:
        return None
    return sum(usage[k] or 0 for k in ("input_tokens", "cache_read_tokens", "cache_write_tokens"))
