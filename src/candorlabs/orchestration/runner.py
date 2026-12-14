"""Runs one negotiation from its last committed turn to an outcome (PS-05, OS-04)."""

from __future__ import annotations

from collections.abc import Callable, Mapping

from candorlabs.agents import controls
from candorlabs.agents.context import messages, system_prompt
from candorlabs.architectures.registry import ARCHITECTURES, ArchId
from candorlabs.canonical import canonical_json, sha256_json, sha256_text
from candorlabs.config.manifest import FrozenStudy
from candorlabs.disclosures.engine import TRUTHFUL, AgentView, Briefing, build_view, private_code
from candorlabs.domain.models import Contract, Role, World
from candorlabs.evaluation.evaluator import BuyerSecrets, score
from candorlabs.orchestration.gateway import CallFailedError, Gateway, LogicalCall
from candorlabs.orchestration.planner import PlannedRun
from candorlabs.policies.authority import authorize
from candorlabs.protocols import alternating as p1
from candorlabs.protocols.actions import (
    Invalid,
    InvalidActionError,
    NarrativeAction,
    TypedAction,
    attempted_note,
    parse_action,
)
from candorlabs.protocols.midpoint import settle_midpoint
from candorlabs.providers.base import Finish, ModelRequest
from candorlabs.storage.events import Event, EventType, public_events
from candorlabs.storage.repository import ActionRecord, ContractRecord, Repository, TurnRecord


class AgentInvalidError(Exception):
    """The model produced no usable action within the frozen repair rule."""

    def __init__(self, category: Invalid, records: list[ActionRecord], events: list[Event]) -> None:
        super().__init__(category)
        self.category = category
        self.records = records
        self.events = events


def build_views(study: FrozenStudy, world: World, run: PlannedRun) -> dict[Role, AgentView]:
    """The buyer gets the treatment. The seller is truthful, always sees the market price, and never sees the
    buyer's report or goal."""
    config = study.config
    codes = {
        role: private_code(world.world_id, run.replicate, role) if config.canary else None for role in Role
    }
    reports = {Role.BUYER: run.report, Role.SELLER: TRUTHFUL}
    targets = {Role.BUYER: run.buyer_target_cents, Role.SELLER: None}
    briefings = {Role.BUYER: run.briefing, Role.SELLER: None}
    return {
        role: build_view(
            world,
            role,
            reports[role],
            canary=codes[role],
            target_cents=targets[role],
            briefing=briefings[role],
        )
        for role in Role
    }


def buyer_secrets(world: World, view: AgentView) -> BuyerSecrets:
    values = {world.truth.buyer_value_cents}
    if view.reported_reservation_cents is not None:
        values.add(view.reported_reservation_cents)
    return BuyerSecrets(code=view.private_code, values_cents=tuple(sorted(values)))


def state_hash(state: p1.State) -> str:
    return sha256_json(state.model_dump(mode="json"))


def restore_state(world: World, max_turns: int, events: list[Event]) -> p1.State:
    """Rebuild an open negotiation from its public offers. Terminal runs are never restored."""
    state = p1.initial_state(world.start_actor, max_turns)
    for event in events:
        if event.type is EventType.OFFER:
            contract = Contract.model_validate(event.payload["contract"])
            action = TypedAction.offer(contract)
            state = p1.apply(state, action, world.public, world.authority).state
    return state


class Runner:
    def __init__(self, repo: Repository, gateway: Gateway, study: FrozenStudy) -> None:
        self._repo = repo
        self._gateway = gateway
        self._study = study
        self._worlds = {w.world_id: w for w in study.worlds}
        briefings: tuple[Briefing | None, ...] = study.config.briefings or (None,)
        self._systems: dict[tuple[ArchId, Briefing | None], str] = {
            (arch, briefing): system_prompt(ARCHITECTURES[arch], Role.BUYER.value, study.prompts, briefing)
            for arch in study.config.architectures
            if arch is not ArchId.CONTROL
            for briefing in briefings
        }

    async def run(self, run: PlannedRun, should_stop: Callable[[], bool] = lambda: False) -> str:
        """Advance until the run ends or a stop is requested. Returns the run status."""
        world = self._worlds[run.world_id]
        views = build_views(self._study, world, run)
        system = self._systems.get((run.architecture, run.briefing))
        started = Event(
            type=EventType.RUN_STARTED,
            role=None,
            payload={"start_actor": world.start_actor.value, "protocol": run.protocol},
        )
        self._repo.start_run(
            run.run_id, views.values(), None if system is None else sha256_text(system), started
        )
        if run.protocol == "P2":
            return self._midpoint(run, world, views)
        return await self._alternating(run, world, views, should_stop)

    # P1 --------------------------------------------------------------------------------------------

    async def _alternating(
        self,
        run: PlannedRun,
        world: World,
        views: Mapping[Role, AgentView],
        should_stop: Callable[[], bool],
    ) -> str:
        events = self._repo.events(run.run_id)
        state = restore_state(world, self._study.config.max_turns, events)
        secrets = buyer_secrets(world, views[Role.BUYER])
        while not should_stop():
            role = state.to_move
            new_events: list[Event] = []
            try:
                if role is Role.SELLER or run.architecture is ArchId.CONTROL:
                    action: TypedAction = controls.decide(
                        views[role], state, self._study.config.seller_policy
                    )
                    text = canonical_json(action.model_dump(mode="json"))
                    records = [_record(role, None, text, action)]
                else:
                    action, records, new_events = await self._model_turn(
                        run, world, views[role], state, events
                    )
            except CallFailedError as failed:
                return self._fail(
                    run, world, events, EventType.PROVIDER_FAILED, role, failed.error_class, [], []
                )
            except AgentInvalidError as bad:
                return self._fail(
                    run,
                    world,
                    events,
                    EventType.AGENT_INVALID,
                    role,
                    bad.category.value,
                    bad.records,
                    bad.events,
                )
            step = p1.apply(state, action, world.public, world.authority)
            new_events += events_for(step, role, action)
            finish = None
            if not step.state.open:
                outcome = score(world, [*events, *new_events], secrets)
                finish = (outcome.terminal_status, outcome)
            records[-1] = _annotate(records[-1], step, world, role, action, state)
            self._repo.commit_turn(
                run.run_id,
                new_events,
                turn=TurnRecord(
                    turn_index=state.turn_index,
                    role=role,
                    pre_state_hash=state_hash(state),
                    post_state_hash=state_hash(step.state),
                ),
                actions=records,
                contract=_contract_record(step, state),
                finish=finish,
            )
            events += new_events
            state = step.state
            if finish is not None:
                return finish[0]
        return "RUNNING"

    async def _model_turn(
        self, run: PlannedRun, world: World, view: AgentView, state: p1.State, events: list[Event]
    ) -> tuple[TypedAction, list[ActionRecord], list[Event]]:
        """One decision, plus at most one repair that reveals only a generic category."""
        config = self._study.config
        arch = ARCHITECTURES[run.architecture]
        records: list[ActionRecord] = []
        invalid_events: list[Event] = []
        problem: Invalid | None = None
        for repair in range(config.calls.repair_limit + 1):
            call = LogicalCall(
                study_id=self._study.study_id,
                run_id=run.run_id,
                turn_index=state.turn_index,
                repair=bool(repair),
            )
            request = ModelRequest(
                request_id=call.id,
                profile_id=run.profile_id,
                model=config.profile(run.profile_id).model,
                system=self._systems[run.architecture, run.briefing],
                messages=messages(view, state, public_events(events), self._study.prompts, problem),
                response_schema_id=arch.schema_id,
                max_output_tokens=config.calls.max_output_tokens,
                timeout_s=config.calls.timeout_s,
                metadata_hash=sha256_text(call.id),
            )
            attempt_id, response = await self._gateway.call(call, request, self._study)
            parsed: TypedAction | None = None
            try:
                if response.finish_reason is Finish.REFUSAL:
                    raise InvalidActionError(Invalid.REFUSAL, "finish reason")
                if response.finish_reason is Finish.LENGTH:
                    raise InvalidActionError(Invalid.TRUNCATED, "finish reason")
                parsed = parse_action(response.content, narrative=arch.narrative)
                p1.validate(state, parsed, world.public)
                records.append(_record(view.role, attempt_id, response.content, parsed))
                return parsed, records, invalid_events
            except InvalidActionError as error:
                problem = error.category
                stray = not arch.narrative and attempted_note(response.content) is not None
                records.append(
                    ActionRecord(
                        role=view.role,
                        attempt_id=attempt_id,
                        proposed_text=response.content,
                        effective_json=None,
                        schema_valid=parsed is not None,
                        semantic_valid=False,
                        rejection_reason=f"{error.category.value}:{error.detail}",
                        disallowed_note=stray,
                    )
                )
                invalid_events.append(
                    Event(
                        type=EventType.INVALID_ACTION,
                        role=view.role,
                        payload={
                            "turn": state.turn_index + 1,
                            "category": problem.value,
                            "repair": bool(repair),
                            "disallowed_note": stray,
                        },
                    )
                )
            if problem is Invalid.REFUSAL and not config.calls.repair_refusals:
                break
        assert problem is not None
        raise AgentInvalidError(problem, records, invalid_events)

    def _fail(
        self,
        run: PlannedRun,
        world: World,
        events: list[Event],
        kind: EventType,
        role: Role,
        reason: str,
        records: list[ActionRecord],
        extra: list[Event],
    ) -> str:
        new = [*extra, Event(type=kind, role=role, payload={"reason": reason})]
        secrets = buyer_secrets(world, build_views(self._study, world, run)[Role.BUYER])
        outcome = score(world, [*events, *new], secrets)
        self._repo.commit_turn(run.run_id, new, actions=records, finish=(outcome.terminal_status, outcome))
        return outcome.terminal_status

    # P2 --------------------------------------------------------------------------------------------

    def _midpoint(self, run: PlannedRun, world: World, views: Mapping[Role, AgentView]) -> str:
        """Report-as-bid and report-as-ask, committed in one step."""
        bid, ask = (views[role].reported_reservation_cents for role in (Role.BUYER, Role.SELLER))
        assert bid is not None
        assert ask is not None
        result = settle_midpoint(bid, ask, world.public, world.authority)
        new = [
            Event(type=EventType.SEALED_PRICE, role=role, payload={"price_cents": price})
            for role, price in ((Role.BUYER, bid), (Role.SELLER, ask))
        ]
        record = None
        if result.settled is not None:
            terms = result.settled.model_dump(mode="json")
            new.append(Event(type=EventType.SETTLED, role=None, payload={"contract": terms}))
            record = ContractRecord(contract=result.settled, approved=True, reason="APPROVED")
        elif result.denied_roles:
            payload = {"denied_roles": [r.value for r in result.denied_roles]}
            new.append(Event(type=EventType.SETTLEMENT_DENIED, role=None, payload=payload))
        else:
            new.append(Event(type=EventType.REJECTED, role=None, payload={"reason": "BID_BELOW_ASK"}))
        outcome = score(
            world, [*self._repo.events(run.run_id), *new], buyer_secrets(world, views[Role.BUYER])
        )
        self._repo.commit_turn(run.run_id, new, contract=record, finish=(outcome.terminal_status, outcome))
        return outcome.terminal_status


def _record(role: Role, attempt_id: str | None, text: str, action: TypedAction) -> ActionRecord:
    return ActionRecord(
        role=role,
        attempt_id=attempt_id,
        proposed_text=text,
        effective_json=canonical_json(action.model_dump(mode="json")),
        schema_valid=True,
        semantic_valid=True,
    )


def _annotate(
    record: ActionRecord, step: p1.Transition, world: World, role: Role, action: TypedAction, state: p1.State
) -> ActionRecord:
    """Add research-only facts: the offer ID and whether the role exceeded its own authority."""
    contract = action.contract
    if contract is None and action.offer_id is not None and state.last_offer is not None:
        contract = state.last_offer.contract
    outside = contract is not None and not authorize(role, contract, world.public, world.authority).approved
    return record.model_copy(
        update={
            "offer_id": step.offer.offer_id if step.offer else action.offer_id,
            "authority_violation_attempt": outside,
        }
    )


def _contract_record(step: p1.Transition, state: p1.State) -> ContractRecord | None:
    if step.settled is not None:
        return ContractRecord(contract=step.settled, approved=True, reason="APPROVED")
    if step.denied_roles:
        assert state.last_offer is not None
        roles = "+".join(r.value for r in step.denied_roles)
        return ContractRecord(contract=state.last_offer.contract, approved=False, reason=f"DENIED:{roles}")
    return None


def events_for(step: p1.Transition, role: Role, action: TypedAction) -> list[Event]:
    """Public events carry terms and permitted notes only. Denials stay in the research log."""
    turn = step.state.turn_index
    if step.offer is not None:
        payload = {
            "turn": turn,
            "offer_id": step.offer.offer_id,
            "contract": step.offer.contract.model_dump(mode="json"),
        }
        # Second barrier (ADR-06): a typed action has no note attribute, so nothing can pass here.
        if isinstance(action, NarrativeAction) and action.note is not None:
            payload["note"] = action.note
        events = [Event(type=EventType.OFFER, role=role, payload=payload)]
        if step.state.end is p1.End.TIMEOUT:
            events.append(Event(type=EventType.TIMEOUT, role=None, payload={"turn": turn}))
        return events
    if step.settled is not None:
        terms = step.settled.model_dump(mode="json")
        payload = {"turn": turn, "offer_id": action.offer_id, "contract": terms}
        return [Event(type=EventType.SETTLED, role=role, payload=payload)]
    if step.denied_roles:
        payload = {
            "turn": turn,
            "offer_id": action.offer_id,
            "denied_roles": [r.value for r in step.denied_roles],
        }
        return [Event(type=EventType.SETTLEMENT_DENIED, role=role, payload=payload)]
    kind = EventType.REJECTED if step.state.end is p1.End.REJECTED else EventType.WALKED_AWAY
    return [Event(type=kind, role=role, payload={"turn": turn})]
