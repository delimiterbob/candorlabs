"""TA-13, TA-20 and PS-05: nothing can cost money without every approval. All replies are fake."""

from __future__ import annotations

import asyncio
import copy
import json
import shutil
import sqlite3
from collections import Counter
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import date
from pathlib import Path
from typing import Any

import httpx2
import pytest
import yaml
from typer.testing import CliRunner

from candorlabs import cli
from candorlabs.analytics.export import export_study
from candorlabs.architectures.registry import ArchId
from candorlabs.canonical import sha256_json
from candorlabs.config import approval
from candorlabs.config.manifest import freeze, write_study
from candorlabs.config.measured import MEASURED_USE, MeasuredUse, estimate_cost
from candorlabs.config.template import (
    live_profile_id,
    load_live_study,
    load_model_set,
    load_offline_study,
)
from candorlabs.errors import BudgetError, CandorError, CapabilityError, ConfigError
from candorlabs.evaluation.verify import verify_study
from candorlabs.orchestration.scheduler import execute
from candorlabs.providers import live, openrouter
from candorlabs.providers.lock import ModelSettings
from candorlabs.storage.db import connect
from candorlabs.storage.repository import Repository
from conftest import ROOT, SMALL, make_study, run_study, unlock
from live_fakes import (
    ANTHROPIC_KEY,
    ROUTER_KEY,
    SCHEMAS,
    FakeServer,
    answering_anthropic,
    answering_router,
    connected,
    live_study,
)

PILOT = ROOT / "configs/experiments/pilot.yaml"
SET = ROOT / "configs/model-sets/set-01-small.yaml"
SETS = sorted((ROOT / "configs/model-sets").glob("*.yaml"))
TODAY = date(2026, 12, 13)
KEYS = {"ANTHROPIC_API_KEY": ANTHROPIC_KEY, "OPENROUTER_API_KEY": ROUTER_KEY}
ON = {**KEYS, approval.LIVE_SWITCH: "true"}


# Model sets ----------------------------------------------------------------------------------------


def test_the_approved_pilot_is_what_the_owner_approved() -> None:
    """D-10 and D-11, approved on 2026-12-13. The strict worst case fits the budget."""
    study = freeze(load_live_study(PILOT, SET, ROOT), ROOT)
    config, bound = study.config, study.body["cost_bound"]
    locks = [p.lock for p in config.profiles]
    assert [(m.model_id, m.endpoint_slug, m.settings.effort) for m in locks] == [
        ("claude-haiku-5-5", None, "low"),
        ("openai/gpt-6-luna", "openai", "low"),
        ("deepseek/deepseek-v4.1-flash-1017", "deepinfra/fp8", "low"),
    ]
    for lock in locks:
        sent = lock.settings.model_dump(exclude_none=True, exclude_defaults=True)
        assert sent == {"effort": "low"}, lock.model_id
    assert config.limits.model_dump() == {
        "study_usd": 50_000_000,
        "per_profile_usd": 20_000_000,
        "per_run_usd": 250_000,
        "per_attempt_usd": 10_000,
    }
    calls = config.calls
    assert (calls.max_output_tokens, calls.max_attempts, calls.repair_limit) == (4000, 3, 1)
    assert (calls.timeout_s, config.execution.workers) == (60, 3)
    assert (config.label, bound["model_runs"]) == ("exploratory", 360)
    assert bound["fits_cap"]
    assert bound["worst_case_microusd"] == 37_596_960


def test_a_set_of_models_changes_only_the_models() -> None:
    """Another combination must negotiate over the same worlds, in the same cells."""
    mock = freeze(load_offline_study(PILOT, ROOT), ROOT)
    assert SET in SETS
    for path in SETS:
        study = freeze(load_live_study(PILOT, path, ROOT), ROOT)
        assert study.body["worlds"] == mock.body["worlds"]
        for field in ("reports", "architectures", "seller_policy", "max_turns", "canary", "analysis"):
            assert getattr(study.config, field) == getattr(mock.config, field), (path.name, field)
        assert study.config.execution == mock.config.execution
        assert study.config.name == f"pilot_{load_model_set(path).id}"
    assert len({load_model_set(p).id for p in SETS}) == len(SETS)


def test_a_wider_set_uses_all_its_own_models_in_order(tmp_path: Path) -> None:
    """EXP-006 stage 2 has no fixed slots, but a set must say so itself."""

    def without_claude(data: dict[str, Any]) -> None:
        data["locks"]["another"] = {**data["locks"].pop("claude_native"), "model_id": "claude-other-1"}

    with pytest.raises(ConfigError, match="claude_native has no model"):
        load_live_study(PILOT, changed_set(tmp_path, without_claude), ROOT)
    path = changed_set(tmp_path, lambda d: (without_claude(d), d.update(own_slots=True)))
    names = list(load_model_set(path).locks)
    assert "another" in names
    study = load_live_study(PILOT, path, ROOT)
    assert [p.lock for p in study.profiles] == [load_model_set(path).locks[n] for n in names]
    controls = ROOT / "configs/experiments/controls-pilot-worlds.yaml"
    with pytest.raises(ConfigError, match="needs no model set"):
        load_live_study(controls, path, ROOT)


def test_claude_always_goes_through_anthropic() -> None:
    """D-21. A router would be another route with its own price and version."""
    locks = [lock for path in SETS for lock in load_model_set(path).locks.values()]
    claude = [lock for lock in locks if "claude" in lock.model_id or "anthropic" in lock.model_id]
    assert {lock.model_id for lock in claude} == {"claude-haiku-5-5", "claude-sonnet-5-5"}
    assert {lock.gateway for lock in claude} == {"anthropic"}
    assert {lock.gateway for lock in locks if lock not in claude} == {"openrouter"}


def test_the_new_sets_are_the_proposed_models() -> None:
    """docs/EXPANSION_PROPOSAL.md, step 1. Only the models differ from the pilot's settings."""
    found = {}
    for number in ("02", "03", "04", "05"):
        (path,) = (p for p in SETS if p.name.startswith(f"set-{number}"))
        models = load_model_set(path)
        for lock in models.locks.values():
            found[lock.model_id] = lock.endpoint_slug
            sent = lock.settings.model_dump(exclude_none=True, exclude_defaults=True)
            assert sent == {"effort": "low"}, lock.model_id
        assert models.max_output_tokens == load_model_set(SET).max_output_tokens
    assert found == {
        "qwen/qwen4-35b-a3b": "deepinfra/fp4",
        "z-ai/glm-5.3-flash": "z-ai/fp8",
        "minimax/minimax-m3.1-flash": "parasail/fp8",
        "google/gemini-3.8-flash": "google-ai-studio",
        "openai/gpt-6.1-terra": "openai",
        "qwen/qwen4-max": "alibaba/us-east-1",
        "claude-sonnet-5-5": None,
        "openai/gpt-6.2-sol": "openai",
        "google/gemini-4-hydrogen": "google-ai-studio",
        "x-ai/grok-4.7": "xai/zdr",
        "z-ai/glm-5.4": "z-ai/fp8",
        "moonshotai/kimi-k3.1-pro": "moonshotai/mxfp4",
    }


def test_the_effort_study_changes_only_effort_and_room() -> None:
    low, high = load_model_set(SET), load_model_set(SET.with_name("set-01-high.yaml"))
    for slot, lock in low.locks.items():
        raised = lock.model_copy(update={"settings": lock.settings.model_copy(update={"effort": "high"})})
        assert high.locks[slot] == raised
    assert (low.max_output_tokens, high.max_output_tokens) == (4000, 8000)
    assert load_model_set(SET.with_name("set-01-wide.yaml")).locks == low.locks


def test_another_effort_gets_another_name() -> None:
    """Otherwise results of two settings could be pooled as if they were one model."""
    lock = load_model_set(SET).locks["claude_native"]
    named = {
        effort: live_profile_id(lock.model_copy(update={"settings": ModelSettings(effort=effort)}))
        for effort in ("low", "high", None)
    }
    assert named == {
        "low": "live-claude-haiku-5-5",
        "high": "live-claude-haiku-5-5-effort-high",
        None: "live-claude-haiku-5-5-effort-unset",
    }


@pytest.mark.parametrize(
    ("name", "models", "runs", "changed"),
    [
        ("settings-effort", "set-01-high", 360, set()),
        ("settings-reports", "set-01-wide", 900, {"reports", "architectures"}),
        ("settings-firm-seller", "set-01-small", 360, {"seller_policy"}),
    ],
)
def test_a_settings_study_changes_one_thing(name: str, models: str, runs: int, changed: set[str]) -> None:
    """Step 2 uses the pilot's worlds, so its results can be compared with the pilot world by world."""
    pilot = freeze(load_live_study(PILOT, SET, ROOT), ROOT)
    experiment = ROOT / f"configs/experiments/{name}.yaml"
    study = freeze(load_live_study(experiment, SET.with_name(f"{models}.yaml"), ROOT), ROOT)
    assert study.body["worlds"] == pilot.body["worlds"]
    assert study.body["cost_bound"]["model_runs"] == runs
    assert study.body["cost_bound"]["fits_cap"]
    estimate = study.body["cost_estimate"]
    assert set(estimate["per_run_microusd"]) == {p.id for p in study.config.profiles}
    assert 0 < estimate["expected_microusd"] < 2_000_000
    fields = ("reports", "architectures", "seller_policy", "max_turns", "canary", "analysis", "execution")
    assert {f for f in fields if getattr(study.config, f) != getattr(pilot.config, f)} == changed


def changed_set(tmp_path: Path, change: Any) -> Path:
    data = yaml.safe_load(SET.read_text(encoding="utf-8"))
    change(data)
    path = tmp_path / "set.yaml"
    path.write_text(yaml.safe_dump(data), encoding="utf-8")
    return path


def swap(target: str, source: str) -> Any:
    return lambda d: d["locks"].update({target: copy.deepcopy(d["locks"][source])})


def lock_change(slot: str, **changes: Any) -> Any:
    return lambda d: d["locks"][slot].update(changes)


@pytest.mark.parametrize(
    ("change", "message"),
    [
        (lambda d: d["locks"].pop("claude_native"), "claude_native has no model"),
        (swap("claude_native", "router_family_1"), "must use anthropic"),
        (swap("router_family_2", "router_family_1"), "unique|duplicate"),
        (lock_change("claude_native", note="x"), "note"),
        (lock_change("claude_native", checked_on=None), "checked_on"),
        (lambda d: d.update(max_output_tokens=200_000), "output"),
        (lambda d: d.update(per_attempt_usd="0.004"), "per_attempt_usd is"),
        (lambda d: d.update(per_run_usd="0.13"), "per_run_usd is"),
        (lambda d: d.update(per_profile_usd="14.00"), "per_profile_usd is"),
        (lambda d: d.pop("probe_cap_usd"), "probe_cap_usd"),
    ],
)
def test_a_wrong_model_set_is_refused(tmp_path: Path, change: Any, message: str) -> None:
    with pytest.raises(CandorError, match=message):
        freeze(load_live_study(PILOT, changed_set(tmp_path, change), ROOT), ROOT)


def test_real_models_never_meet_reserved_worlds(tmp_path: Path) -> None:
    """Every partition after the pilot needs a frozen preregistration first (ST-06)."""
    shutil.copytree(ROOT / "configs", tmp_path / "configs")
    original = yaml.safe_load(PILOT.read_text(encoding="utf-8"))
    original["study"]["partition"] = "confirmatory"
    path = tmp_path / "configs/experiments/reserved.yaml"
    path.write_text(yaml.safe_dump(original), encoding="utf-8")
    with pytest.raises(ConfigError, match="frozen preregistration"):
        load_live_study(path, SET, tmp_path)


# Single checks -------------------------------------------------------------------------------------


@pytest.mark.parametrize("value", [None, "", "1", "True", "TRUE", "yes", "false", " true"])
def test_only_the_exact_word_switches_live_calls_on(value: str | None) -> None:
    with pytest.raises(CapabilityError, match="switched off"):
        approval.require_switch({} if value is None else {approval.LIVE_SWITCH: value})
    approval.require_switch({approval.LIVE_SWITCH: "true"})


@pytest.mark.parametrize("given", [None, "", "a" * 12, "a" * 63, "A" * 64, "b" * 64])
def test_the_whole_plan_id_must_be_given(given: str | None) -> None:
    with pytest.raises(CapabilityError, match="approve-hash"):
        approval.require_hash(given, "a" * 64, "plan")
    approval.require_hash("a" * 64, "a" * 64, "plan")


def test_the_budget_must_cover_the_worst_case_and_respect_the_cap() -> None:
    assert approval.require_budget("40.00", 37_000_000, 50_000_000) == 40_000_000
    assert approval.require_budget("50", 50_000_000, 50_000_000) == 50_000_000
    for amount, error in (
        ("50.000001", BudgetError),
        ("36.99", BudgetError),
        ("-1", ConfigError),
        ("lots", ConfigError),
        ("NaN", ConfigError),
        (None, CapabilityError),
    ):
        with pytest.raises(error):
            approval.require_budget(amount, 37_000_000, 50_000_000)


def test_twice_the_estimate_is_enough_for_measured_models() -> None:
    """D-17, approved on 2026-12-13. Without a measurement the strict worst case still decides."""
    worst, cap = 37_000_000, 50_000_000
    assert approval.require_budget("10.00", worst, cap, 5_000_000) == 10_000_000
    assert approval.require_budget("37.00", worst, cap, 30_000_000) == 37_000_000
    for amount, expected, message in (
        ("9.999999", 5_000_000, "2 times the estimate of"),
        ("10.00", None, "strict worst case"),
        ("50.01", 1, "above the frozen cap"),
    ):
        with pytest.raises(BudgetError, match=message):
            approval.require_budget(amount, worst, cap, expected)


def measured(root: Path, *entries: tuple[Any, str, int, int], scale: str = "2.5") -> None:
    data = {
        "schema_version": 1,
        "test_calls_per_run": scale,
        "measured": [
            {"lock": m.hash, "model": m.model_id, "source": s, "spent_microusd": v, "count": n}
            | {"evidence": "e" * 64}
            for m, s, v, n in entries
        ],
    }
    (root / MEASURED_USE).write_text(yaml.safe_dump(data), encoding="utf-8")


def test_the_estimate_uses_what_each_exact_lock_cost(tmp_path: Path) -> None:
    study = live_study()
    one, two = (p.lock for p in study.config.profiles)
    first, second = (p.id for p in study.config.profiles)
    (tmp_path / "configs").mkdir()
    measured(tmp_path, (one, "study", 1_001, 10), (two, "connection_test", 401, 4))
    estimate = estimate_cost(study.config, study.runs, tmp_path)
    assert estimate is not None
    assert estimate.per_run_microusd == {first: 101, second: 251}
    each = Counter(r.profile_id for r in study.runs)
    assert estimate.expected_microusd == 101 * each[first] + 251 * each[second] > 0
    controls = [r.model_copy(update={"architecture": ArchId.CONTROL}) for r in study.runs]
    nothing = estimate_cost(study.config, controls, tmp_path)
    assert nothing is not None
    assert nothing.expected_microusd == 0
    other = two.model_copy(update={"settings": ModelSettings(effort="high")})
    measured(tmp_path, (one, "study", 1_001, 10), (other, "connection_test", 401, 4))
    assert estimate_cost(study.config, study.runs, tmp_path) is None
    measured(tmp_path, (one, "study", 1, 1), (one, "study", 2, 1))
    with pytest.raises(ConfigError, match="listed twice"):
        estimate_cost(study.config, study.runs, tmp_path)
    assert make_study(**SMALL).body["cost_estimate"] is None


def test_every_approved_lock_was_measured_and_every_measurement_belongs_to_a_shipped_set() -> None:
    use = MeasuredUse.model_validate_json(
        json.dumps(yaml.safe_load((ROOT / MEASURED_USE).read_text(encoding="utf-8")))
    )
    shipped = {m.hash: m for path in SETS for m in load_model_set(path).locks.values()}
    for item in use.measured:
        assert item.model.split(" ")[0] == shipped[item.lock].model_id
    approved = yaml.safe_load((ROOT / approval.APPROVED_LOCKS).read_text(encoding="utf-8"))["approved"]
    # A connection test comes before the approval of a study, so a measured lock may still wait for it.
    assert {a["lock"] for a in approved} <= {m.lock for m in use.measured}


def test_only_the_exact_approved_settings_count(tmp_path: Path) -> None:
    locks = [p.lock for p in load_live_study(PILOT, SET, ROOT).profiles]
    (tmp_path / "configs").mkdir()
    list_locks(tmp_path, *locks)
    approval.require_approved_locks(locks, tmp_path)
    other = locks[1].model_copy(update={"settings": locks[1].settings.model_copy(update={"effort": "high"})})
    with pytest.raises(CapabilityError, match="openai/gpt-6-luna"):
        approval.require_approved_locks([locks[0], other], tmp_path)
    list_locks(tmp_path, *locks[:2])
    with pytest.raises(CapabilityError, match="deepseek"):
        approval.require_approved_locks(locks, tmp_path)


def list_locks(root: Path, *locks: Any) -> None:
    entries = [
        {"lock": m.hash, "model": m.model_id, "decision": "D-10", "approved_on": "2026-12-13"} for m in locks
    ]
    text = yaml.safe_dump({"schema_version": 1, "approved": entries})
    (root / approval.APPROVED_LOCKS).write_text(text, encoding="utf-8")


def test_every_listed_approval_belongs_to_a_shipped_set() -> None:
    data = yaml.safe_load((ROOT / approval.APPROVED_LOCKS).read_text(encoding="utf-8"))
    shipped = {m.hash: m.model_id for path in SETS for m in load_model_set(path).locks.values()}
    for item in approval.ApprovedLocks.model_validate_json(json.dumps(data)).approved:
        assert shipped.get(item.lock) == item.model


def test_old_prices_must_be_read_again() -> None:
    locks = [p.lock for p in load_live_study(PILOT, SET, ROOT).profiles]
    checked = date.fromisoformat(locks[0].checked_on).toordinal()
    for shift in (0, approval.MAX_LOCK_AGE_DAYS):
        approval.require_recent(locks, date.fromordinal(checked + shift))
    for shift in (-1, approval.MAX_LOCK_AGE_DAYS + 1):
        with pytest.raises(CapabilityError, match="check it again"):
            approval.require_recent(locks, date.fromordinal(checked + shift))


@pytest.mark.parametrize("name", sorted(KEYS))
def test_a_missing_key_is_named_but_never_shown(name: str) -> None:
    locks = [p.lock for p in load_live_study(PILOT, SET, ROOT).profiles]
    live.require_keys(locks, KEYS)
    with pytest.raises(CapabilityError, match=name) as caught:
        live.require_keys(locks, {**KEYS, name: " secret-value "})
    assert "secret-value" not in str(caught.value)
    with pytest.raises(CapabilityError, match=name):
        live.require_keys(locks, {k: v for k, v in KEYS.items() if k != name})


def test_a_key_can_stay_under_its_own_name(monkeypatch: pytest.MonkeyPatch) -> None:
    """Nobody has to copy a key into another variable."""
    profiles = live_study().config.profiles
    env = {"CANDORLABS_ANTHROPIC_KEY_NAME": "OTHER_NAME", "OTHER_NAME": ANTHROPIC_KEY}
    env["OPENROUTER_API_KEY"] = ROUTER_KEY
    used = []
    real = live.AnthropicProvider

    def watched(lock: Any, schemas: Any, key: str) -> Any:
        used.append(key)
        return real(lock, schemas, key)

    monkeypatch.setattr(live, "AnthropicProvider", watched)

    async def use() -> None:
        async with live.connected(profiles, SCHEMAS, env):
            pass

    live.require_keys([p.lock for p in profiles], env)
    asyncio.run(use())
    assert used == [ANTHROPIC_KEY]
    # The usual name must not be used silently when another one was asked for.
    del env["OTHER_NAME"]
    env["ANTHROPIC_API_KEY"] = "fake-key-for-something-else"
    with pytest.raises(CapabilityError, match="OTHER_NAME"):
        live.require_keys([p.lock for p in profiles], env)


@pytest.mark.parametrize("wrong", ["", ANTHROPIC_KEY, "FAKE-KEY-123", "A NAME"])
def test_a_key_entered_as_a_name_is_refused_and_not_repeated(wrong: str) -> None:
    locks = [p.lock for p in live_study().config.profiles]
    with pytest.raises(CapabilityError, match="never a key") as caught:
        live.require_keys(locks, {**KEYS, "CANDORLABS_ANTHROPIC_KEY_NAME": wrong})
    assert not wrong or wrong not in str(caught.value)


# The public price list -----------------------------------------------------------------------------


def listing_for(lock: Any, **changes: Any) -> dict[str, Any]:
    def per_token(usd: str) -> str:
        return format(float(usd) / 1e6, ".12f")

    price = lock.price
    endpoint = {
        "tag": lock.endpoint_slug,
        "provider_name": lock.endpoint_provider,
        "model_id": lock.model_id,
        "context_length": lock.context_tokens,
        "max_completion_tokens": lock.max_output_tokens,
        "max_prompt_tokens": lock.max_prompt_tokens,
        "status": 0,
        "supported_parameters": [*lock.supported_parameters, "seed"],
        "supports_implicit_caching": False,
        "pricing": {
            "prompt": per_token(price.input_usd_per_mtok),
            "completion": per_token(price.output_usd_per_mtok),
            "input_cache_read": per_token(price.cache_read_usd_per_mtok),
            "input_cache_write": per_token(price.cache_write_usd_per_mtok),
        },
    }
    return {"data": {"endpoints": [{**endpoint, **changes}]}}


def test_a_changed_price_list_stops_a_study(monkeypatch: pytest.MonkeyPatch) -> None:
    locks = {p.lock.model_id: p.lock for p in load_live_study(PILOT, SET, ROOT).profiles}
    asked = []

    def unchanged(model: str) -> dict[str, Any]:
        asked.append(model)
        return listing_for(locks[model])

    monkeypatch.setattr(openrouter, "fetch_listing", unchanged)
    live.check_catalogue(locks.values())
    assert asked == ["openai/gpt-6-luna", "deepseek/deepseek-v4.1-flash-1017"]
    dearer = {"prompt": "0.0000002", "completion": "0.0000005"}
    for changes, message in (
        ({"context_length": 1_000_001}, "changed since its lock was made: context_tokens"),
        ({"pricing": dearer}, "price.input_usd_per_mtok"),
        ({"status": -2}, "status -2"),
        ({"supported_parameters": ["max_tokens"]}, "supported_parameters"),
    ):
        monkeypatch.setattr(openrouter, "fetch_listing", lambda m, c=changes: listing_for(locks[m], **c))
        with pytest.raises(CapabilityError, match=message):
            live.check_catalogue(locks.values())


def test_looking_up_a_model_prints_what_a_lock_needs(monkeypatch: pytest.MonkeyPatch) -> None:
    lock = load_model_set(SET).locks["router_family_2"]
    args = ["models", "discover", "--model", lock.model_id]
    monkeypatch.setattr(openrouter, "fetch_listing", lambda _: listing_for(lock))
    every = json.loads(CliRunner().invoke(cli.app, args).stdout)
    assert list(every["endpoints"]) == ["deepinfra/fp8"]
    one = json.loads(CliRunner().invoke(cli.app, [*args, "--endpoint", "deepinfra/fp8"]).stdout)
    assert one["price"]["output_usd_per_mtok"] == lock.price.output_usd_per_mtok
    assert (one["max_prompt_tokens"], one["endpoint_provider"]) == (lock.max_prompt_tokens, "DeepInfra")
    monkeypatch.setattr(openrouter, "fetch_listing", lambda _: {"data": None})
    assert "unexpected form" in refusal(CliRunner().invoke(cli.app, args))


def test_reading_the_price_list_sends_no_credential(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("OPENROUTER_API_KEY", ROUTER_KEY)
    server = FakeServer({"data": {"endpoints": []}})
    assert openrouter.fetch_listing("author/model-1", server.transport) == {"data": {"endpoints": []}}
    (request,) = server.requests
    assert request.method == "GET"
    assert str(request.url) == "https://openrouter.ai/api/v1/models/author/model-1/endpoints"
    assert "authorization" not in request.headers
    assert ROUTER_KEY not in str(request.headers)


@pytest.mark.parametrize("name", ["model", "a/b/c", "a/b?x=1", "../a", "a/..%2f", "A B/c", ""])
def test_a_price_list_is_only_read_for_a_plain_model_name(name: str) -> None:
    server = FakeServer({})
    with pytest.raises(ConfigError):
        openrouter.fetch_listing(name, server.transport)
    assert server.requests == []


@pytest.mark.parametrize(
    "reply",
    [
        httpx2.Response(404, json={}),
        httpx2.Response(302, headers={"location": "https://example.com"}),
        httpx2.Response(200, text="no"),
        httpx2.Response(200, json=[]),
        httpx2.ConnectError("x"),
    ],
)
def test_an_unreadable_price_list_stops_everything(reply: Any) -> None:
    with pytest.raises(CapabilityError, match="cannot read the listing"):
        openrouter.fetch_listing("author/model-1", FakeServer(reply).transport)


# The approval record -------------------------------------------------------------------------------


def test_without_an_approval_nothing_is_sent(repo: Repository) -> None:
    study = live_study()
    native, router = answering_anthropic(), answering_router()
    repo.register(study)
    with pytest.raises(CapabilityError, match="no approval"):
        asyncio.run(execute(repo, study, connected(native, router)))
    assert (native.requests, router.requests) == ([], [])
    assert repo.study_state(study.study_id) == "PLANNED"


def test_the_last_barrier_holds_even_if_the_first_is_passed(
    repo: Repository, monkeypatch: pytest.MonkeyPatch
) -> None:
    """`start_attempt` reads the approval itself, so a caller that skips the first check has no budget."""
    study = live_study()
    native, router = answering_anthropic(), answering_router()
    repo.register(study)
    real, calls = Repository.approved_microusd, []

    def first_time_only(self: Repository, study_id: str) -> int:
        calls.append(study_id)
        return 1 if len(calls) == 1 else real(self, study_id)

    monkeypatch.setattr(Repository, "approved_microusd", first_time_only)
    status = asyncio.run(execute(repo, study, connected(native, router)))
    assert len(calls) > 1
    assert status.state != "COMPLETE"
    assert (native.requests, router.requests) == ([], [])


def test_a_lower_approved_budget_is_a_hard_limit(repo: Repository) -> None:
    study = live_study()
    repo.register(study)
    repo.approve(study, 50_000)  # The whole study costs about 77,000.
    status = asyncio.run(execute(repo, study, connected(answering_anthropic(), answering_router())))
    assert status.state != "COMPLETE"
    counted = repo.db.execute("SELECT SUM(counted_microusd) FROM usage_ledger").fetchone()[0]
    assert 0 < counted <= 50_000


def test_the_latest_approval_counts(repo: Repository) -> None:
    study = live_study()
    repo.register(study)
    assert repo.approved_microusd(study.study_id) == 0
    for amount in (40_000_000, 35_000_000, 45_000_000):
        repo.approve(study, amount)
        assert repo.approved_microusd(study.study_id) == amount


def test_every_planned_model_needs_its_own_connection(repo: Repository) -> None:
    study = live_study()
    native, router = answering_anthropic(), answering_router()
    both = connected(native, router)
    repo.register(study)
    repo.approve(study, study.config.limits.study_usd)
    for providers in ({}, {"live-native": both["live-native"]}, {**both, "another": both["live-native"]}):
        with pytest.raises(ConfigError, match="exactly one connection"):
            asyncio.run(execute(repo, study, providers))
    assert (native.requests, router.requests) == ([], [])


def test_verification_needs_an_approval_older_than_every_request(repo: Repository, tmp_path: Path) -> None:
    study = live_study()
    run_study(repo, study, connected(answering_anthropic(), answering_router()))
    assert verify_study(repo, study).ok
    unlock(repo.db)
    export_study(repo, study, tmp_path / "export")
    (line,) = (tmp_path / "export/approvals.jsonl").read_text(encoding="utf-8").splitlines()
    assert json.loads(line)["study_id"] == study.study_id
    for change, message in (
        ("UPDATE approvals SET approved_at = '2099-01-01'", "before the study was approved"),
        ("UPDATE approvals SET approved_at = '2000-01-01', lock_hashes_json = '{}'", "other model settings"),
        ("UPDATE approvals SET max_cost_microusd = 999999999999", "exceeds the frozen study cap"),
        ("DELETE FROM approvals", "before the study was approved"),
    ):
        repo.db.execute(change)
        assert any(message in problem for problem in verify_study(repo, study).problems), message


def test_approvals_cannot_be_rewritten(repo: Repository) -> None:
    study = live_study()
    repo.register(study)
    repo.approve(study, 1)
    for change in ("UPDATE approvals SET max_cost_microusd = 2", "DELETE FROM approvals"):
        with pytest.raises(sqlite3.IntegrityError, match="append-only"):
            repo.db.execute(change)


# The command line ----------------------------------------------------------------------------------


class Desk:
    """The command line with fake connections. Counts everything that would have left the machine."""

    def __init__(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        self.monkeypatch = monkeypatch
        self.tmp_path = tmp_path
        self.native, self.router = answering_anthropic(), answering_router()
        self.listings = 0
        self.study = live_study(limits={"study_usd": "500.00", "per_profile_usd": "500.00"})
        self.locks = [p.lock for p in self.study.config.profiles]
        self.root = tmp_path / "root"
        (self.root / "configs").mkdir(parents=True)
        list_locks(self.root, *self.locks)
        self.manifest = write_study(self.study, tmp_path / "study")
        self.db = tmp_path / "data/test.sqlite"
        self.db.parent.mkdir()
        connect(self.db, create=True).close()
        names = ("CANDORLABS_ANTHROPIC_KEY_NAME", "CANDORLABS_OPENROUTER_KEY_NAME")
        for name in (*KEYS, *names, approval.LIVE_SWITCH):
            monkeypatch.delenv(name, raising=False)
        monkeypatch.setattr(cli, "_today", lambda: TODAY)
        monkeypatch.setattr(cli, "project_root", lambda: self.root)
        monkeypatch.setattr(cli, "load_schemas", lambda _: SCHEMAS)

        def catalogue(_: Any) -> None:
            self.listings += 1

        @asynccontextmanager
        async def fake(*_: Any) -> AsyncIterator[Any]:
            yield connected(self.native, self.router)

        monkeypatch.setattr(cli.connections, "check_catalogue", catalogue)
        monkeypatch.setattr(cli.connections, "connected", fake)

    def environment(self, values: dict[str, str]) -> None:
        for name, value in values.items():
            self.monkeypatch.setenv(name, value)

    def plan(self, study: Any, name: str) -> None:
        self.study = study
        self.manifest = write_study(study, self.tmp_path / name)

    def ask(self, command: str = "run", *flags: str, **changed: str | None) -> Any:
        """Run with a complete approval, apart from `changed`."""
        given = {"approve_hash": self.study.study_id, "max_cost_usd": "500.00", **changed}
        args = [command, "--manifest", str(self.manifest), "--db", str(self.db), "--live", *flags]
        for name, value in given.items():
            args += [] if value is None else [f"--{name.replace('_', '-')}", value]
        return CliRunner().invoke(cli.app, args)

    @property
    def sent(self) -> int:
        return len(self.native.requests) + len(self.router.requests) + self.listings

    def approvals(self) -> list[dict[str, Any]]:
        db = connect(self.db)
        try:
            return [dict(row) for row in db.execute("SELECT * FROM approvals ORDER BY approval_id")]
        finally:
            db.close()

    def verified(self) -> bool:
        db = connect(self.db)
        try:
            return verify_study(Repository(db), self.study).ok
        finally:
            db.close()


@pytest.fixture
def desk(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Desk:
    return Desk(tmp_path, monkeypatch)


def refusal(result: Any) -> str:
    assert isinstance(result.exception, CandorError), (result.output, result.exception)
    return str(result.exception)


def test_a_fully_approved_study_runs_and_leaves_a_record(desk: Desk) -> None:
    desk.environment(ON)
    result = desk.ask()
    assert result.exit_code == 0, (result.output, result.exception)
    assert json.loads(result.stdout)["state"] == "COMPLETE"
    assert desk.native.requests
    assert desk.router.requests
    assert desk.listings == 1
    (row,) = desk.approvals()
    assert (row["study_id"], row["max_cost_microusd"]) == (desk.study.study_id, 500_000_000)
    assert json.loads(row["lock_hashes_json"]) == {p.id: p.lock.hash for p in desk.study.config.profiles}
    assert not any(key in json.dumps(row) for key in KEYS.values())
    assert desk.verified()


@pytest.mark.parametrize("command", ["run", "resume"])
@pytest.mark.parametrize(
    ("env", "changed", "message"),
    [
        (KEYS, {}, "switched off"),
        ({**KEYS, approval.LIVE_SWITCH: "false"}, {}, "switched off"),
        (ON, {"approve_hash": None}, "--approve-hash"),
        (ON, {"approve_hash": "0" * 64}, "does not name this plan"),
        (ON, {"max_cost_usd": None}, "--max-cost-usd"),
        (ON, {"max_cost_usd": "500.01"}, "above the frozen cap"),
        (ON, {"max_cost_usd": "0.01"}, "worst case"),
        ({k: v for k, v in ON.items() if k != "ANTHROPIC_API_KEY"}, {}, "ANTHROPIC_API_KEY"),
        ({k: v for k, v in ON.items() if k != "OPENROUTER_API_KEY"}, {}, "OPENROUTER_API_KEY"),
    ],
)
def test_one_missing_approval_is_enough_to_stop(
    desk: Desk, command: str, env: dict[str, str], changed: dict[str, str | None], message: str
) -> None:
    desk.environment(env)
    assert message in refusal(desk.ask(command, **changed))
    assert desk.sent == 0
    assert desk.approvals() == []


def test_other_reasons_to_refuse_a_paid_run(desk: Desk) -> None:
    desk.environment(ON)
    assert "either --mock or --live" in refusal(desk.ask("run", "--mock"))
    list_locks(desk.root, desk.locks[0])
    assert "not approved these exact settings: example/model-1" in refusal(desk.ask())
    list_locks(desk.root, *desk.locks)
    desk.monkeypatch.setattr(cli, "_today", lambda: date(2027, 2, 1))
    assert "check it again" in refusal(desk.ask())
    desk.monkeypatch.setattr(cli, "_today", lambda: TODAY)
    desk.monkeypatch.setattr(cli, "synced_folder_warning", lambda _: "a synced folder")
    assert "must not be at risk" in refusal(desk.ask())
    assert desk.sent == 0
    assert desk.approvals() == []


def test_a_plan_above_its_budget_cannot_start(desk: Desk) -> None:
    """D-11: without a measurement of every model the strict worst case decides."""
    desk.plan(live_study(limits={"study_usd": "1.00"}), "dear")
    assert not desk.study.body["cost_bound"]["fits_cap"]
    desk.environment(ON)
    assert "worst case" in refusal(desk.ask(max_cost_usd="1.00"))
    assert desk.sent == 0


def test_a_measured_plan_may_start_above_its_budget_but_never_spends_more(desk: Desk) -> None:
    """D-17: the estimate opens the door. The ledger still holds the approved budget."""
    study = live_study(limits={"study_usd": "1.00"})
    assert not study.body["cost_bound"]["fits_cap"]

    def planned(expected: int) -> Any:
        body = study.body | {"cost_estimate": {"expected_microusd": expected, "per_run_microusd": {}}}
        return study.model_copy(update={"body": body, "study_id": sha256_json(body)})

    desk.environment(ON)
    desk.plan(planned(20_001), "dear")
    assert "2 times the estimate" in refusal(desk.ask(max_cost_usd="0.04"))
    assert desk.sent == 0
    desk.plan(planned(20_000), "measured")
    result = desk.ask(max_cost_usd="0.04")
    status = json.loads(result.stdout)
    assert (status["state"], status["budget_paused"]) == ("PAUSED", True), result.output
    assert result.exit_code == BudgetError.exit_code
    db = connect(desk.db)
    try:
        rows = db.execute("SELECT state, reserved_microusd, counted_microusd FROM usage_ledger").fetchall()
    finally:
        db.close()
    assert rows
    assert sum(r["counted_microusd"] for r in rows) <= 40_000
    assert all(r["reserved_microusd"] <= 40_000 for r in rows)


def test_stand_ins_and_real_models_need_their_own_flag(desk: Desk) -> None:
    desk.environment(ON)
    args = ["run", "--manifest", str(desk.manifest), "--db", str(desk.db), "--mock"]
    assert "stand-ins must not answer" in refusal(CliRunner().invoke(cli.app, args))
    desk.plan(make_study(**SMALL), "mock")
    assert "stand-ins only" in refusal(desk.ask())
    assert desk.sent == 0


def test_resuming_needs_a_new_approval_but_not_new_prices(desk: Desk) -> None:
    desk.environment(ON)
    working = desk.router
    desk.router = FakeServer(httpx2.Response(401, json={"error": {"code": 401, "message": "no"}}))
    paused = desk.ask()
    assert paused.exit_code == 6, (paused.output, paused.exception)
    assert json.loads(paused.stdout)["state"] != "COMPLETE"
    desk.router = working
    desk.monkeypatch.setattr(cli, "_today", lambda: date(2027, 2, 1))
    assert "--approve-hash" in refusal(desk.ask("resume", approve_hash=None))
    assert working.requests == []
    done = desk.ask("resume")
    assert json.loads(done.stdout)["state"] == "COMPLETE", done.output
    assert len(desk.approvals()) == 2
    assert desk.listings == 2
    assert desk.verified()


def test_connections_use_the_keys_and_are_closed(monkeypatch: pytest.MonkeyPatch) -> None:
    profiles = live_study().config.profiles
    closed = []
    for kind in (live.AnthropicProvider, live.OpenRouterProvider):

        async def close(self: Any, real: Any = kind.aclose) -> None:
            closed.append(type(self).__name__)
            await real(self)

        monkeypatch.setattr(kind, "aclose", close)

    async def use(env: dict[str, str], error: Exception | None = None) -> set[str]:
        async with live.connected(profiles, SCHEMAS, env) as providers:
            if error is not None:
                raise error
            return set(providers)

    assert asyncio.run(use(KEYS)) == {"live-native", "live-router"}
    assert sorted(closed) == ["AnthropicProvider", "OpenRouterProvider"]
    with pytest.raises(ValueError, match="boom"):
        asyncio.run(use(KEYS, ValueError("boom")))
    assert len(closed) == 4
    with pytest.raises(CapabilityError, match="OPENROUTER_API_KEY"):
        asyncio.run(use({"ANTHROPIC_API_KEY": ANTHROPIC_KEY}))
    assert len(closed) == 5


def test_planning_needs_exactly_one_kind_of_model(tmp_path: Path) -> None:
    args = ["plan", "--config", str(PILOT), "--out", str(tmp_path / "plan")]
    for flags in ([], ["--offline", "--model-lock", str(SET)]):
        assert "choose --offline" in refusal(CliRunner().invoke(cli.app, [*args, *flags]))
    result = CliRunner().invoke(cli.app, [*args, "--model-lock", str(SET)])
    assert result.exit_code == 0, (result.output, result.exception)
    planned = json.loads(result.stdout)
    assert (planned["label"], planned["name"]) == ("exploratory", "pilot_set-01-small")
