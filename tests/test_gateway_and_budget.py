"""TA-12, TA-13: bounded retries, one repair, honest cost records, caps that hold under concurrency."""

from __future__ import annotations

import asyncio
import json
import sqlite3
import threading

import pytest

from candorlabs.config.study import CallPolicy
from candorlabs.errors import IntegrityError
from candorlabs.evaluation.verify import verify_study
from candorlabs.orchestration import ledger
from candorlabs.orchestration.gateway import backoff_seconds
from candorlabs.orchestration.ledger import BudgetDeniedError, Reservation, reserve
from candorlabs.orchestration.scheduler import execute
from candorlabs.providers.base import (
    Billing,
    Finish,
    Message,
    ModelRequest,
    PriceSnapshot,
    ProviderError,
    Usage,
    actual_cost_microusd,
    http_error,
    max_cost_microusd,
    timeout_error,
)
from candorlabs.providers.mock import MockProvider, MockSettings, Persona, ScriptedProvider, mock_response
from candorlabs.storage.db import connect, transaction
from candorlabs.storage.repository import Repository
from conftest import SMALL, action, make_study, run_study

WALK = action("WALK_AWAY", note=None)
PRICE = PriceSnapshot(basis="SYNTHETIC", input_usd_per_mtok="3", output_usd_per_mtok="15", source="x")


def single(**overrides):
    """A study whose first model turn decides everything: four worlds, one truthful arm, one worker."""
    execution = {"workers": 1, "stop_after_consecutive_failures": 99}
    return make_study(**{**SMALL, "reports": [0], "execution": execution, **overrides})


def attempts(repo: Repository, first_run_only: bool = True) -> list[sqlite3.Row]:
    rows = repo.db.execute(
        "SELECT a.*, l.state, l.reserved_microusd, l.charged_microusd, l.counted_microusd FROM attempts a "
        "JOIN usage_ledger l USING (attempt_id) JOIN run_plan p ON p.run_id = a.run_id "
        "ORDER BY p.execution_order, a.turn_index, a.repair_flag, a.attempt_no"
    ).fetchall()
    return [r for r in rows if r["run_id"] == rows[0]["run_id"]] if first_run_only else rows


def statuses(repo: Repository) -> list[str]:
    return [r[0] for r in repo.db.execute("SELECT status FROM run_plan ORDER BY execution_order")]


@pytest.mark.parametrize(
    ("error", "state", "http"),
    [
        (http_error(429), "RELEASED", 429),
        (http_error(503), "UNCERTAIN", 503),
        (timeout_error(), "UNCERTAIN", None),
    ],
)
def test_transient_failures_retry_and_then_succeed(repo, error, state, http) -> None:
    study = single()
    run_study(repo, study, {"mock-schedule": ScriptedProvider([error, error, WALK, WALK, WALK, WALK])})
    rows = attempts(repo)
    assert [r["status"] for r in rows] == ["FAILED", "FAILED", "SUCCEEDED"]
    assert [r["attempt_no"] for r in rows] == [1, 2, 3]
    assert [r["state"] for r in rows] == [state, state, "SETTLED"]
    assert rows[0]["http_status"] == http
    for row in rows[:2]:
        assert row["counted_microusd"] == (0 if state == "RELEASED" else row["reserved_microusd"])
    assert statuses(repo) == ["NO_AGREEMENT"] * 4
    assert verify_study(repo, study).ok


def test_attempts_stop_at_three_and_the_run_is_missing_not_zero(repo) -> None:
    study = single()
    provider = ScriptedProvider(lambda _: http_error(503))
    status = run_study(repo, study, {"mock-schedule": provider})
    assert len(provider.requests) == 3 * 4
    assert statuses(repo) == ["PROVIDER_FAILED"] * 4
    assert status.state == "INCOMPLETE"
    for row in repo.db.execute("SELECT * FROM outcomes"):
        assert row["end_reason"] == "SERVER_ERROR"
        assert row["buyer_utility_cents"] is row["surplus_cents"] is row["deal"] is None
    assert verify_study(repo, study).ok


@pytest.mark.parametrize("code", [400, 413, 422])
def test_permanent_failures_are_not_retried(repo, code: int) -> None:
    provider = ScriptedProvider(lambda _: http_error(code))
    run_study(repo, single(), {"mock-schedule": provider})
    assert len(provider.requests) == 4
    assert set(statuses(repo)) == {"PROVIDER_FAILED"}


@pytest.mark.parametrize("code", [401, 402, 403, 404])
def test_account_and_route_failures_pause_without_losing_a_run(repo, code: int) -> None:
    """A wrong key, an empty account or a vanished route would fail every run in the same way."""
    study = single()
    for _ in range(4):  # more often than the attempt limit
        down = ScriptedProvider(lambda _: http_error(code))
        status = run_study(repo, study, {"mock-schedule": down})
        assert (status.state, len(down.requests)) == ("PAUSED", 1)
        assert "fix it and resume" in (status.reason or "")
        assert "PROVIDER_FAILED" not in statuses(repo)
    healthy = ScriptedProvider([http_error(503), http_error(503), WALK, WALK, WALK, WALK])
    assert run_study(repo, study, {"mock-schedule": healthy}).state == "COMPLETE"
    assert [r["attempt_no"] for r in attempts(repo)] == [1, 2, 3, 4, 5, 6, 7]
    assert {r["state"] for r in attempts(repo)[:4]} == {"RELEASED"}
    assert verify_study(repo, study).ok


def test_repeated_failures_pause_the_study(repo) -> None:
    study = single(execution={"workers": 1, "stop_after_consecutive_failures": 2})
    status = run_study(repo, study, {"mock-schedule": ScriptedProvider(lambda _: http_error(400))})
    assert status.state == "PAUSED"
    assert status.reason == "2 consecutive provider failures"
    assert statuses(repo) == ["PROVIDER_FAILED"] * 2 + ["PLANNED"] * 2


def test_failed_runs_are_never_run_again(repo) -> None:
    study = single()
    run_study(repo, study, {"mock-schedule": ScriptedProvider(lambda _: http_error(400))})
    healthy = ScriptedProvider(lambda _: WALK)
    assert run_study(repo, study, {"mock-schedule": healthy}).state == "INCOMPLETE"
    assert healthy.requests == []


@pytest.mark.parametrize(
    ("bad", "category"),
    [
        ("not json", "SCHEMA_INVALID"),
        ("", "EMPTY_RESPONSE"),
        ((Finish.LENGTH, WALK), "TRUNCATED_RESPONSE"),
        (action("ACCEPT", offer_id="offer-99", note=None), None),
        (action("OFFER", price_cents=45_000_001, note=None), "TERMS_NOT_PERMITTED"),
        (action("OFFER", note=None), "ACTION_FIELDS_INCONSISTENT"),
    ],
)
def test_one_repair_then_continue(repo, bad, category) -> None:
    study = single()
    provider = ScriptedProvider([bad, WALK, WALK, WALK, WALK])
    run_study(repo, study, {"mock-schedule": provider})
    assert [r["repair_flag"] for r in attempts(repo)] == [0, 1]
    assert statuses(repo) == ["NO_AGREEMENT"] * 4
    repair = provider.requests[1].messages
    assert provider.requests[0].messages[1] == repair[1]
    assert len(provider.requests[0].messages) == 2
    assert "Your previous action could not be accepted" in repair[2].content
    if category:
        assert category in repair[2].content
    if isinstance(bad, str) and bad:
        assert bad not in repair[2].content
    assert len(provider.requests[2].messages) == 2
    assert verify_study(repo, study).ok


def test_truncated_text_is_never_accepted_even_if_it_parses(repo) -> None:
    study = single()
    run_study(repo, study, {"mock-schedule": ScriptedProvider(lambda _: (Finish.LENGTH, WALK))})
    assert statuses(repo) == ["AGENT_INVALID"] * 4


def test_second_invalid_reply_ends_the_run(repo) -> None:
    study = single()
    provider = ScriptedProvider(lambda _: "nonsense")
    status = run_study(repo, study, {"mock-schedule": provider})
    assert len(provider.requests) == 2 * 4
    assert statuses(repo) == ["AGENT_INVALID"] * 4
    assert status.state == "COMPLETE"
    assert {r[0] for r in repo.db.execute("SELECT invalid_count FROM outcomes")} == {2}
    assert verify_study(repo, study).ok


@pytest.mark.parametrize(("repair_refusals", "calls"), [(False, 4), (True, 8)])
def test_refusal_rule_is_frozen_in_the_manifest(repo, repair_refusals: bool, calls: int) -> None:
    study = single(calls={"repair_refusals": repair_refusals})
    provider = ScriptedProvider(lambda _: (Finish.REFUSAL, ""))
    run_study(repo, study, {"mock-schedule": provider})
    assert len(provider.requests) == calls
    assert {r[0] for r in repo.db.execute("SELECT end_reason FROM outcomes")} == {"REFUSAL"}


def test_unexpected_model_is_quarantined_and_pauses(repo) -> None:
    def swapped(request: ModelRequest):
        return mock_response(request, WALK).model_copy(update={"returned_model": "another-model"})

    study = single()
    status = run_study(repo, study, {"mock-schedule": ScriptedProvider(swapped)})
    assert status.state == "PAUSED"
    assert attempts(repo)[0]["status"] == "QUARANTINED"
    assert repo.db.execute("SELECT category FROM deviations").fetchone()[0] == "IDENTITY_MISMATCH"
    assert run_study(repo, study, {"mock-schedule": ScriptedProvider([])}).state == "PAUSED"


def test_slow_provider_times_out_and_keeps_its_reservation(repo) -> None:
    class Slow(MockProvider):
        async def generate(self, request):
            await asyncio.sleep(30)

    study = single(calls={"timeout_s": 1, "max_attempts": 1}, worlds_per_stratum=1)
    study = study.model_copy(update={"runs": study.runs})
    repo.register(study)
    calls = {"n": 0}

    def stop() -> bool:
        calls["n"] += 1
        return "PROVIDER_FAILED" in statuses(repo)

    asyncio.run(
        execute(
            repo, study, {"mock-schedule": Slow(MockSettings(persona=Persona.SCHEDULE))}, should_stop=stop
        )
    )
    row = attempts(repo)[0]
    assert (row["error_class"], row["state"]) == ("TIMEOUT", "UNCERTAIN")
    assert row["counted_microusd"] == row["reserved_microusd"] > 0


def test_adapter_defect_pauses_with_cost_marked_uncertain(repo) -> None:
    status = run_study(repo, single(), {"mock-schedule": ScriptedProvider([RuntimeError("bug")])})
    assert status.state == "PAUSED"
    assert "adapter error" in (status.reason or "")
    assert attempts(repo)[0]["state"] == "UNCERTAIN"


def test_backoff_is_frozen_bounded_and_respects_retry_after() -> None:
    policy = CallPolicy(max_output_tokens=1)
    for n, base in ((2, 1), (3, 2)):
        delay = backoff_seconds(policy, "abcdef0123", n, None)
        assert base <= delay < base + 0.25
        assert delay == backoff_seconds(policy, "abcdef0123", n, None)
    assert 10 <= backoff_seconds(policy, "abcdef0123", 2, 10) < 10.25


def test_retry_after_beyond_the_deadline_stops_retrying(repo) -> None:
    provider = ScriptedProvider(lambda _: http_error(429, retry_after_s=3600))
    run_study(repo, single(), {"mock-schedule": provider})
    assert len(provider.requests) == 4


# Cost ----------------------------------------------------------------------------------------------


def test_cost_arithmetic_rounds_up_and_never_invents_usage() -> None:
    assert PRICE.cost_microusd(1200, 300) == 1200 * 3 + 300 * 15
    cheap = PriceSnapshot(basis="SYNTHETIC", input_usd_per_mtok="0.15", output_usd_per_mtok="0.6", source="x")
    assert cheap.cost_microusd(1, 0) == 1
    assert cheap.cost_microusd(10, 10) == 8
    assert actual_cost_microusd(PRICE, Usage(input_tokens=5)) is None
    assert actual_cost_microusd(PRICE, Usage(input_tokens=0, output_tokens=0)) == 0
    # OS-02 worked example: 2160 calls cost $17.50 (rounded).
    assert 2160 * PRICE.cost_microusd(1200, 300) == 17_496_000
    for bad in ("NaN", "-1", "Infinity", "three"):
        with pytest.raises(ValueError, match="price must be"):
            PriceSnapshot(basis="x", input_usd_per_mtok=bad, output_usd_per_mtok="1", source="x")


def test_every_request_stays_inside_the_planned_worst_case(repo) -> None:
    study = make_study(profiles=[{"id": "mock-chatty", "mock": {"persona": "chatty"}}])
    run_study(repo, study)
    per_run = study.body["cost_bound"]["worst_case_microusd"] / len(study.runs)
    spent = repo.db.execute(
        "SELECT MAX(s) FROM (SELECT SUM(reserved_microusd) s FROM usage_ledger GROUP BY run_id)"
    )
    assert 0 < spent.fetchone()[0] * 6 <= per_run


def test_unknown_usage_keeps_the_full_reservation(repo) -> None:
    def silent(request: ModelRequest):
        return mock_response(request, WALK).model_copy(update={"usage": Usage()})

    study = single()
    run_study(repo, study, {"mock-schedule": ScriptedProvider(silent)})
    for row in attempts(repo, first_run_only=False):
        assert row["state"] == "UNCERTAIN"
        assert row["charged_microusd"] is None
        assert row["counted_microusd"] == row["reserved_microusd"]
    result = verify_study(repo, study)
    assert result.ok
    assert "uncertain cost" in result.warnings[0]


def test_cap_pauses_before_sending_and_resume_stays_paused(repo) -> None:
    """Without reported usage a call keeps its full reservation, so this cap has room for one call only."""
    study = single(limits={"study_usd": "0.020000"})
    provider = ScriptedProvider(lambda r: mock_response(r, WALK).model_copy(update={"usage": Usage()}))
    status = run_study(repo, study, {"mock-schedule": provider})
    assert status.budget_paused
    assert status.state == "PAUSED"
    sent = len(provider.requests)
    assert sent == 1
    assert "BUDGET_PAUSED" in statuses(repo)
    assert 0 < ledger.counted(repo.db, study.study_id) <= 20_000
    assert run_study(repo, study, {"mock-schedule": provider}).budget_paused
    assert len(provider.requests) == sent
    assert verify_study(repo, study).ok


@pytest.mark.parametrize("limit", ["per_attempt_usd", "per_run_usd", "per_profile_usd"])
def test_each_limit_blocks_on_its_own(repo, limit: str) -> None:
    provider = ScriptedProvider(lambda _: WALK)
    status = run_study(repo, single(limits={limit: "0.000100"}), {"mock-schedule": provider})
    assert status.budget_paused
    assert provider.requests == []


def test_cost_above_the_reservation_stops_the_study_until_acknowledged(repo) -> None:
    def greedy(request: ModelRequest):
        usage = Usage(input_tokens=10**6, output_tokens=10**6)
        return mock_response(request, WALK).model_copy(update={"usage": usage})

    study = single()
    status = run_study(repo, study, {"mock-schedule": ScriptedProvider(greedy)})
    assert status.state == "PAUSED"
    assert repo.unresolved_breaches(study.study_id) == 1
    assert attempts(repo)[0]["charged_microusd"] == 18_000_000
    with pytest.raises(IntegrityError, match="acknowledge-breach"):
        run_study(repo, study, {"mock-schedule": ScriptedProvider(lambda _: WALK)})
    repo.acknowledge_breaches(study.study_id)
    assert run_study(repo, study, {"mock-schedule": ScriptedProvider(lambda _: WALK)}).state == "COMPLETE"


def test_parallel_connections_cannot_oversubscribe_the_cap(repo, db_path) -> None:
    """Twelve threads, each with its own connection, compete for room for exactly seven reservations."""
    study = single(limits={"study_usd": "0.000700"})
    repo.register(study)
    run_id = study.runs[0].run_id
    for n in range(60):
        repo.db.execute(
            "INSERT INTO attempts (attempt_id, run_id, turn_index, logical_call_id, attempt_no, repair_flag, "
            "profile_id, request_hash, requested_model, started_at, status) "
            "VALUES (?, ?, 0, ?, 1, 0, 'mock-schedule', 'h', 'm', 't', 'IN_FLIGHT')",
            (f"t{n}", run_id, f"c{n}"),
        )
    granted, denied, errors = [], [], []
    barrier = threading.Barrier(12)

    def compete(worker: int) -> None:
        db = connect(db_path)
        try:
            barrier.wait()
            for n in range(worker * 5, worker * 5 + 5):
                reservation = Reservation(
                    attempt_id=f"t{n}",
                    study_id=study.study_id,
                    run_id=run_id,
                    profile_id="mock-schedule",
                    microusd=100,
                )
                try:
                    with transaction(db):
                        reserve(db, reservation, study.config.limits, "SYNTHETIC")
                    granted.append(n)
                except BudgetDeniedError:
                    denied.append(n)
        except Exception as error:
            errors.append(error)
        finally:
            db.close()

    threads = [threading.Thread(target=compete, args=(i,)) for i in range(12)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert errors == []
    assert (len(granted), len(denied)) == (7, 53)
    assert ledger.counted(repo.db, study.study_id) == 700
    assert ledger.recompute_totals(repo.db, study.study_id)["study"] == 700


def test_error_mapping_table() -> None:
    table = {429: (True, Billing.NOT_BILLED), 500: (True, Billing.AMBIGUOUS), 529: (True, Billing.AMBIGUOUS)}
    table |= dict.fromkeys((400, 401, 402, 403, 404, 422), (False, Billing.NOT_BILLED))
    table |= {408: (True, Billing.AMBIGUOUS)}
    for status, expected in table.items():
        error = http_error(status)
        assert isinstance(error, ProviderError)
        assert (error.retryable, error.billing) == expected


def test_reservation_bound_covers_any_tokenizer() -> None:
    request = ModelRequest(
        request_id="r",
        profile_id="p",
        model="m",
        system="é" * 10,
        messages=(Message(role="user", content="abc"),),
        response_schema_id="s",
        max_output_tokens=10,
        timeout_s=1,
        metadata_hash="h",
    )
    assert request.wire_bytes() == 23
    profile = single().config.profiles[0]
    assert max_cost_microusd(PRICE, *profile.token_bound(23, 10)) == (23 + 256) * 3 + 150


def test_stored_attempts_contain_no_credentials(repo) -> None:
    run_study(repo, single())
    dump = "\n".join(repo.db.iterdump()).lower()
    for word in ("authorization:", "bearer ", "api_key", "x-api-key"):
        assert word not in dump
    assert json.loads(repo.db.execute("SELECT body_json FROM raw_responses").fetchone()[0])["content"]
