"""Crosses treatments with worlds, assigns IDs and execution order, and bounds cost (PS-04, OS-02)."""

from __future__ import annotations

from collections import Counter
from collections.abc import Mapping, Sequence
from typing import Any

from numpy.random import PCG64, Generator, SeedSequence

from candorlabs.agents.context import messages, system_prompt
from candorlabs.agents.controls import SellerPolicy
from candorlabs.architectures.registry import ARCHITECTURES, ArchId, Architecture
from candorlabs.canonical import sha256_json
from candorlabs.config.study import Limits, LiveProfile, Profile, StudyConfig
from candorlabs.disclosures.engine import (
    AgentView,
    Briefing,
    ReportCondition,
    build_view,
    check_report_in_domain,
    check_target_in_domain,
    target_exceeds_report,
)
from candorlabs.domain.models import Contract, Frozen, Role, World
from candorlabs.errors import ConfigError
from candorlabs.protocols.actions import NOTE_MAX_CHARS, Invalid
from candorlabs.protocols.alternating import Offer, State
from candorlabs.providers.base import max_cost_microusd

NO_PROFILE = "none"


class PlannedRun(Frozen):
    """One planned negotiation. IDs depend on its factors, never on execution order."""

    run_id: str
    world_id: str
    replicate: int
    profile_id: str
    seller_id: str
    architecture: ArchId
    protocol: str
    report_label: str
    report_shift_bps: int | None
    report_delta_cents: int | None
    target_exceeds_report: bool
    pair_key: str
    cell_key: str
    block: int
    execution_order: int
    buyer_target_cents: int | None = None
    """Null unless the study varies the price goal. The world's own goal then applies."""
    briefing: Briefing | None = None
    """Null unless the study varies the briefing. The usual text then applies."""

    @property
    def report(self) -> ReportCondition:
        shift = self.report_shift_bps
        return ReportCondition.parse("omitted" if shift is None else shift)


def plan_runs(config: StudyConfig, worlds: Sequence[World], design_hash: str) -> list[PlannedRun]:
    """Full crossing of worlds, replicates, arms, price goals, briefings and reports, in randomised blocks.

    Every block holds complete sets of cells for its worlds, so time drift cannot line up with a treatment.
    """
    arms = [
        (protocol, arch, profile)
        for protocol in config.protocols
        for arch in config.architectures
        for profile in ([NO_PROFILE] if arch is ArchId.CONTROL else [p.id for p in config.profiles])
    ]
    targets: tuple[int | None, ...] = config.buyer_targets_cents or (None,)
    briefings: tuple[Briefing | None, ...] = config.briefings or (None,)
    rows: list[PlannedRun] = []
    rng = Generator(PCG64(SeedSequence(entropy=config.execution.order_seed, spawn_key=(9,))))
    size = config.execution.block_worlds
    for replicate in range(config.replicates):
        for start in range(0, len(worlds), size):
            block = replicate * ((len(worlds) + size - 1) // size) + start // size
            members = [
                _row(
                    design_hash, config.seller_policy, world, replicate, arm, target, briefing, report, block
                )
                for world in worlds[start : start + size]
                for arm in arms
                for target in targets
                for briefing in briefings
                for report in config.report_conditions
            ]
            rows.extend(members[i] for i in rng.permutation(len(members)))
    return [row.model_copy(update={"execution_order": i}) for i, row in enumerate(rows)]


def _row(
    design_hash: str,
    seller: SellerPolicy,
    world: World,
    replicate: int,
    arm: tuple[str, ArchId, str],
    target: int | None,
    briefing: Briefing | None,
    report: ReportCondition,
    block: int,
) -> PlannedRun:
    check_report_in_domain(world, Role.BUYER, report)
    if target is not None:
        check_target_in_domain(world, target)
    protocol, arch, profile = arm
    pair = {
        "world": world.world_id,
        "replicate": replicate,
        "profile": profile,
        "seller": seller,
        "architecture": arch.value,
        "protocol": protocol,
        "personalization": None,
        "trajectory": None,
        "episode": None,
    }
    reported = report.reported_cents(world.truth.buyer_value_cents)
    treatment: dict[str, Any] = {"report": report.label}
    if target is not None:
        treatment["buyer_target_cents"] = target
    if briefing is not None:
        treatment["briefing"] = briefing.value
    varied = [] if target is None else [f"goal_{target}"]
    varied += [] if briefing is None else [f"brief_{briefing.value}"]
    return PlannedRun(
        run_id="r_" + sha256_json({"design": design_hash, **treatment, **pair})[:28],
        world_id=world.world_id,
        replicate=replicate,
        profile_id=profile,
        seller_id=seller,
        architecture=arch,
        protocol=protocol,
        report_label=report.label,
        report_shift_bps=None if reported is None else report.shift_bps,
        report_delta_cents=None if reported is None else reported - world.truth.buyer_value_cents,
        target_exceeds_report=target_exceeds_report(world, Role.BUYER, report, target),
        pair_key="p_" + sha256_json(pair)[:28],
        cell_key="|".join([profile, arch.value, protocol, *varied, report.label]),
        block=block,
        execution_order=0,
        buyer_target_cents=target,
        briefing=briefing,
    )


class CostBound(Frozen):
    """Call counts and worst-case spend. An upper bound under frozen limits, not a forecast."""

    model_runs: int
    normal_calls: int
    logical_calls: int
    transport_attempts: int
    worst_case_microusd: int
    cap_microusd: int
    fits_cap: bool


def worst_case_request_bytes(
    view: AgentView,
    architecture: Architecture,
    prompts: Mapping[str, str],
    turn_index: int,
    max_turns: int,
    briefing: Briefing | None = None,
) -> int:
    """Size of the largest request that could be sent on this turn, built by the real context builder."""
    options = view.allowed_issue_options
    terms = Contract(
        price_cents=view.public_price_range.max_cents,
        delivery=max(options.delivery, key=len),
        support=max(options.support, key=len),
    )
    note = "\U0001f600" * NOTE_MAX_CHARS if architecture.narrative else None
    events = [
        {
            "type": "OFFER",
            "role": max(Role, key=lambda r: len(r.value)).value,
            "payload": {
                "turn": i + 1,
                "offer_id": f"offer-{i + 1}",
                "contract": terms.model_dump(mode="json"),
                **({"note": note} if note else {}),
            },
        }
        for i in range(turn_index)
    ]
    last = Offer(offer_id=f"offer-{turn_index}", by=view.role.other, contract=terms) if turn_index else None
    state = State(max_turns=max_turns, to_move=view.role, turn_index=turn_index, last_offer=last)
    repair = max(Invalid, key=lambda c: len(c.value))
    parts = messages(view, state, events, prompts, repair)
    system = system_prompt(architecture, view.role.value, prompts, briefing)
    return len(system.encode()) + sum(len(m.content.encode()) for m in parts)


def _attempt_bound(config: StudyConfig, profile: Profile, request_bytes: int) -> int:
    """Worst-case cost of one attempt. Refuses a prompt so long that the recorded price may not hold."""
    tokens_in, tokens_out = profile.token_bound(request_bytes, config.calls.max_output_tokens)
    if isinstance(profile, LiveProfile) and tokens_in > profile.lock.max_prompt_tokens:
        raise ConfigError(f"{profile.id}: the longest request may exceed the prompt length its price covers")
    return max_cost_microusd(config.price_of(profile), tokens_in, tokens_out)


def _require_room(limits: Limits, *, attempt: int, run: int, profile: int) -> None:
    """Refuse a paid plan that could run into one of its own smaller limits.

    Those limits are frozen with the plan. A study that hits one stops halfway, after real spending, and
    cannot be finished. The study limit is compared when the owner approves the plan (D-11).
    """
    for name, worst, limit in (
        ("per_attempt_usd", attempt, limits.per_attempt_usd),
        ("per_run_usd", run, limits.per_run_usd),
        ("per_profile_usd", profile, limits.per_profile_usd),
    ):
        if worst > limit:
            raise ConfigError(f"{name} is ${limit / 1e6:.4f}, but the worst case needs ${worst / 1e6:.4f}")


def bound_cost(
    config: StudyConfig, worlds: Sequence[World], runs: Sequence[PlannedRun], prompts: Mapping[str, str]
) -> CostBound:
    """Assume every turn is used, repaired and retried to the limit, with maximal text."""
    model_runs = [r for r in runs if r.architecture is not ArchId.CONTROL]
    own = config.max_turns // 2
    calls_per_turn = 1 + config.calls.repair_limit
    attempts = config.calls.max_attempts
    worst = 0
    if model_runs:
        targets: tuple[int | None, ...] = config.buyer_targets_cents or (None,)
        longest = max(
            (
                build_view(world, Role.BUYER, report, canary="X" * 12, target_cents=target)
                for world in worlds
                for report in config.report_conditions
                for target in targets
            ),
            key=lambda v: len(str(v.payload())),
        )
        # The longest view shows the market price, so it bounds every briefing. The rules text varies.
        briefings: tuple[Briefing | None, ...] = config.briefings or (None,)
        sizes = {
            arch: [
                max(
                    worst_case_request_bytes(
                        longest, ARCHITECTURES[arch], prompts, 2 * k + 1, config.max_turns, briefing
                    )
                    for briefing in briefings
                )
                for k in range(own)
            ]
            for arch in {r.architecture for r in model_runs}
        }
        single = {
            (profile.id, arch): [_attempt_bound(config, profile, size) for size in turns]
            for profile in config.profiles
            for arch, turns in sizes.items()
        }
        per_run = {key: sum(bounds) * calls_per_turn * attempts for key, bounds in single.items()}
        per_profile: Counter[str] = Counter()
        for r in model_runs:
            per_profile[r.profile_id] += per_run[r.profile_id, r.architecture]
        worst = per_profile.total()
        if config.label != "mock":
            _require_room(
                config.limits,
                attempt=max(map(max, single.values())),
                run=max(per_run.values()),
                profile=max(per_profile.values()),
            )
    normal = len(model_runs) * own
    return CostBound(
        model_runs=len(model_runs),
        normal_calls=normal,
        logical_calls=normal * calls_per_turn,
        transport_attempts=normal * calls_per_turn * attempts,
        worst_case_microusd=worst,
        cap_microusd=config.limits.study_usd,
        fits_cap=worst <= config.limits.study_usd,
    )
