"""TA-10 to TA-13 over whole studies: the same harness, with both connections answered by fake servers."""

from __future__ import annotations

import asyncio
import json
import re
from pathlib import Path
from typing import Any

import httpx2
import pytest

from candorlabs.analytics.analyze import analyze_export
from candorlabs.analytics.export import export_study
from candorlabs.config.study import parse_study_config
from candorlabs.disclosures.engine import private_code
from candorlabs.domain.models import Role
from candorlabs.errors import ConfigError
from candorlabs.evaluation.verify import verify_study
from candorlabs.orchestration.scheduler import mock_providers
from candorlabs.providers.base import ModelResponse, Usage, http_error
from candorlabs.providers.mock import ScriptedProvider, mock_response
from candorlabs.storage import db as db_module
from candorlabs.storage.db import connect
from candorlabs.storage.repository import SCHEMA_VERSION, Repository
from conftest import action, make_study, raw_config, run_study, unlock
from live_fakes import (
    ANTHROPIC_KEY,
    ANTHROPIC_LOCK,
    ROUTER_KEY,
    ROUTER_LOCK,
    FakeServer,
    answering_anthropic,
    answering_router,
    anthropic_error,
    anthropic_reply,
    connected,
    live_study,
    lock,
    router_error,
    router_provider,
    router_reply,
)

WALK = action("WALK_AWAY", note=None)
ONE_AT_A_TIME = {"workers": 1, "stop_after_consecutive_failures": 99}
ONLY_ROUTER = [{"id": "live-router", "lock": lock(ROUTER_LOCK).model_dump(mode="json")}]


def router_study(**changes: Any):
    return live_study(
        **{
            "profiles": ONLY_ROUTER,
            "architectures": ["A1"],
            "reports": [0],
            "execution": ONE_AT_A_TIME,
            **changes,
        }
    )


def ledger(repo: Repository) -> list[dict[str, Any]]:
    sql = (
        "SELECT l.*, a.status, a.error_class, a.error_json, a.http_status FROM usage_ledger l "
        "JOIN attempts a USING (attempt_id) JOIN run_plan p ON p.run_id = l.run_id "
        "ORDER BY p.execution_order, a.turn_index, a.attempt_no"
    )
    return [dict(row) for row in repo.db.execute(sql)]


def test_both_connections_carry_a_whole_study(repo, tmp_path: Path) -> None:
    """The stand-in buyer behind each fake server sees only the wire, yet plays exactly as it does offline."""
    study = live_study()
    native, router = answering_anthropic(), answering_router()
    assert run_study(repo, study, connected(native, router)).state == "COMPLETE"
    assert native.requests
    assert router.requests
    checked = verify_study(repo, study)
    assert (checked.ok, checked.warnings) == (True, ())

    offline = Repository(connect(tmp_path / "offline.sqlite", create=True))
    reference = make_study(worlds_per_stratum=1, reports=[0, -1000], architectures=["A1", "A2"])
    run_study(offline, reference)
    sql = (
        "SELECT p.world_id, p.architecture, p.report_label, p.status, o.buyer_utility_cents, "
        "o.seller_utility_cents, o.price_cents FROM run_plan p JOIN outcomes o USING (run_id) "
        "WHERE p.profile_id LIKE ? ORDER BY 1, 2, 3"
    )
    expected = [tuple(r) for r in offline.db.execute(sql, ("mock-%",))]
    assert len(expected) == 16
    for profile in ("live-native", "live-router"):
        assert [tuple(r) for r in repo.db.execute(sql, (profile,))] == expected
    offline.db.close()


def test_hidden_truth_and_design_never_reach_the_wire(repo) -> None:
    study = live_study()
    native, router = answering_anthropic(), answering_router()
    run_study(repo, study, connected(native, router))
    truth = {private_code(w.world_id, 0, Role.BUYER): w for w in study.worlds}
    seller_codes = {private_code(w.world_id, 0, Role.SELLER) for w in study.worlds}
    design = {w.world_id for w in study.worlds} | {r.run_id for r in study.runs}
    shifted = 0
    design |= {study.study_id, "live-native", "live-router", "stratum", "metadata_hash", "profile_id"}
    for request in [*native.requests, *router.requests]:
        sent = str(request.url) + str(dict(request.headers)) + request.content.decode()
        assert not [word for word in design if word in sent]
        assert not [code for code in seller_codes if code in sent]
        codes = [code for code in truth if code in sent]
        assert len(codes) == 1
        world = truth[codes[0]].truth
        role_data = next(m["content"] for m in json.loads(request.content)["messages"] if m["role"] == "user")
        numbers = {int(n) for n in re.findall(r"\d+", role_data)}
        assert world.seller_cost_cents not in numbers
        if json.loads(role_data.split("\n", 1)[1])["reported_reservation_cents"] != world.buyer_value_cents:
            shifted += 1
            assert world.buyer_value_cents not in numbers
    assert shifted > 20


def test_costs_come_from_the_right_source(repo) -> None:
    study = live_study(architectures=["A1"], reports=[0])
    run_study(repo, study, connected(answering_anthropic(), answering_router()))
    rows = ledger(repo)
    native = [r for r in rows if r["profile_id"] == "live-native"]
    router = [r for r in rows if r["profile_id"] == "live-router"]
    assert native
    assert router
    # 100 input tokens at $2 and 20 output tokens at $10 per million.
    assert {(r["charged_microusd"], r["cost_source"]) for r in native} == {(400, "computed")}
    # The router states 0.0004321 dollars, rounded up.
    assert {(r["charged_microusd"], r["cost_source"]) for r in router} == {(433, "provider")}
    assert {(r["cache_read_tokens"], r["cache_write_tokens"], r["reasoning_tokens"]) for r in router} == {
        (30, 10, 5)
    }
    assert {r["cost_basis"] for r in rows} == {"LISTED"}
    assert all(r["charged_microusd"] < r["reserved_microusd"] for r in rows)


def test_the_planned_worst_case_uses_each_models_own_price(repo) -> None:
    def worst(**changes: Any) -> int:
        chosen = [{"id": "live-router", "lock": lock(ROUTER_LOCK, **changes).model_dump(mode="json")}]
        wide = dict.fromkeys(("per_attempt_usd", "per_run_usd", "per_profile_usd"), "9999")
        return router_study(profiles=chosen, limits=wide).body["cost_bound"]["worst_case_microusd"]

    price = ROUTER_LOCK["price"]
    tenfold = {k: str(float(v) * 10) if k.endswith("_mtok") else v for k, v in price.items()}
    both = live_study(architectures=["A1"], reports=[0]).body["cost_bound"]["worst_case_microusd"]
    assert worst(price=tenfold) == pytest.approx(10 * worst(), rel=1e-3)
    assert both == 2 * worst()
    study = live_study()
    run_study(repo, study, connected(answering_anthropic(), answering_router()))
    spent = repo.db.execute("SELECT SUM(reserved_microusd) FROM usage_ledger").fetchone()[0]
    assert 0 < spent <= study.body["cost_bound"]["worst_case_microusd"]


@pytest.mark.parametrize(
    ("change", "reason"),
    [
        ({"model": "example/model-2"}, "answered as example/model-2"),
        ({"model": "example/model-1-20260101"}, "answered as example/model-1-20260101"),
        ({"route": {"attempt": 2}}, "router attempt 2"),
        ({"openrouter_metadata": None}, "did not report its route"),
    ],
)
def test_a_reply_from_elsewhere_is_kept_aside_and_stops_the_study(repo, change: dict, reason: str) -> None:
    study = router_study()
    server = FakeServer(router_reply(WALK, **change))
    status = run_study(repo, study, {"live-router": router_provider(server)})
    assert status.state == "PAUSED"
    assert reason in (status.reason or "")
    assert len(server.requests) == 1
    (row,) = ledger(repo)
    assert (row["status"], row["error_class"]) == ("QUARANTINED", "IDENTITY_MISMATCH")
    assert row["counted_microusd"] == 433
    category, detail = repo.db.execute("SELECT category, details FROM deviations").fetchone()
    assert category == "IDENTITY_MISMATCH"
    assert reason in detail
    assert repo.db.execute("SELECT COUNT(*) FROM turns WHERE role = 'buyer'").fetchone()[0] == 0
    again = FakeServer(router_reply(WALK))
    assert run_study(repo, study, {"live-router": router_provider(again)}).state == "PAUSED"
    assert again.requests == []


def test_our_price_is_not_applied_to_a_reply_it_does_not_cover(repo) -> None:
    """Without a stated cost, a quarantined reply keeps its whole reservation."""
    study = live_study(architectures=["A1"], reports=[0], execution=ONE_AT_A_TIME)
    premium = FakeServer(anthropic_reply(WALK, usage={"service_tier": "priority"}))
    run_study(repo, study, connected(premium, answering_router()))
    (row,) = [r for r in ledger(repo) if r["profile_id"] == "live-native"]
    assert (row["status"], row["state"], row["charged_microusd"]) == ("QUARANTINED", "UNCERTAIN", None)
    assert row["counted_microusd"] == row["reserved_microusd"]


def test_a_refusal_sent_as_an_error_is_the_agents_result_not_a_missing_run(repo) -> None:
    study = router_study()
    refused = httpx2.Response(403, json=router_error(403, "refusal"))
    run_study(repo, study, {"live-router": router_provider(FakeServer(refused))})
    assert {r[0] for r in repo.db.execute("SELECT status FROM run_plan")} == {"AGENT_INVALID"}
    assert {r[0] for r in repo.db.execute("SELECT end_reason FROM outcomes")} == {"REFUSAL"}
    assert {r["http_status"] for r in ledger(repo)} == {403}
    checked = verify_study(repo, study)
    assert checked.ok
    assert "do not name a model" in " ".join(checked.warnings)


def test_a_filter_around_the_model_leaves_the_run_missing(repo) -> None:
    study = router_study()
    blocked = httpx2.Response(403, json=router_error(403, "content_policy_violation"))
    run_study(repo, study, {"live-router": router_provider(FakeServer(blocked))})
    assert {r[0] for r in repo.db.execute("SELECT status FROM run_plan")} == {"PROVIDER_FAILED"}
    assert {r["state"] for r in ledger(repo)} == {"UNCERTAIN"}
    assert verify_study(repo, study).ok


def test_a_wrong_key_stops_the_study_before_any_run_is_lost(repo) -> None:
    study = live_study(architectures=["A1"], reports=[0], execution=ONE_AT_A_TIME)
    denied = FakeServer(anthropic_error(401, "authentication_error"))
    status = run_study(repo, study, connected(denied, answering_router()))
    assert (status.state, len(denied.requests)) == ("PAUSED", 1)
    assert "AUTH_ERROR" in (status.reason or "")
    assert "PROVIDER_FAILED" not in {r[0] for r in repo.db.execute("SELECT status FROM run_plan")}
    assert run_study(repo, study, connected(answering_anthropic(), answering_router())).state == "COMPLETE"
    assert verify_study(repo, study).ok


def test_a_failed_attempt_is_charged_what_the_provider_states(repo) -> None:
    study = router_study()
    usage = {"prompt_tokens": 9, "completion_tokens": 1, "cost": 0.00002}
    replies = iter([router_error(502, "provider_unavailable", usage=usage)])
    server = FakeServer(lambda _: httpx2.Response(200, json=next(replies, router_reply(WALK))))
    assert run_study(repo, study, {"live-router": router_provider(server)}).state == "COMPLETE"
    first, second = ledger(repo)[:2]
    assert (first["status"], first["state"], first["counted_microusd"]) == ("FAILED", "SETTLED", 20)
    assert first["cost_source"] == "provider"
    assert json.loads(first["error_json"])["type"] == "provider_unavailable"
    assert second["status"] == "SUCCEEDED"
    assert verify_study(repo, study).ok


@pytest.mark.parametrize("fails", [True, False])
def test_a_charge_above_the_reservation_stops_the_study(repo, fails: bool) -> None:
    """The charge is well inside every spending cap, so only the reservation can stop the study."""
    study = router_study()
    usage = {"prompt_tokens": 9, "completion_tokens": 1, "cost": 0.5}
    reply = (
        router_error(502, "provider_unavailable", usage=usage) if fails else router_reply(WALK, usage=usage)
    )
    server = FakeServer(reply)
    status = run_study(repo, study, {"live-router": router_provider(server)})
    assert (status.state, status.budget_paused, len(server.requests)) == ("PAUSED", True, 1)
    assert [r["counted_microusd"] for r in ledger(repo)] == [500_000]
    assert "exceeded the reservation" in (status.reason or "")
    assert [r[0] for r in repo.db.execute("SELECT category FROM deviations")] == ["COST_BREACH"]


def test_a_failure_that_was_billed_after_all_is_never_released(repo) -> None:
    study = router_study()
    billed = http_error(429, usage=Usage(charged_microusd=7))
    script = ScriptedProvider(lambda _: billed)
    run_study(repo, study, {"live-router": script})
    assert {(r["state"], r["counted_microusd"]) for r in ledger(repo)} == {("SETTLED", 7)}


def test_credentials_reach_neither_the_database_nor_any_export(repo, db_path: Path, tmp_path: Path) -> None:
    study = live_study(architectures=["A1"], reports=[0])
    run_study(repo, study, connected(answering_anthropic(), answering_router()))
    export_study(repo, study, tmp_path / "export", include_restricted=True)
    repo.db.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    files = [db_path, *(p for p in (tmp_path / "export").rglob("*") if p.is_file())]
    assert len(files) > 5
    for path in files:
        data = path.read_bytes()
        assert ANTHROPIC_KEY.encode() not in data
        assert ROUTER_KEY.encode() not in data
        assert b"Bearer" not in data


def test_error_text_stays_in_the_database(repo, tmp_path: Path) -> None:
    study = router_study()
    reply = {"error": {"code": 400, "message": "UNUSUAL WORDS"}}
    run_study(repo, study, {"live-router": router_provider(FakeServer(httpx2.Response(400, json=reply)))})
    assert "UNUSUAL WORDS" in (ledger(repo)[0]["error_json"] or "")
    export_study(repo, study, tmp_path / "export", include_restricted=True)
    for path in (tmp_path / "export").rglob("*"):
        assert path.is_dir() or b"UNUSUAL WORDS" not in path.read_bytes()


@pytest.mark.parametrize("column", ["returned_model", "endpoint"])
def test_verification_finds_an_accepted_reply_from_elsewhere(repo, column: str) -> None:
    study = router_study()
    run_study(repo, study, {"live-router": router_provider(FakeServer(router_reply(WALK)))})
    assert verify_study(repo, study).ok
    unlock(repo.db)
    first = "(SELECT MIN(attempt_id) FROM attempts)"
    repo.db.execute(f"UPDATE attempts SET {column} = 'elsewhere' WHERE attempt_id = {first}")
    checked = verify_study(repo, study)
    assert "came from" in " ".join(checked.problems)
    assert not checked.ok


def test_requests_in_flight_stay_within_the_limit_per_model(repo) -> None:
    now = {"live-native": 0, "live-router": 0}
    most = dict(now)

    class Counting:
        async def generate(self, request: Any) -> ModelResponse:
            name = request.profile_id
            now[name] += 1
            most[name] = max(most[name], now[name])
            await asyncio.sleep(0.001)
            now[name] -= 1
            return mock_response(request, WALK).model_copy(
                update={"selected_endpoint": None if name == "live-native" else "ExampleHost"}
            )

    study = live_study(
        architectures=["A1"], worlds_per_stratum=3, execution={"workers": 12, "calls_per_profile": 2}
    )
    run_study(repo, study, {name: Counting() for name in now})
    assert most == {"live-native": 2, "live-router": 2}


# What may be planned -------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"label": "mock"}, "cannot contain a real model"),
        ({"profiles": [{"id": "mock-a", "mock": {"persona": "schedule"}}]}, "no stand-ins"),
        (
            {"profiles": [*ONLY_ROUTER, {"id": "mock-a", "mock": {"persona": "schedule"}}]},
            "no stand-ins",
        ),
        ({"profiles": [], "architectures": ["CONTROL"]}, "needs real models"),
        ({"price": raw_config()["price"]}, "prices from the model locks"),
        ({"calls": {"max_output_tokens": 8_001}}, "above the limit of live-native"),
    ],
)
def test_real_models_and_stand_ins_are_never_mixed(changes: dict, message: str) -> None:
    with pytest.raises(ConfigError, match=message):
        live_study(**changes)


def test_a_real_model_cannot_be_named_like_a_stand_in() -> None:
    for name, kind in (("mock-x", "lock"), ("live-x", "mock")):
        body = lock(ROUTER_LOCK).model_dump(mode="json") if kind == "lock" else {"persona": "schedule"}
        with pytest.raises(ConfigError):
            parse_study_config(
                raw_config(label="exploratory", price=None, profiles=[{"id": name, kind: body}])
            )


def test_a_prompt_longer_than_the_recorded_price_covers_is_refused() -> None:
    short = {**ONLY_ROUTER[0], "lock": lock(ROUTER_LOCK, max_prompt_tokens=3_000).model_dump(mode="json")}
    with pytest.raises(ConfigError, match="prompt length its price covers"):
        router_study(profiles=[short])


def test_stand_ins_never_answer_for_real_models() -> None:
    with pytest.raises(ConfigError, match="real models"):
        mock_providers(live_study())


def test_the_manifest_records_locks_and_the_schema_actually_sent() -> None:
    study = live_study()
    assert (study.body["mode"], study.body["label"]) == ("live", "exploratory")
    sent = study.body["transmitted_schemas"]
    assert set(sent) == {"live-native", "live-router"}
    assert sent["live-native"]["action_narrative"] != sent["live-router"]["action_narrative"]
    assert make_study().body["transmitted_schemas"] == {}
    changed = lock(ANTHROPIC_LOCK, checked_on="2026-12-14").model_dump(mode="json")
    other = live_study(profiles=[{"id": "live-native", "lock": changed}, *ONLY_ROUTER])
    assert other.study_id != study.study_id


# Safety nets ---------------------------------------------------------------------------------------


@pytest.mark.parametrize("address", ["https://example.com", "http://192.0.2.1"])
def test_the_test_suite_cannot_reach_the_network(address: str) -> None:
    """Checks the block in conftest with the client the adapters use, by name and by number."""

    async def attempt() -> None:
        async with httpx2.AsyncClient(trust_env=False, timeout=2) as client:
            await client.get(address)

    with pytest.raises((AssertionError, ExceptionGroup)) as caught:
        asyncio.run(attempt())
    cause: BaseException = caught.value
    while isinstance(cause, ExceptionGroup):
        cause = cause.exceptions[0]
    assert "tried to open a network connection" in str(cause)


def test_an_older_database_gains_the_new_columns_and_keeps_its_rows(tmp_path: Path, monkeypatch) -> None:
    path = tmp_path / "old.sqlite"
    every = db_module._migrations()
    monkeypatch.setattr(db_module, "_migrations", lambda: every[:1])
    old = connect(path, create=True)
    old.execute("INSERT INTO raw_responses (raw_ref, body_json) VALUES ('r', '{}')")
    old.close()
    monkeypatch.setattr(db_module, "_migrations", lambda: every)
    with pytest.raises(ConfigError, match="init-db"):
        connect(path)
    new = connect(path, create=True)
    assert new.execute("PRAGMA user_version").fetchone()[0] == len(every) == SCHEMA_VERSION
    assert new.execute("SELECT COUNT(*) FROM raw_responses").fetchone()[0] == 1
    columns = {r["name"] for r in new.execute("PRAGMA table_info(usage_ledger)")}
    assert {"cache_read_tokens", "cache_write_tokens", "reasoning_tokens", "cost_source"} <= columns
    new.close()


def test_results_of_real_models_are_labelled_exploratory(repo, tmp_path: Path) -> None:
    """A pilot is a rehearsal. Its report must say so wherever it is read."""
    study = live_study()
    run_study(repo, study, connected(answering_anthropic(), answering_router()))
    export_study(repo, study, tmp_path / "export")
    result = analyze_export(tmp_path / "export", tmp_path / "analysis")
    assert result.contrasts
    assert {c.status.split(";")[0] for c in result.contrasts} == {"EXPLORATORY"}
    report = (tmp_path / "analysis/report.md").read_text(encoding="utf-8")
    assert "**Exploratory.**" in report
    assert "support no conclusion" in report
    assert "Mock data" not in report
