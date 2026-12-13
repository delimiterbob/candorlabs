"""TA-22 and MI-04: the connection test makes few, single, approved calls. All replies are fake."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any

import pytest
from typer.testing import CliRunner

from candorlabs import cli
from candorlabs.canonical import sha256_json
from candorlabs.config import approval
from candorlabs.config.manifest import freeze
from candorlabs.config.template import load_live_study, load_model_set
from candorlabs.errors import ConfigError, IntegrityError
from candorlabs.orchestration import probe as probes
from candorlabs.providers.base import Billing, ModelRequest, ModelResponse, ProviderError, Usage, http_error
from candorlabs.providers.mock import ScriptedProvider, mock_response
from candorlabs.storage.repository import Repository
from conftest import ROOT, action, make_study, run_study
from live_fakes import answering_anthropic, answering_router, connected, live_study
from test_live_approval import KEYS, ON, PILOT, SET, Desk, desk, refusal  # noqa: F401

WALK = action("WALK_AWAY", note=None)
Planned = tuple[probes.ProbePlan, Path]


@pytest.fixture
def plan(tmp_path: Path) -> Planned:
    made = probes.plan_probe(live_study().config, 1_000_000, ROOT)
    return made, probes.write_plan(made, tmp_path / "probe")


def probe(plan: Planned, providers: Any, approved: int = 1_000_000) -> dict[str, Any]:
    return asyncio.run(probes.run_probe(plan[0], plan[1].parent, providers, approved))


def replies(answer: Any) -> dict[str, ScriptedProvider]:
    return {name: ScriptedProvider(answer) for name in ("live-native", "live-router")}


def reply(request: ModelRequest, **changes: Any) -> ModelResponse:
    return mock_response(request, WALK).model_copy(update=changes)


def counts(providers: dict[str, ScriptedProvider]) -> list[int]:
    return [len(p.requests) for p in providers.values()]


def test_the_shipped_test_is_twelve_synthetic_calls_within_its_budget() -> None:
    plan = probes.plan_probe(load_live_study(PILOT, SET, ROOT), 1_000_000, ROOT)
    assert load_model_set(SET).probe_cap_usd == "1.00"
    assert len(plan.calls) == 12
    formats = [(c.profile_id, c.schema_id) for c in plan.calls]
    assert len(set(formats)) == 6
    assert all(formats.count(f) == 2 for f in formats)
    assert plan.worst_case_microusd == sum(c.bound_microusd for c in plan.calls) < 150_000


def test_the_tests_of_the_new_sets_stay_within_the_approved_two_dollars() -> None:
    """D-18: 48 calls to 12 new models."""
    plans = []
    for number in ("02-small", "03-middle", "04-strong", "05-families"):
        path = SET.with_name(f"set-{number}.yaml")
        plans.append(probes.plan_probe(load_live_study(PILOT, path, ROOT), 1_000_000, ROOT))
        assert load_model_set(path).probe_cap_usd == "1.00"
    assert [len(p.calls) for p in plans] == [12] * 4
    assert len({c.profile_id for p in plans for c in p.calls}) == 12
    assert sum(p.worst_case_microusd for p in plans) < 2_000_000


def test_the_test_uses_up_no_world_of_a_study() -> None:
    """MI-04: a synthetic fixture, never a transcript or world that counts as evidence."""
    config = load_live_study(PILOT, SET, ROOT)
    sent = " ".join(m.content for c in probes.plan_probe(config, 1, ROOT).calls for m in c.messages)
    for world in freeze(config, ROOT).worlds:
        assert world.world_id not in sent
        assert str(world.truth.buyer_value_cents) not in sent


def test_stand_ins_cannot_be_tested() -> None:
    with pytest.raises(ConfigError, match="needs real models"):
        probes.plan_probe(make_study().config, 1_000_000, ROOT)


def test_a_test_call_is_the_request_a_study_would_send(plan: Planned, repo: Repository) -> None:
    """Same code, same form: only the messages differ between a test call and a study's request."""
    native, router = answering_anthropic(), answering_router()
    run_study(repo, live_study(), connected(native, router))
    tested_native, tested_router = answering_anthropic(), answering_router()
    assert probe(plan, connected(tested_native, tested_router))["complete"]

    def forms(server: Any) -> set[str]:
        found = set()
        for index in range(len(server.requests)):
            body = server.body(index)
            kept = body.pop("messages")
            # OpenRouter takes the system prompt as the first message.
            body["system"] = body.get("system", kept[0]["content"])
            found.add(json.dumps(body, sort_keys=True))
        return found

    assert forms(tested_native) == forms(native)
    assert forms(tested_router) == forms(router)


def test_the_report_shows_what_a_lock_needs(plan: Planned) -> None:
    result = probe(plan, connected(answering_anthropic(), answering_router()))
    native, router = result["models"]["live-native"], result["models"]["live-router"]
    assert native["names_in_replies"] == ["example-model-1"]
    assert router["versions_in_replies"] == ["example/model-1"]
    assert native["problems"] == router["problems"] == []
    assert native["calls_answered"] == router["calls_answered"] == 4
    assert native["unusable_replies"] == router["unusable_replies"] == []
    assert (native["charged_microusd"][0], router["charged_microusd"][0]) == (None, 433)
    assert native["computed_microusd"][0] == 100 * 2 + 20 * 10
    assert (native["input_tokens"][0], router["input_tokens"][0]) == (100, 100)
    assert native["reasoning_tokens"] == router["reasoning_tokens"] == [5] * 4
    assert result["counted_microusd"] == 4 * 400 + 4 * 433


def test_another_name_is_reported_and_the_calls_go_on(plan: Planned) -> None:
    sent = replies(lambda request: reply(request, returned_model="example/model-1-20261001"))
    result = probe(plan, sent)
    router = result["models"]["live-router"]
    assert counts(sent) == [4, 4]
    assert router["names_in_replies"] == ["example/model-1-20261001"]
    assert router["name_in_lock"] == "example/model-1"
    assert router["problems"] == ["the provider answered as example/model-1-20261001"]


def test_another_route_ends_the_calls_to_that_model(plan: Planned) -> None:
    def rerouted(request: ModelRequest) -> ModelResponse:
        return reply(request, identity_problem="served by SomebodyElse")

    sent = replies(rerouted)
    result = probe(plan, sent)
    assert counts(sent) == [1, 1]
    assert result["models"]["live-router"]["problems"] == ["served by SomebodyElse"]
    assert not result["complete"]
    # Its price is unknown, so the whole reservation counts.
    assert result["counted_microusd"] == sum(plan[0].calls[i].bound_microusd for i in (0, 4))
    again = replies(rerouted)
    probe(plan, again)
    assert counts(again) == [0, 0]


def test_an_unusable_reply_is_counted_and_explained(plan: Planned) -> None:
    sent = replies(lambda request: reply(request, content="not JSON"))
    result = probe(plan, sent)
    assert result["models"]["live-native"]["unusable_replies"] == ["SCHEMA_INVALID"] * 4
    assert counts(sent) == [4, 4]  # no repair


def test_no_call_is_ever_repeated(plan: Planned) -> None:
    good = replies(reply)
    first = probe(plan, good)
    second = probe(plan, good)
    assert first["complete"]
    assert counts(good) == [4, 4]
    assert first["models"] == second["models"]
    assert first["counted_microusd"] == second["counted_microusd"]


def test_an_interrupted_call_is_assumed_paid_and_not_repeated(plan: Planned) -> None:
    def crash(_: ModelRequest) -> ModelResponse:
        raise KeyboardInterrupt

    with pytest.raises(KeyboardInterrupt):
        probe(plan, replies(crash))
    good = replies(reply)
    result = probe(plan, good)
    assert counts(good) == [3, 4]
    assert not result["complete"]
    assert result["counted_microusd"] >= plan[0].calls[0].bound_microusd


def test_a_call_without_an_answer_is_not_repeated(plan: Planned) -> None:
    """It may have been answered and billed, so its whole reservation counts."""
    lost = replies(lambda _: ProviderError("TIMEOUT", retryable=True, billing=Billing.AMBIGUOUS))
    first = probe(plan, lost)
    assert counts(lost) == [4, 4]
    assert first["counted_microusd"] == plan[0].worst_case_microusd
    good = replies(reply)
    assert probe(plan, good)["counted_microusd"] == plan[0].worst_case_microusd
    assert counts(good) == [0, 0]


def test_a_wrong_key_can_be_fixed_and_the_call_made_again(plan: Planned) -> None:
    broken = replies(lambda _: http_error(401))
    result = probe(plan, broken)
    assert counts(broken) == [1, 1]
    assert result["counted_microusd"] == 0
    assert result["models"]["live-native"]["errors"] == ["AUTH_ERROR"]
    good = replies(reply)
    assert probe(plan, good)["complete"]
    assert counts(good) == [4, 4]


def test_the_test_stops_at_its_budget(plan: Planned) -> None:
    limit = plan[0].calls[0].bound_microusd * 2
    lost = replies(lambda _: ProviderError("TIMEOUT", retryable=True, billing=Billing.AMBIGUOUS))
    result = probe(plan, lost, approved=limit)
    assert 1 <= sum(counts(lost)) <= 2
    assert result["counted_microusd"] <= limit
    assert result["stopped"] == ["the next call could exceed the approved budget"]


def test_a_call_above_its_bound_ends_the_test(plan: Planned) -> None:
    dear = Usage(input_tokens=1, output_tokens=1, charged_microusd=plan[0].calls[0].bound_microusd + 1)
    sent = replies(lambda request: reply(request, usage=dear))
    result = probe(plan, sent)
    assert sum(counts(sent)) == 1
    assert result["stopped"] == ["a call cost more than its upper bound"]
    probe(plan, sent)
    assert sum(counts(sent)) == 1, "a breach needs a person, not another start"


def test_a_changed_or_outdated_test_is_refused(plan: Planned) -> None:
    frozen, path = plan
    assert probes.load_plan(path, ROOT) == frozen
    document = json.loads(path.read_text(encoding="utf-8"))
    document["body"]["cap_microusd"] = 99_000_000
    path.write_text(json.dumps(document), encoding="utf-8")
    with pytest.raises(IntegrityError, match="changed after it was planned"):
        probes.load_plan(path, ROOT)
    document["body"]["source_tree_hash"] = "0" * 64
    document["probe_id"] = sha256_json(document["body"])
    path.write_text(json.dumps(document), encoding="utf-8")
    with pytest.raises(IntegrityError, match="source code changed"):
        probes.load_plan(path, ROOT)
    with pytest.raises(ConfigError, match="different connection test"):
        probes.write_plan(frozen, path.parent)


def test_a_damaged_record_stops_the_test(plan: Planned) -> None:
    (plan[1].parent / probes.RESULTS_FILE).write_text('{"type": "sta', encoding="utf-8")
    sent = replies(reply)
    with pytest.raises(IntegrityError, match="damaged"):
        probe(plan, sent)
    assert counts(sent) == [0, 0]


# The command line ----------------------------------------------------------------------------------


def ask(plan: Planned, *, live: bool = True, **changed: str | None) -> Any:
    given = {"approve_hash": plan[0].id, "max_cost_usd": "1.00", **changed}
    args = ["models", "probe", "--probe", str(plan[1]), *(["--live"] if live else [])]
    for name, value in given.items():
        args += [] if value is None else [f"--{name.replace('_', '-')}", value]
    return CliRunner().invoke(cli.app, args)


@pytest.fixture
def office(desk: Desk, monkeypatch: pytest.MonkeyPatch) -> Desk:  # noqa: F811
    monkeypatch.setattr(cli, "project_root", lambda: ROOT)
    return desk


@pytest.mark.parametrize(
    ("env", "flags", "message"),
    [
        (ON, {"live": False}, "needs --live"),
        (KEYS, {}, "switched off"),
        (ON, {"approve_hash": None}, "--approve-hash"),
        (ON, {"approve_hash": "0" * 64}, "does not name this connection test"),
        (ON, {"max_cost_usd": None}, "--max-cost-usd"),
        (ON, {"max_cost_usd": "1.01"}, "above the frozen cap"),
        (ON, {"max_cost_usd": "0.001"}, "worst case"),
        ({approval.LIVE_SWITCH: "true"}, {}, "ANTHROPIC_API_KEY"),
    ],
)
def test_the_connection_test_needs_its_own_approval(
    plan: Planned, office: Desk, env: dict[str, str], flags: dict[str, Any], message: str
) -> None:
    office.environment(env)
    assert message in refusal(ask(plan, **flags))
    assert office.sent == 0
    assert not (plan[1].parent / probes.RESULTS_FILE).exists()


def test_paid_replies_are_not_stored_in_a_synced_folder(
    plan: Planned, office: Desk, monkeypatch: pytest.MonkeyPatch
) -> None:
    office.environment(ON)
    monkeypatch.setattr(cli, "synced_folder_warning", lambda _: "a synced folder")
    assert "must not be at risk" in refusal(ask(plan))
    assert office.sent == 0


def test_an_approved_connection_test_runs(plan: Planned, office: Desk) -> None:
    office.environment(ON)
    result = ask(plan)
    assert result.exit_code == 0, (result.output, result.exception)
    assert json.loads(result.stdout)["complete"]
    assert office.sent == 9  # eight calls and one look at the price list
    record = (plan[1].parent / probes.RESULTS_FILE).read_text(encoding="utf-8")
    assert not any(key in record for key in KEYS.values())


def test_planning_the_connection_test_calls_nothing(tmp_path: Path) -> None:
    args = ["models", "plan-probe", "--config", str(PILOT), "--model-lock", str(SET), "--out", str(tmp_path)]
    result = CliRunner().invoke(cli.app, args)
    assert result.exit_code == 0, (result.output, result.exception)
    planned = json.loads(result.stdout)
    assert (planned["calls"], planned["cap_microusd"]) == (12, 1_000_000)
    assert planned["probe_id"] == probes.load_plan(tmp_path / probes.PLAN_FILE, ROOT).id
