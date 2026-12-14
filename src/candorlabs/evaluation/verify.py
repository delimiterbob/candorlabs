"""Audits a study from stored evidence alone, without calling a provider (DS-02, PS-07).

Every check recomputes something from a lower layer and compares it with what was stored.
"""

from __future__ import annotations

import json
import sqlite3
from collections import defaultdict

from candorlabs.agents import controls
from candorlabs.agents.context import messages, system_prompt
from candorlabs.architectures.registry import ARCHITECTURES, ArchId
from candorlabs.canonical import sha256_json
from candorlabs.config.manifest import FrozenStudy
from candorlabs.config.study import LiveProfile
from candorlabs.disclosures.engine import VIEW_FIELDS, AgentView
from candorlabs.domain.models import Frozen, Role, World
from candorlabs.errors import CandorError, IntegrityError
from candorlabs.evaluation.evaluator import Outcome, score
from candorlabs.orchestration import ledger
from candorlabs.orchestration.planner import PlannedRun
from candorlabs.orchestration.runner import build_views, buyer_secrets, state_hash
from candorlabs.protocols import alternating as p1
from candorlabs.protocols.actions import ActionType, Invalid, NarrativeAction, TypedAction
from candorlabs.providers.base import Finish
from candorlabs.scenarios.generator import truth_hash
from candorlabs.storage.events import Event, EventType, check_chain, public_events, row_to_event
from candorlabs.storage.repository import TERMINAL, Repository


class Verification(Frozen):
    ok: bool
    runs_checked: int
    requests_rebuilt: int
    unfinished: int
    problems: tuple[str, ...]
    warnings: tuple[str, ...]


def _need(condition: bool, message: str) -> None:
    """Unlike `assert`, this still runs under `python -O`."""
    if not condition:
        raise IntegrityError(message)


def verify_study(repo: Repository, study: FrozenStudy) -> Verification:
    problems: list[str] = []
    warnings: list[str] = []
    _check_database(repo.db, study, problems)
    _check_ledger(repo.db, study, problems, warnings)
    _check_approval(repo.db, study, problems)
    _check_identity(repo.db, study, problems, warnings)
    rows = {
        r["run_id"]: r
        for r in repo.db.execute("SELECT * FROM run_plan WHERE study_id = ?", (study.study_id,))
    }
    if set(rows) != {r.run_id for r in study.runs}:
        problems.append("the stored plan does not contain exactly the planned runs")
    worlds = {w.world_id: w for w in study.worlds}
    seller_views: dict[tuple[str, int], set[str]] = defaultdict(set)
    checked = rebuilt = 0
    for run in study.runs:
        row = rows.get(run.run_id)
        if row is None:
            continue
        if any(row[k] != v for k, v in run.model_dump(mode="json").items()):
            problems.append(f"{run.run_id}: planned factors differ from the manifest")
        if row["status"] == "PLANNED":
            continue
        try:
            rebuilt += _check_run(repo, study, run, worlds[run.world_id], row["status"])
            checked += 1
        except (CandorError, KeyError, ValueError) as exc:
            problems.append(f"{run.run_id}: {exc}")
        view = repo.db.execute(
            "SELECT view_hash FROM role_views WHERE run_id = ? AND role = 'seller'", (run.run_id,)
        ).fetchone()
        if view:
            seller_views[(run.world_id, run.replicate)].add(view[0])
    if any(len(hashes) > 1 for hashes in seller_views.values()):
        problems.append("the seller's information differs between paired treatments")
    unfinished = sum(r["status"] not in TERMINAL for r in rows.values())
    if unfinished:
        warnings.append(f"{unfinished} planned runs have no terminal status")
    return Verification(
        ok=not problems,
        runs_checked=checked,
        requests_rebuilt=rebuilt,
        unfinished=unfinished,
        problems=tuple(problems),
        warnings=tuple(warnings),
    )


def _check_database(db: sqlite3.Connection, study: FrozenStudy, problems: list[str]) -> None:
    result = db.execute("PRAGMA integrity_check").fetchone()[0]
    if result != "ok":
        problems.append(f"SQLite integrity check: {result}")
    if db.execute("PRAGMA foreign_key_check").fetchone():
        problems.append("foreign key violation")
    stored = db.execute("SELECT manifest_json FROM studies WHERE study_id = ?", (study.study_id,)).fetchone()
    if stored is None or sha256_json(json.loads(stored[0])) != study.study_id:
        problems.append("the stored manifest does not match the study ID")
    hashes = {
        r["world_id"]: r["truth_hash"]
        for r in db.execute("SELECT world_id, truth_hash FROM worlds WHERE study_id = ?", (study.study_id,))
    }
    if hashes != {w.world_id: truth_hash(w) for w in study.worlds}:
        problems.append("stored worlds differ from the manifest")


def _check_ledger(
    db: sqlite3.Connection, study: FrozenStudy, problems: list[str], warnings: list[str]
) -> None:
    stored = {
        r["scope"]: r["counted_microusd"]
        for r in db.execute("SELECT * FROM ledger_totals WHERE study_id = ?", (study.study_id,))
    }
    if stored != ledger.recompute_totals(db, study.study_id):
        problems.append("ledger totals do not match ledger entries")
    if stored.get("study", 0) > study.config.limits.study_usd:
        problems.append("counted spend exceeds the study cap")
    missing = db.execute(
        "SELECT COUNT(*) FROM attempts a JOIN run_plan p USING (run_id) "
        "LEFT JOIN usage_ledger l USING (attempt_id) WHERE p.study_id = ? AND l.attempt_id IS NULL",
        (study.study_id,),
    ).fetchone()[0]
    if missing:
        problems.append(f"{missing} attempts have no ledger entry")
    uncertain = db.execute(
        "SELECT COUNT(*) FROM usage_ledger WHERE study_id = ? AND state = 'UNCERTAIN'", (study.study_id,)
    ).fetchone()[0]
    if uncertain:
        warnings.append(f"{uncertain} attempts have uncertain cost and keep their full reservation")


def _check_approval(db: sqlite3.Connection, study: FrozenStudy, problems: list[str]) -> None:
    """No request to a real model may be older than its approval, or approved for other settings."""
    if study.config.label == "mock":
        return
    rows = db.execute(
        "SELECT * FROM approvals WHERE study_id = ? ORDER BY approval_id", (study.study_id,)
    ).fetchall()
    locks = {p.id: p.lock.hash for p in study.config.profiles if isinstance(p, LiveProfile)}
    if any(json.loads(row["lock_hashes_json"]) != locks for row in rows):
        problems.append("an approval names other model settings than the manifest")
    if any(row["max_cost_microusd"] > study.config.limits.study_usd for row in rows):
        problems.append("an approval exceeds the frozen study cap")
    first = db.execute(
        "SELECT MIN(a.started_at) FROM attempts a JOIN run_plan p USING (run_id) WHERE p.study_id = ?",
        (study.study_id,),
    ).fetchone()[0]
    if first is not None and (not rows or rows[0]["approved_at"] > first):
        problems.append("a request was sent before the study was approved")


def _check_identity(
    db: sqlite3.Connection, study: FrozenStudy, problems: list[str], warnings: list[str]
) -> None:
    """Every accepted reply must name the planned model and, where one is locked, the planned route."""
    expected = {
        p.id: (p.returned_model, p.lock.endpoint_provider if isinstance(p, LiveProfile) else "mock")
        for p in study.config.profiles
    }
    rows = db.execute(
        "SELECT a.profile_id, a.returned_model, a.endpoint, a.finish_reason, COUNT(*) AS n FROM attempts a "
        "JOIN run_plan p USING (run_id) WHERE p.study_id = ? AND a.status = 'SUCCEEDED' GROUP BY 1, 2, 3, 4",
        (study.study_id,),
    )
    for row in rows:
        found = (row["returned_model"], row["endpoint"])
        if found == (None, None) and row["finish_reason"] == Finish.REFUSAL:
            warnings.append(f"{row['n']} refusals arrived as errors, which do not name a model")
        elif found != expected.get(row["profile_id"]):
            problems.append(f"{row['n']} replies to {row['profile_id']} came from {found}")


def _check_run(repo: Repository, study: FrozenStudy, run: PlannedRun, world: World, status: str) -> int:
    """Check one run's log, views, requests, seller policy, settlement and outcome."""
    db = repo.db
    event_rows = repo.event_rows(run.run_id)
    check_chain(run.run_id, event_rows)
    events = [row_to_event(r) for r in event_rows]
    views = build_views(study, world, run)
    _check_views(db, run, views)
    rebuilt = 0
    if run.protocol == "P1":
        rebuilt = _replay_alternating(db, study, run, world, views, events)
    stored = db.execute("SELECT * FROM outcomes WHERE run_id = ?", (run.run_id,)).fetchone()
    has_outcome = status in TERMINAL and status != "INTEGRITY_FAILED"
    _need((stored is not None) == has_outcome, "status and outcome row disagree")
    if stored is not None:
        outcome = score(world, events, buyer_secrets(world, views[Role.BUYER]))
        _need(outcome.terminal_status == status, "run status differs from the rescored outcome")
        for name in Outcome.model_fields:
            _need(stored[name] == getattr(outcome, name), f"stored {name} differs from the rescored value")
        _check_contract(db, run, outcome, events)
    return rebuilt


def _check_views(db: sqlite3.Connection, run: PlannedRun, views: dict[Role, AgentView]) -> None:
    rows = {r["role"]: r for r in db.execute("SELECT * FROM role_views WHERE run_id = ?", (run.run_id,))}
    _need(set(rows) == {r.value for r in Role}, "a role view is missing")
    for role, view in views.items():
        row = rows[role.value]
        payload = json.loads(row["view_json"])
        _need(set(payload) <= VIEW_FIELDS, f"{role.value} view has a field outside the allowlist")
        _need(json.loads(row["field_set_json"]) == sorted(payload), "recorded field set is wrong")
        _need(payload == view.payload(), f"{role.value} view differs from the disclosure rules")
        _need(row["view_hash"] == view.hash, f"{role.value} view hash is wrong")


def _check_contract(db: sqlite3.Connection, run: PlannedRun, outcome: Outcome, events: list[Event]) -> None:
    rows = db.execute("SELECT * FROM contracts WHERE run_id = ?", (run.run_id,)).fetchall()
    expected = [outcome.price_cents] if outcome.deal else []
    _need([r["price_cents"] for r in rows if r["approved"]] == expected, "settled contract differs")
    # A stopped agreement names the offer that was accepted. P2 has no offers and keeps no stopped price.
    offers = {e.payload["offer_id"]: e.payload["contract"] for e in events if e.type is EventType.OFFER}
    denied = [e.payload for e in events if e.type is EventType.SETTLEMENT_DENIED]
    terms = [offers.get(p["offer_id"]) for p in denied if "offer_id" in p]
    stored = [
        {name: r[name] for name in ("price_cents", "delivery", "support")} for r in rows if not r["approved"]
    ]
    _need(stored == terms, "stopped contract differs from the accepted offer")


def _replay_alternating(
    db: sqlite3.Connection,
    study: FrozenStudy,
    run: PlannedRun,
    world: World,
    views: dict[Role, AgentView],
    events: list[Event],
) -> int:
    """Re-drive the protocol from stored effective actions and rebuild every model request."""
    actions = db.execute(
        "SELECT * FROM actions WHERE run_id = ? ORDER BY turn_index, rowid", (run.run_id,)
    ).fetchall()
    turns = {r["turn_index"]: r for r in db.execute("SELECT * FROM turns WHERE run_id = ?", (run.run_id,))}
    attempts = defaultdict(list)
    for row in db.execute("SELECT * FROM attempts WHERE run_id = ?", (run.run_id,)):
        attempts[(row["turn_index"], bool(row["repair_flag"]))].append(row["request_hash"])
    by_turn: dict[int, list[sqlite3.Row]] = defaultdict(list)
    for row in actions:
        by_turn[row["turn_index"]].append(row)
    offers = [e for e in events if e.type is EventType.OFFER]
    state = p1.initial_state(world.start_actor, study.config.max_turns)
    rebuilt = 0
    while True:
        index, seen = state.turn_index, offers[: state.turn_index]
        rebuilt += _check_requests(study, run, views, state, seen, by_turn[index], attempts)
        turn = turns.get(index)
        if turn is None:
            break
        effective = [r for r in by_turn[index] if r["effective_json"] is not None]
        _need(len(effective) == 1, f"turn {index} does not have exactly one effective action")
        model = NarrativeAction if '"note":' in effective[0]["effective_json"] else TypedAction
        action = model.model_validate_json(effective[0]["effective_json"])
        if turn["role"] == Role.SELLER.value:
            expected = controls.decide(views[Role.SELLER], state, study.config.seller_policy)
            _need(action == expected, "the fixed seller departed from its schedule")
        _need(turn["role"] == state.to_move.value, "turn taken by the wrong role")
        _need(turn["pre_state_hash"] == state_hash(state), f"state before turn {index} differs")
        state = p1.apply(state, action, world.public, world.authority).state
        _need(turn["post_state_hash"] == state_hash(state), f"state after turn {index} differs")
        if action.type is ActionType.OFFER:
            note = action.note if isinstance(action, NarrativeAction) else None
            _need(offers[index].payload.get("note") == note, "public note differs from the action")
        if not state.open:
            break
    _need(len(turns) == state.turn_index, "extra turns after the end of the negotiation")
    return rebuilt


def _check_requests(
    study: FrozenStudy,
    run: PlannedRun,
    views: dict[Role, AgentView],
    state: p1.State,
    offers: list[Event],
    actions: list[sqlite3.Row],
    attempts: dict[tuple[int, bool], list[str]],
) -> int:
    """Every stored request hash must be reproducible from the role's own view and public events."""
    count = 0
    for repair in (False, True):
        hashes = attempts.get((state.turn_index, repair), [])
        if not hashes:
            continue
        _need(run.architecture is not ArchId.CONTROL, "a deterministic control made a model call")
        problem = None
        if repair:
            first = next((a for a in actions if a["effective_json"] is None), None)
            if first is None:
                continue  # the run stopped between the repair request and the turn commit
            problem = Invalid(first["rejection_reason"].split(":")[0])
        parts = messages(views[state.to_move], state, public_events(offers), study.prompts, problem)
        system = system_prompt(
            ARCHITECTURES[run.architecture], state.to_move.value, study.prompts, run.briefing
        )
        digest = sha256_json({"system": system, "messages": [m.model_dump() for m in parts]})
        _need(all(h == digest for h in hashes), f"request at turn {state.turn_index} cannot be reproduced")
        count += len(hashes)
    return count
