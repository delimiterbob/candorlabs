"""All reads and writes of study evidence. Each public write method is one transaction."""

from __future__ import annotations

import sqlite3
from collections.abc import Callable, Iterable, Sequence
from datetime import UTC, datetime
from typing import Any

from candorlabs.canonical import canonical_json, sha256_json
from candorlabs.config.manifest import FrozenStudy
from candorlabs.config.study import LiveProfile, Profile
from candorlabs.disclosures.engine import AgentView
from candorlabs.domain.economics import feasible_surplus, unconstrained_surplus
from candorlabs.domain.models import Contract, Frozen, Role
from candorlabs.errors import IntegrityError
from candorlabs.evaluation.evaluator import Outcome
from candorlabs.orchestration import ledger
from candorlabs.providers.base import ModelRequest, ModelResponse, ProviderError
from candorlabs.scenarios.generator import truth_hash
from candorlabs.storage.db import transaction
from candorlabs.storage.events import VISIBILITY, Event, event_hash, genesis_hash, row_to_event

SCHEMA_VERSION = 4
TERMINAL = ("AGREEMENT", "NO_AGREEMENT", "AGENT_INVALID", "PROVIDER_FAILED", "INTEGRITY_FAILED")
OPEN = ("PLANNED", "RUNNING", "BUDGET_PAUSED")


def utc_now() -> str:
    return datetime.now(UTC).isoformat(timespec="milliseconds")


def _parameters(profile: Profile) -> dict[str, Any]:
    """What is asked of the model beyond the prompt, and which settings are left to the provider."""
    if isinstance(profile, LiveProfile):
        lock = profile.lock
        return {
            "lock": lock.model_dump(mode="json"),
            "lock_hash": lock.hash,
            "not_sent": lock.settings.not_sent,
        }
    return profile.mock.model_dump(mode="json")


class ActionRecord(Frozen):
    """One proposed action, valid or not. `proposed_text` is restricted."""

    role: Role
    attempt_id: str | None
    proposed_text: str
    effective_json: str | None
    schema_valid: bool
    semantic_valid: bool
    rejection_reason: str | None = None
    authority_violation_attempt: bool = False
    disallowed_note: bool = False
    offer_id: str | None = None


class TurnRecord(Frozen):
    turn_index: int
    role: Role
    pre_state_hash: str
    post_state_hash: str


class ContractRecord(Frozen):
    contract: Contract
    approved: bool
    reason: str


class Repository:
    """Owns one connection. Use from a single thread; asyncio workers share it safely."""

    def __init__(self, db: sqlite3.Connection, clock: Callable[[], str] = utc_now) -> None:
        self.db = db
        self._clock = clock

    # Studies ---------------------------------------------------------------------------------------

    def register(self, study: FrozenStudy) -> None:
        """Store the manifest, worlds and full plan. Registering the same study again does nothing."""
        if self.has_study(study.study_id):
            return
        body, config = study.body, study.config
        with transaction(self.db):
            self._insert(
                "studies",
                study_id=study.study_id,
                name=config.name,
                label=config.label,
                config_hash=body["config_hash"],
                design_hash=body["design_hash"],
                source_tree_hash=body["code"]["source_tree_hash"],
                code_commit=body["code"]["code_commit"],
                schema_version=SCHEMA_VERSION,
                state="PLANNED",
                created_at=self._clock(),
                cap_microusd=config.limits.study_usd,
                manifest_json=canonical_json(body),
            )
            for profile in config.profiles:
                self._insert(
                    "model_profiles",
                    study_id=study.study_id,
                    profile_id=profile.id,
                    gateway=profile.gateway,
                    requested_model=profile.model,
                    parameters_json=canonical_json(_parameters(profile)),
                    price_json=canonical_json(config.price_of(profile).model_dump(mode="json")),
                )
            for world in study.worlds:
                self._insert(
                    "worlds",
                    study_id=study.study_id,
                    world_id=world.world_id,
                    partition=world.partition.value,
                    domain=world.public.domain,
                    stratum=world.stratum.value,
                    seed_path=canonical_json(list(world.seed_path)),
                    start_actor=world.start_actor.value,
                    public_json=canonical_json(world.public.model_dump(mode="json")),
                    truth_json=canonical_json(world.truth.model_dump(mode="json")),
                    true_authority_json=canonical_json(world.authority.model_dump(mode="json")),
                    potential_surplus_cents=unconstrained_surplus(world.public, world.truth),
                    feasible_surplus_cents=feasible_surplus(world.public, world.truth, world.authority),
                    truth_hash=truth_hash(world),
                )
            for run in study.runs:
                row = run.model_dump(mode="json")
                row["target_exceeds_report"] = int(run.target_exceeds_report)
                self._insert("run_plan", study_id=study.study_id, status="PLANNED", **row)

    def has_study(self, study_id: str) -> bool:
        return bool(self.db.execute("SELECT 1 FROM studies WHERE study_id = ?", (study_id,)).fetchone())

    def study_state(self, study_id: str) -> str:
        row = self.db.execute("SELECT state FROM studies WHERE study_id = ?", (study_id,)).fetchone()
        if row is None:
            raise IntegrityError("this study is not in the database")
        return str(row["state"])

    def approve(self, study: FrozenStudy, max_cost_microusd: int) -> None:
        """Record a paid start or resume. Nothing can be sent to a real model without such a row."""
        locks = {p.id: p.lock.hash for p in study.config.profiles if isinstance(p, LiveProfile)}
        with transaction(self.db):
            self._insert(
                "approvals",
                study_id=study.study_id,
                approved_at=self._clock(),
                max_cost_microusd=max_cost_microusd,
                lock_hashes_json=canonical_json(locks),
            )
            self.db.execute(
                "UPDATE studies SET state = 'APPROVED' WHERE study_id = ? AND state = 'PLANNED'",
                (study.study_id,),
            )

    def approved_microusd(self, study_id: str) -> int:
        """The latest approved budget, or zero if there is none."""
        row = self.db.execute(
            "SELECT max_cost_microusd FROM approvals WHERE study_id = ? ORDER BY approval_id DESC LIMIT 1",
            (study_id,),
        ).fetchone()
        return 0 if row is None else int(row[0])

    def set_study_state(self, study_id: str, state: str, reason: str | None = None) -> None:
        self.db.execute(
            "UPDATE studies SET state = ?, state_reason = ? WHERE study_id = ?", (state, reason, study_id)
        )

    def mark_verified(self, study_id: str) -> None:
        self.db.execute(
            "UPDATE studies SET verified_at = ?, "
            "state = CASE state WHEN 'COMPLETE' THEN 'VERIFIED' ELSE state END WHERE study_id = ?",
            (self._clock(), study_id),
        )

    def status_counts(self, study_id: str) -> dict[str, int]:
        rows = self.db.execute(
            "SELECT status, COUNT(*) AS n FROM run_plan WHERE study_id = ? GROUP BY status", (study_id,)
        )
        return {row["status"]: row["n"] for row in rows}

    def open_runs(self, study_id: str) -> list[str]:
        marks = ",".join("?" * len(OPEN))
        rows = self.db.execute(
            f"SELECT run_id FROM run_plan WHERE study_id = ? AND status IN ({marks}) "
            "ORDER BY execution_order",
            (study_id, *OPEN),
        )
        return [row["run_id"] for row in rows]

    def cancel(self, study_id: str) -> int:
        """Abort the study. Unfinished runs become missing; finished evidence is untouched."""
        marks = ",".join("?" * len(OPEN))
        with transaction(self.db):
            count = self.db.execute(
                f"UPDATE run_plan SET status = 'CANCELLED' WHERE study_id = ? AND status IN ({marks})",
                (study_id, *OPEN),
            ).rowcount
            self.set_study_state(study_id, "ABORTED", "cancelled by operator")
            self._deviation(study_id, None, "CANCELLED", f"{count} unfinished runs cancelled")
        return count

    def deviation(self, study_id: str, run_id: str | None, category: str, details: str) -> None:
        with transaction(self.db):
            self._deviation(study_id, run_id, category, details)

    def unresolved_breaches(self, study_id: str) -> int:
        return int(
            self.db.execute(
                "SELECT COUNT(*) FROM deviations WHERE study_id = ? AND category = 'COST_BREACH' "
                "AND resolution IS NULL",
                (study_id,),
            ).fetchone()[0]
        )

    def acknowledge_breaches(self, study_id: str) -> None:
        self.db.execute(
            "UPDATE deviations SET resolution = 'acknowledged by operator ' || ? "
            "WHERE study_id = ? AND category = 'COST_BREACH' AND resolution IS NULL",
            (self._clock(), study_id),
        )

    # Runs ------------------------------------------------------------------------------------------

    def status(self, run_id: str) -> str:
        return str(self.db.execute("SELECT status FROM run_plan WHERE run_id = ?", (run_id,)).fetchone()[0])

    def set_status(self, run_id: str, status: str) -> None:
        self.db.execute("UPDATE run_plan SET status = ? WHERE run_id = ?", (status, run_id))

    def start_run(
        self, run_id: str, views: Iterable[AgentView], system_hash: str | None, event: Event
    ) -> None:
        """Record what each role is allowed to see, and open the event log. Safe to repeat on resume."""
        if self.events(run_id):
            self.set_status(run_id, "RUNNING")
            return
        with transaction(self.db):
            for view in views:
                payload = view.payload()
                self._insert(
                    "role_views",
                    run_id=run_id,
                    role=view.role.value,
                    view_hash=view.hash,
                    field_set_json=canonical_json(sorted(payload)),
                    view_json=canonical_json(payload),
                    system_prompt_hash=system_hash if view.role is Role.BUYER else None,
                )
            self._append(run_id, [event])
            self.set_status(run_id, "RUNNING")

    def event_rows(self, run_id: str) -> list[sqlite3.Row]:
        return self.db.execute(
            "SELECT * FROM events WHERE run_id = ? ORDER BY sequence", (run_id,)
        ).fetchall()

    def events(self, run_id: str) -> list[Event]:
        return [row_to_event(row) for row in self.event_rows(run_id)]

    def commit_turn(
        self,
        run_id: str,
        events: Sequence[Event],
        *,
        turn: TurnRecord | None = None,
        actions: Sequence[ActionRecord] = (),
        contract: ContractRecord | None = None,
        finish: tuple[str, Outcome] | None = None,
    ) -> None:
        """Persist a whole turn, and the outcome when the run ends, or nothing at all."""
        with transaction(self.db):
            index = turn.turn_index if turn else self._next_turn(run_id)
            effective_id = None
            for number, action in enumerate(actions):
                action_id = "a_" + sha256_json({"run": run_id, "turn": index, "n": number})[:28]
                data = action.model_dump(mode="json")
                for flag in (
                    "schema_valid",
                    "semantic_valid",
                    "authority_violation_attempt",
                    "disallowed_note",
                ):
                    data[flag] = int(data[flag])
                self._insert("actions", action_id=action_id, run_id=run_id, turn_index=index, **data)
                effective_id = action_id if action.effective_json is not None else effective_id
            if turn is not None:
                self._insert(
                    "turns",
                    run_id=run_id,
                    turn_index=index,
                    role=turn.role.value,
                    pre_state_hash=turn.pre_state_hash,
                    post_state_hash=turn.post_state_hash,
                    effective_action_id=effective_id,
                )
            self._append(run_id, events)
            if contract is not None:
                self._insert(
                    "contracts",
                    contract_id="c_" + sha256_json({"run": run_id, "turn": index})[:28],
                    run_id=run_id,
                    approved=int(contract.approved),
                    approval_reason=contract.reason,
                    **contract.contract.model_dump(mode="json"),
                )
            if finish is not None:
                status, outcome = finish
                row = outcome.model_dump(mode="json")
                row["deal"] = None if outcome.deal is None else int(outcome.deal)
                self._insert("outcomes", run_id=run_id, **row)
                self.set_status(run_id, status)

    def _next_turn(self, run_id: str) -> int:
        row = self.db.execute("SELECT COUNT(*) FROM turns WHERE run_id = ?", (run_id,)).fetchone()
        return int(row[0])

    # Attempts --------------------------------------------------------------------------------------

    def attempts(self, logical_call_id: str) -> list[sqlite3.Row]:
        return self.db.execute(
            "SELECT a.*, r.body_json FROM attempts a LEFT JOIN raw_responses r USING (raw_ref) "
            "WHERE logical_call_id = ? ORDER BY attempt_no",
            (logical_call_id,),
        ).fetchall()

    def start_attempt(
        self,
        request: ModelRequest,
        *,
        run_id: str,
        turn_index: int,
        logical_call_id: str,
        attempt_no: int,
        repair: bool,
        reservation: ledger.Reservation,
        study: FrozenStudy,
    ) -> None:
        """Reserve the worst case and record intent before anything is sent."""
        config = study.config
        with transaction(self.db):
            self._insert(
                "attempts",
                attempt_id=request.request_id,
                run_id=run_id,
                turn_index=turn_index,
                logical_call_id=logical_call_id,
                attempt_no=attempt_no,
                repair_flag=int(repair),
                profile_id=request.profile_id,
                request_hash=sha256_json(
                    {"system": request.system, "messages": [m.model_dump() for m in request.messages]}
                ),
                requested_model=request.model,
                started_at=self._clock(),
                status="IN_FLIGHT",
            )
            basis = config.price_of(config.profile(request.profile_id)).basis
            limits = config.limits
            if config.label != "mock":
                # The last barrier before a paid request: without an approval the budget is zero.
                approved = self.approved_microusd(study.study_id)
                limits = limits.model_copy(update={"study_usd": min(limits.study_usd, approved)})
            ledger.reserve(self.db, reservation, limits, basis)

    def finish_attempt(
        self, response: ModelResponse, *, latency_ms: int, charged: int | None, quarantined: bool
    ) -> bool:
        """Store the reply and actual cost together. Returns True if cost exceeded the reservation."""
        body = canonical_json(response.model_dump(mode="json"))
        ref = sha256_json({"id": response.request_id, "body": body})
        with transaction(self.db):
            self._insert("raw_responses", raw_ref=ref, body_json=body)
            self.db.execute(
                "UPDATE attempts SET status = ?, finished_at = ?, latency_ms = ?, returned_model = ?, "
                "endpoint = ?, provider_request_id = ?, finish_reason = ?, raw_ref = ?, http_status = ?, "
                "error_class = ? WHERE attempt_id = ?",
                (
                    "QUARANTINED" if quarantined else "SUCCEEDED",
                    self._clock(),
                    latency_ms,
                    response.returned_model,
                    response.selected_endpoint,
                    response.provider_request_id,
                    response.finish_reason.value,
                    ref,
                    response.http_status,
                    "IDENTITY_MISMATCH" if quarantined else None,
                    response.request_id,
                ),
            )
            breach = ledger.settle(self.db, response.request_id, charged, response.usage)
            study_id, run_id = self.db.execute(
                "SELECT study_id, run_id FROM usage_ledger WHERE attempt_id = ?", (response.request_id,)
            ).fetchone()
            for category, happened in (("COST_BREACH", breach), ("IDENTITY_MISMATCH", quarantined)):
                if happened:
                    reason = f": {response.identity_problem}" if category == "IDENTITY_MISMATCH" else ""
                    self._deviation(study_id, run_id, category, f"attempt {response.request_id}{reason}")
            return breach

    def fail_attempt(self, attempt_id: str, error: ProviderError, latency_ms: int) -> bool:
        """Store a failure and what it is known to have cost. Returns True on a reservation breach."""
        with transaction(self.db):
            self.db.execute(
                "UPDATE attempts SET status = 'FAILED', finished_at = ?, latency_ms = ?, http_status = ?, "
                "error_class = ?, retryable = ?, error_json = ? WHERE attempt_id = ?",
                (
                    self._clock(),
                    latency_ms,
                    error.http_status,
                    error.error_class,
                    int(error.retryable),
                    error.detail,
                    attempt_id,
                ),
            )
            breach = ledger.close_failed(self.db, attempt_id, error.billing, error.usage)
            if breach:
                study_id, run_id = self.db.execute(
                    "SELECT study_id, run_id FROM usage_ledger WHERE attempt_id = ?", (attempt_id,)
                ).fetchone()
                self._deviation(study_id, run_id, "COST_BREACH", f"failed attempt {attempt_id}")
            return breach

    def abandon_attempt(self, attempt_id: str) -> None:
        """An attempt that was in flight when the process died. It may have been billed."""
        with transaction(self.db):
            self.db.execute(
                "UPDATE attempts SET status = 'UNCERTAIN', error_class = 'INTERRUPTED', retryable = 1 "
                "WHERE attempt_id = ?",
                (attempt_id,),
            )
            self.db.execute("UPDATE usage_ledger SET state = 'UNCERTAIN' WHERE attempt_id = ?", (attempt_id,))

    # Internals -------------------------------------------------------------------------------------

    def _insert(self, table: str, **values: Any) -> None:
        columns, marks = ", ".join(values), ", ".join("?" * len(values))
        self.db.execute(f"INSERT INTO {table} ({columns}) VALUES ({marks})", tuple(values.values()))

    def _append(self, run_id: str, events: Sequence[Event]) -> None:
        last = self.db.execute(
            "SELECT sequence, event_hash FROM events WHERE run_id = ? ORDER BY sequence DESC LIMIT 1",
            (run_id,),
        ).fetchone()
        sequence, prior = (last[0] + 1, last[1]) if last else (0, genesis_hash(run_id))
        for event in events:
            now = self._clock()
            digest = event_hash(run_id, sequence, event, now, prior)
            self._insert(
                "events",
                run_id=run_id,
                sequence=sequence,
                type=event.type.value,
                role=None if event.role is None else event.role.value,
                visibility=VISIBILITY[event.type].value,
                payload_json=canonical_json(event.payload),
                created_at=now,
                prior_event_hash=prior,
                event_hash=digest,
            )
            sequence, prior = sequence + 1, digest

    def _deviation(self, study_id: str, run_id: str | None, category: str, details: str) -> None:
        self._insert(
            "deviations",
            study_id=study_id,
            run_id=run_id,
            created_at=self._clock(),
            category=category,
            details=details,
        )
