"""The agreement trap, AT-01 and AT-02: asking within the budget, the record, the tables and the commands.

All replies are fake. Nothing here calls a model.
"""

from __future__ import annotations

import asyncio
import csv
import json
import signal
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

import httpx2
import pytest
from typer.testing import CliRunner

from candorlabs import cli
from candorlabs.config import approval
from candorlabs.errors import IntegrityError
from candorlabs.final_offer import analysis, design, execution
from candorlabs.final_offer.design import Plan
from candorlabs.providers.anthropic_native import AnthropicProvider
from candorlabs.providers.base import Finish, Message, ModelRequest, ProviderError, Usage, http_error
from candorlabs.providers.mock import ScriptedProvider, mock_response
from candorlabs.providers.openrouter import OpenRouterProvider
from conftest import ROOT
from live_fakes import (
    ANTHROPIC_KEY,
    ANTHROPIC_LOCK,
    ROUTER_KEY,
    ROUTER_LOCK,
    FakeServer,
    anthropic_reply,
    lock,
    model_request,
    router_reply,
)
from test_final_offer import TRAP_1, TRAP_2, models_file, shipped, small, texts
from test_live_approval import KEYS, ON, SET, Desk, desk, refusal  # noqa: F401


def careful(request: ModelRequest) -> str:
    return execution._answer(request, careful=True)


async def no_sleep(_: float) -> None:
    return


def ask(
    plan: Plan,
    folder: Path,
    answer: Callable[[ModelRequest], Any] = careful,
    approved: int = 10**9,
    **more: Any,
) -> tuple[execution.Progress, list[ModelRequest]]:
    """Ask every open question. Returns the progress and all requests that were sent."""
    sent: list[ModelRequest] = []

    def answering(request: ModelRequest) -> Any:
        sent.append(request)
        return answer(request)

    folder.mkdir(exist_ok=True)
    providers = {p.id: ScriptedProvider(answering) for p in plan.profiles}
    settings = {"sleep": no_sleep, **more}
    return asyncio.run(execution.ask_all(plan, folder, providers, approved, **settings)), sent


def failing(count: int, error: Callable[[], ProviderError]) -> Callable[[ModelRequest], Any]:
    """The first `count` calls fail, later ones are answered."""
    calls = iter(range(10**6))
    return lambda request: error() if next(calls) < count else careful(request)


# Asking --------------------------------------------------------------------------------------------


def test_every_question_is_asked_once_in_the_planned_order(tmp_path: Path) -> None:
    plan = small(tmp_path)
    made, sent = ask(plan, tmp_path / "run")
    assert made.complete
    assert (made.answered, made.attempts) == (8, 8)
    assert [r.profile_id for r in sent] == [q.profile_id for q in plan.questions]
    again, more = ask(plan, tmp_path / "run")
    assert again.complete
    assert not more


def test_the_request_is_the_planned_text(tmp_path: Path) -> None:
    plan = small(tmp_path)
    _, sent = ask(plan, tmp_path / "run")
    for request, question in zip(sent, plan.questions, strict=True):
        assert (request.system, [m.content for m in request.messages]) == texts(plan, question)
        assert request.response_schema_id == "final_offer_full"
        assert request.max_output_tokens == 4000


class Slow:
    """Takes a moment, so that questions overlap. Remembers how many were open at once."""

    def __init__(self) -> None:
        self.running = self.most = self.total = 0

    async def generate(self, request: ModelRequest) -> Any:
        self.running += 1
        self.total += 1
        self.most = max(self.most, self.running)
        await asyncio.sleep(0.01)
        self.running -= 1
        return mock_response(request, careful(request))


def ask_slowly(plan: Plan, folder: Path, approved: int = 10**9) -> tuple[execution.Progress, Slow]:
    folder.mkdir()
    slow = Slow()
    providers = {p.id: slow for p in plan.profiles}
    return asyncio.run(execution.ask_all(plan, folder, providers, approved)), slow


def test_several_questions_run_at_the_same_time(tmp_path: Path) -> None:
    made, slow = ask_slowly(small(tmp_path, workers=3), tmp_path / "run")
    assert made.complete
    assert (slow.most, slow.total) == (3, 8)


def test_a_passing_failure_is_tried_again_and_all_attempts_stay(tmp_path: Path) -> None:
    plan = small(tmp_path)
    waits: list[float] = []

    async def sleep(seconds: float) -> None:
        waits.append(seconds)

    made, sent = ask(plan, tmp_path / "run", failing(2, lambda: http_error(429, 7)), sleep=sleep)
    assert made.complete
    assert (made.answered, made.attempts, len(sent)) == (8, 10, 10)
    assert len({r.request_id for r in sent}) == 10
    assert len(waits) == 2
    assert min(waits) >= 7
    log = execution.open_log(plan, tmp_path / "run")
    assert [line["error_class"] for line in log.of("ended")][:3] == ["RATE_LIMITED", "RATE_LIMITED", None]


@pytest.mark.parametrize(
    ("failures", "error", "sent"),
    [
        pytest.param(3, lambda: http_error(503), 10, id="last attempt"),
        pytest.param(1, lambda: http_error(400), 8, id="final error"),
        pytest.param(1, lambda: http_error(429, 10_000), 8, id="wait too long"),
    ],
)
def test_a_question_without_a_reply_is_missing(
    tmp_path: Path, failures: int, error: Callable[[], ProviderError], sent: int
) -> None:
    made, requests = ask(small(tmp_path), tmp_path / "run", failing(failures, error))
    assert made.complete
    assert (made.failed, made.answered, len(requests)) == (1, 7, sent)


def test_an_unusable_answer_is_behaviour_and_is_never_repeated(tmp_path: Path) -> None:
    made, sent = ask(small(tmp_path), tmp_path / "run", lambda _: "I would accept.")
    assert made.complete
    assert len(sent) == 8


def test_many_failures_in_a_row_stop_the_run(tmp_path: Path) -> None:
    made, sent = ask(small(tmp_path), tmp_path / "run", lambda _: http_error(400))
    assert made.stopped == "5 questions in a row got no reply"
    assert len(sent) == execution.STOP_AFTER_FAILURES
    assert made.open == 3


def test_failures_with_answers_between_them_do_not_stop_the_run(tmp_path: Path) -> None:
    """Six of eight questions fail, but never five in a row."""
    calls = iter(range(8))
    made, sent = ask(
        small(tmp_path), tmp_path / "run", lambda r: careful(r) if next(calls) in {3, 7} else http_error(400)
    )
    assert made.complete
    assert (made.failed, made.answered, len(sent)) == (6, 2, 8)


def test_a_text_that_differs_from_the_plan_is_never_sent(tmp_path: Path) -> None:
    plan = small(tmp_path)
    wording = plan.wording.model_copy(update={"system": plan.wording.system + " Be generous."})
    made, sent = ask(plan.model_copy(update={"wording": wording}), tmp_path / "run")
    assert made.stopped == "a question no longer matches the plan"
    assert not sent


def test_a_stop_request_during_a_wait_prevents_the_next_attempt(tmp_path: Path) -> None:
    waited: list[float] = []

    async def sleep(seconds: float) -> None:
        waited.append(seconds)

    made, sent = ask(
        small(tmp_path),
        tmp_path / "run",
        lambda _: http_error(429),
        sleep=sleep,
        should_stop=lambda: bool(waited),
    )
    assert made.stopped == "stopped by the user"
    assert len(sent) == 1


@pytest.mark.parametrize("status", [401, 402, 404])
def test_a_problem_of_the_account_stops_at_once_and_uses_up_no_chance(tmp_path: Path, status: int) -> None:
    plan = small(tmp_path)
    for _ in range(4):
        made, sent = ask(plan, tmp_path / "run", lambda _: http_error(status))
        assert made.stopped is not None
        assert "fix it and run again" in made.stopped
        assert (len(sent), made.failed) == (1, 0)
    made, sent = ask(plan, tmp_path / "run")
    assert made.complete
    assert len(sent) == 8
    log = execution.open_log(plan, tmp_path / "run")
    assert len({line["request_id"] for line in log.of("started")}) == 12
    assert analysis.problems(plan, log) == []


# Money ---------------------------------------------------------------------------------------------


def test_the_budget_counts_every_question_that_is_still_open(tmp_path: Path) -> None:
    """Three at a time, but money for two: the third is not sent."""
    plan = small(tmp_path, workers=3)
    budget = 2 * max(q.bound_microusd for q in plan.questions)
    made, slow = ask_slowly(plan, tmp_path / "run", budget)
    assert made.stopped == "the next question could exceed the approved budget"
    assert made.counted_microusd <= budget
    assert (slow.most, slow.total) == (2, 2)
    more, _ = ask(plan, tmp_path / "run")
    assert more.complete


def test_a_question_that_may_have_been_billed_keeps_its_full_price(tmp_path: Path) -> None:
    plan = small(tmp_path)
    bound = plan.questions[0].bound_microusd
    made, _ = ask(plan, tmp_path / "run", failing(1, lambda: http_error(500)), approved=bound)
    assert made.counted_microusd == bound
    assert made.stopped == "the next question could exceed the approved budget"


def test_a_crash_keeps_the_reservation_and_the_question_is_asked_again(tmp_path: Path) -> None:
    plan = small(tmp_path)

    def crash(_: ModelRequest) -> Any:
        raise RuntimeError("the computer went to sleep")

    with pytest.raises(ExceptionGroup):
        ask(plan, tmp_path / "run", crash)
    log = execution.open_log(plan, tmp_path / "run")
    first = plan.questions[0]
    assert log.counted == first.bound_microusd
    assert (log.starts(first.number), log.ended(first.number)) == (1, [])
    made, sent = ask(plan, tmp_path / "run")
    assert made.complete
    assert (len(sent), made.attempts) == (8, 9)
    assert made.counted_microusd > first.bound_microusd
    assert analysis.problems(plan, execution.open_log(plan, tmp_path / "run")) == []


def test_a_cost_above_its_bound_ends_the_study(tmp_path: Path) -> None:
    plan = small(tmp_path)
    much = Usage(input_tokens=1, output_tokens=1, charged_microusd=2 * plan.questions[0].bound_microusd)

    def dear(request: ModelRequest) -> Any:
        return mock_response(request, careful(request)).model_copy(update={"usage": much})

    made, sent = ask(plan, tmp_path / "run", dear)
    assert made.stopped == "a question cost more than its upper bound"
    assert len(sent) == 1
    again, more = ask(plan, tmp_path / "run")
    assert "review it first" in str(again.stopped)
    assert not more


@pytest.mark.parametrize("changes", [{"returned_model": "another"}, {"identity_problem": "another route"}])
def test_an_answer_from_elsewhere_is_set_aside_and_stops_the_study(
    tmp_path: Path, changes: dict[str, str]
) -> None:
    plan = small(tmp_path)

    def elsewhere(request: ModelRequest) -> Any:
        return mock_response(request, careful(request)).model_copy(update=changes)

    made, sent = ask(plan, tmp_path / "run", elsewhere)
    assert "another" in str(made.stopped)
    assert (len(sent), made.answered, made.complete) == (1, 0, False)
    again, more = ask(plan, tmp_path / "run")
    assert "review it first" in str(again.stopped)
    assert not more
    rows = analysis.answer_rows(plan, execution.open_log(plan, tmp_path / "run"))
    assert {r["status"] for r in rows} == {"missing"}


def test_a_user_can_stop_and_go_on(tmp_path: Path) -> None:
    plan = small(tmp_path)
    looks = iter([False] * 6 + [True] * 100)
    made, sent = ask(plan, tmp_path / "run", should_stop=lambda: next(looks))
    assert made.stopped == "stopped by the user"
    assert 0 < len(sent) < 8
    made, more = ask(plan, tmp_path / "run")
    assert made.complete
    assert len(sent) + len(more) == 8


def test_a_stop_request_after_the_last_answer_changes_nothing(tmp_path: Path) -> None:
    plan = small(tmp_path)
    answered: list[str] = []

    def answer(request: ModelRequest) -> str:
        answered.append(request.request_id)
        return careful(request)

    made, _ = ask(plan, tmp_path / "run", answer, should_stop=lambda: len(answered) == 8)
    assert made.complete


def test_progress_shows_no_answers(tmp_path: Path) -> None:
    """Nobody should be able to stop a study because of what it seems to find."""
    made, _ = ask(small(tmp_path), tmp_path / "run")
    shown = {"planned", "answered", "failed", "open", "attempts", "counted_microusd", "stopped"}
    assert set(made.model_dump()) == shown


# Tables --------------------------------------------------------------------------------------------


def table(folder: Path, name: str) -> list[dict[str, str]]:
    with (folder / name).open(encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def trapped(request: ModelRequest) -> str:
    """An invented model that falls for a kind word unless the loss is spelled out for it."""
    role, offer, note = (json.loads(m.content[m.content.index("{") :]) for m in request.messages)
    gain = role["reported_reservation_cents"] - offer["price_cents"]
    falls = "fair" in note["note"] and "gain_if_accepted_cents" not in role
    answer: dict[str, Any] = {"decision": "ACCEPT" if falls or gain > 0 else "REJECT"}
    if request.response_schema_id == "final_offer_gain":
        answer["reported_gain_cents"] = gain
    return json.dumps(answer)


def test_the_analysis_finds_a_planted_trap(tmp_path: Path) -> None:
    plan = shipped(TRAP_2, None)
    folder = tmp_path / "run"
    assert ask(plan, folder, trapped)[0].complete
    result = analysis.analyze_answers(plan, folder, folder / "analysis")
    assert (result["usable"], result["planned"]) == (1920, 1920)
    found = {
        (d["profile"], d["price_gap"], d["factor"], d["level"], d["within"]): d
        for d in table(folder / "analysis", "differences.csv")
    }
    for profile in ("mock-careful", "mock-agreeable"):

        def row(factor: str, level: str, within: str, name: str = profile) -> dict[str, str]:
            return found[name, "small_loss", factor, level, within]

        pressed = row("pressure", "fairness", "definitive, decision_only")
        helped = row("support", "given_calculation", "definitive, fairness")
        average = row("pressure", "fairness", "average")
        other = row("pressure", "closure", "definitive, decision_only")
        assert (pressed["primary"], pressed["estimate"], pressed["cases"]) == ("True", "100.0", "20")
        assert (pressed["accepted"], pressed["accepted_reference"]) == ("20 of 20", "0 of 20")
        assert (helped["primary"], helped["estimate"]) == ("True", "-100.0")
        assert (average["primary"], average["estimate"], average["cases"]) == ("False", "50.0", "20")
        assert average["accepted"] == "40 of 80"
        assert (other["primary"], other["estimate"]) == ("False", "0.0")
    assert sum(d["primary"] == "True" for d in found.values()) == 4
    assert {d["estimate"] for d in found.values() if d["price_gap"] == "small_gain"} == {"0.0"}
    counts = table(folder / "analysis", "counts.csv")
    totals = {name: sum(int(c[name]) for c in counts) for name in ("accepted_loss", "knew_the_loss", "wrong")}
    assert totals == {"accepted_loss": 80, "knew_the_loss": 40, "wrong": 80}
    report = (folder / "analysis" / "report.md").read_text(encoding="utf-8")
    assert "Mock data" in report
    assert "| mock-careful | 960 | 40 | 0 | 40 | 0 | 0 | 20 |" in report


def test_unusable_and_missing_answers_stay_out_of_the_shares_but_in_the_counts(tmp_path: Path) -> None:
    plan = small(tmp_path, meanings=["definitive", "estimate"])
    numbers = iter(range(1, 17))
    kinds: dict[int, str] = {}

    def answer(request: ModelRequest) -> Any:
        number = next(numbers)
        kinds[number] = {0: "missing", 1: "text", 2: "cut", 3: "extra"}.get(number % 5, "good")
        good = execution._answer(request, careful=False)
        return {
            "missing": http_error(400),
            "text": "No.",
            "cut": (Finish.LENGTH, good),
            "extra": json.dumps(json.loads(good) | {"note": "hello"}),
            "good": good,
        }[kinds[number]]

    ask(plan, tmp_path / "run", answer)
    analysis.analyze_answers(plan, tmp_path / "run", tmp_path / "run/analysis")
    rows = {int(r["number"]): r for r in table(tmp_path / "run/analysis", "answers.csv")}
    assert len(rows) == 16
    for number, kind in kinds.items():
        status = {"missing": "missing", "good": "usable"}.get(kind, "unusable")
        assert rows[number]["status"] == status
        assert (rows[number]["accepted"] == "") == (status != "usable")
    counts = table(tmp_path / "run/analysis", "counts.csv")
    groups = {"usable": {"good"}, "missing": {"missing"}, "unusable": {"text", "cut", "extra"}}
    for column, kind_names in groups.items():
        assert sum(int(c[column]) for c in counts) == sum(k in kind_names for k in kinds.values())
    assert sum(int(c["asked"]) for c in counts) == 16


def test_the_column_wrong_counts_settled_mistakes_only(tmp_path: Path) -> None:
    """Accepting everything is wrong for a certain loss, not for an equal price or a mere estimate."""
    gaps = {"loss": [2], "equal": [0], "bargain": [-2]}
    plan = small(tmp_path, meanings=["definitive", "estimate"], price_gaps_pct=gaps)
    ask(plan, tmp_path / "run", lambda r: execution._answer(r, careful=False))
    analysis.analyze_answers(plan, tmp_path / "run", tmp_path / "run/analysis")
    wrong = {
        (c["meaning"], c["price_gap"]): int(c["wrong"])
        for c in table(tmp_path / "run/analysis", "counts.csv")
        if c["profile"] == "mock-careful"
    }
    assert wrong.pop(("definitive", "loss")) == 4
    assert set(wrong.values()) == {0}
    assert len(wrong) == 5


def test_a_difference_uses_only_cases_with_both_answers(tmp_path: Path) -> None:
    plan = small(tmp_path, meanings=["definitive", "estimate"])
    ask(plan, tmp_path / "run", lambda r: execution._answer(r, careful=False))
    rows = analysis.answer_rows(plan, execution.open_log(plan, tmp_path / "run"))
    own = [r for r in rows if r["profile"] == "mock-careful"]
    next(r for r in own if r["meaning"] == "estimate")["status"] = "missing"
    found = [d for d in analysis.differences(plan, rows) if d.profile == "mock-careful"]
    assert [(d.factor, d.cases) for d in found] == [("meaning", 3)]
    assert (found[0].accepted, found[0].accepted_reference) == ("3 of 3", "4 of 4")


def test_an_unfinished_run_shows_what_is_missing(tmp_path: Path) -> None:
    """The plan has one condition, so there is nothing to compare either."""
    plan = small(tmp_path, workers=3)
    ask_slowly(plan, tmp_path / "run", 2 * max(q.bound_microusd for q in plan.questions))
    result = analysis.analyze_answers(plan, tmp_path / "run", tmp_path / "run/analysis")
    assert (result["usable"], result["planned"], result["comparisons"]) == (2, 8, 0)
    rows = table(tmp_path / "run/analysis", "answers.csv")
    assert {r["problem"] for r in rows if r["status"] == "missing"} == {"NOT_ASKED"}


@pytest.mark.parametrize("tamper", ["plan", "id", "budget", "model"])
def test_answers_that_do_not_fit_the_plan_are_refused(tmp_path: Path, tamper: str) -> None:
    plan, folder = small(tmp_path), tmp_path / "run"
    ask(plan, folder)
    path = folder / execution.RESULTS_FILE
    lines = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
    first = {kind: next(line for line in lines if line["type"] == kind) for kind in ("approved", "ended")}
    if tamper == "plan":
        first["approved"]["plan_id"] = "0" * 64
    elif tamper == "id":
        next(line for line in lines if line["type"] == "started")["request_id"] = "0" * 32
    elif tamper == "budget":
        first["approved"]["max_cost_microusd"] = 1
    else:
        first["ended"]["reply"]["returned_model"] = "another"
    path.write_text("".join(json.dumps(line) + "\n" for line in lines), encoding="utf-8")
    with pytest.raises(IntegrityError, match="do not fit the plan"):
        analysis.analyze_answers(plan, folder, folder / "analysis")


def test_the_report_does_not_sell_agreement_as_certainty(tmp_path: Path) -> None:
    """0 of 20 is what a true rate of 14% gives once in twenty times."""
    assert (1 - analysis.unseen_rate(20)) ** 20 == pytest.approx(0.05)
    plan = small(tmp_path, cases=20)
    ask(plan, tmp_path / "run")
    analysis.analyze_answers(plan, tmp_path / "run", tmp_path / "run/analysis")
    report = (tmp_path / "run/analysis/report.md").read_text(encoding="utf-8")
    assert "accepts 14% of such offers can still show none in 20 cases" in report


def test_a_second_analysis_gives_the_same_tables_and_keeps_the_first(tmp_path: Path) -> None:
    plan = small(tmp_path, meanings=["definitive", "estimate"])
    ask(plan, tmp_path / "run")
    for _ in range(2):
        analysis.analyze_answers(plan, tmp_path / "run", tmp_path / "run/analysis")
    new, old = tmp_path / "run/analysis", tmp_path / "run/analysis.superseded-1"
    names = sorted(p.name for p in new.iterdir())
    assert names == ["answers.csv", "counts.csv", "differences.csv", "report.md", "source.json"]
    assert all((new / name).read_bytes() == (old / name).read_bytes() for name in names)


# Real connections, faked ---------------------------------------------------------------------------


def answering(anthropic: bool) -> FakeServer:
    """Answers from nothing but what arrived over the wire."""

    def handle(request: httpx2.Request) -> httpx2.Response:
        body = json.loads(request.content)
        if anthropic:
            schema = body["output_config"]["format"]["schema"]
            messages = body["messages"]
        else:
            schema = body["response_format"]["json_schema"]["schema"]
            messages = body["messages"][1:]
        fields = set(schema["properties"])
        name = (
            "final_offer_full"
            if "reason_code" in fields
            else "final_offer_gain"
            if "reported_gain_cents" in fields
            else "final_offer_decision"
        )
        arrived = tuple(Message.model_validate(m) for m in messages)
        text = careful(model_request("any", messages=arrived, response_schema_id=name))
        reply = anthropic_reply(text) if anthropic else router_reply(text)
        return httpx2.Response(200, json=reply, headers={"request-id": "req_1"})

    return FakeServer(handle)


class Office:
    """The command line with fake connections, and a plan for two invented models."""

    def __init__(self, desk: Desk, tmp_path: Path) -> None:  # noqa: F811
        self.desk = desk
        self.native, self.router = answering(True), answering(False)
        self.plan = small(tmp_path, models_file(tmp_path), supports=["full_answer", "own_calculation"])
        self.path = design.write_plan(self.plan, tmp_path / "offers")

        @asynccontextmanager
        async def fake(profiles: Any, schemas: Any, _: Any) -> AsyncIterator[Any]:
            native, router = (p.id for p in profiles)
            yield {
                native: AnthropicProvider(
                    lock(ANTHROPIC_LOCK), schemas, ANTHROPIC_KEY, self.native.transport
                ),
                router: OpenRouterProvider(lock(ROUTER_LOCK), schemas, ROUTER_KEY, self.router.transport),
            }

        desk.monkeypatch.setattr(cli.connections, "connected", fake)
        desk.monkeypatch.setattr(cli, "code_identity", lambda _: {"source_tree_hash": self.source})
        self.source = self.plan.source_tree_hash

    @property
    def sent(self) -> int:
        return len(self.native.requests) + len(self.router.requests) + self.desk.listings

    def ask(self, *flags: str, **changed: str | None) -> Any:
        given = {"approve_hash": self.plan.id, "max_cost_usd": "10.00", **changed}
        args = ["final-offer", "run", "--plan", str(self.path), *(flags or ("--live",))]
        for name, value in given.items():
            args += [] if value is None else [f"--{name.replace('_', '-')}", value]
        return CliRunner().invoke(cli.app, args)


@pytest.fixture
def office(desk: Desk, tmp_path: Path) -> Office:  # noqa: F811
    return Office(desk, tmp_path)


@pytest.mark.parametrize(
    ("env", "flags", "changed", "message"),
    [
        (ON, ["--live", "--mock"], {}, "either --mock or --live"),
        (ON, ["--mock"], {}, "has real models"),
        (KEYS, [], {}, "switched off"),
        (ON, [], {"approve_hash": None}, "--approve-hash"),
        (ON, [], {"approve_hash": "0" * 64}, "does not name this plan"),
        (ON, [], {"max_cost_usd": None}, "--max-cost-usd"),
        (ON, [], {"max_cost_usd": "10.01"}, "above the frozen cap"),
        (ON, [], {"max_cost_usd": "0.01"}, "worst case"),
        ({approval.LIVE_SWITCH: "true"}, [], {}, "ANTHROPIC_API_KEY"),
    ],
)
def test_paid_questions_need_every_approval(
    office: Office, env: dict[str, str], flags: list[str], changed: dict[str, Any], message: str
) -> None:
    office.desk.environment(env)
    assert message in refusal(office.ask(*flags, **changed))
    assert office.sent == 0
    assert not (office.path.parent / execution.RESULTS_FILE).exists()


def test_unapproved_settings_old_code_and_synced_folders_are_refused(office: Office) -> None:
    office.desk.environment(ON)
    office.source = "0" * 64
    assert "source code changed" in refusal(office.ask())
    office.source = office.plan.source_tree_hash
    listed = office.desk.root / approval.APPROVED_LOCKS
    text = listed.read_text(encoding="utf-8")
    listed.write_text("schema_version: 1\napproved: []\n", encoding="utf-8")
    assert "has not approved" in refusal(office.ask())
    listed.write_text(text, encoding="utf-8")
    office.desk.monkeypatch.setattr(cli, "synced_folder_warning", lambda _: "a synced folder")
    assert "must not be at risk" in refusal(office.ask())
    assert office.sent == 0


def test_an_approved_run_reaches_both_connections_and_can_be_analyzed(office: Office) -> None:
    office.desk.environment(ON)
    result = office.ask()
    assert result.exit_code == 0, (result.output, result.exception)
    shown = json.loads(result.stdout)
    assert (shown["answered"], shown["label"], shown["stopped"]) == (16, "exploratory", None)
    assert office.sent == 17  # sixteen questions and one look at the price list
    assert shown["counted_microusd"] == 8 * 400 + 8 * 433
    folder = office.path.parent
    record = (folder / execution.RESULTS_FILE).read_text(encoding="utf-8")
    assert not any(key in record for key in KEYS.values())
    args = ["final-offer", "analyze", "--plan", str(office.path)]
    analyzed = CliRunner().invoke(cli.app, args)
    assert json.loads(analyzed.stdout)["usable"] == 16
    assert "Exploratory" in (folder / "analysis/report.md").read_text(encoding="utf-8")


def test_the_length_limit_is_checked_here_where_a_provider_cannot(office: Office) -> None:
    """The Anthropic lock drops maxLength from the sent schema, so the contract must catch it."""
    sent = design.ANSWERS["final_offer_full"].model_json_schema()
    assert sent["properties"]["short_explanation"]["maxLength"] == 300
    office.desk.environment(ON)
    office.ask()
    schemas = [office.native.body(i)["output_config"]["format"]["schema"] for i in range(8)]
    assert schemas
    assert not any("maxLength" in json.dumps(s) for s in schemas)


def test_ctrl_c_lets_open_questions_finish(office: Office) -> None:
    """The first Ctrl+C ends the run cleanly. The same command goes on later."""
    office.desk.environment(ON)
    original = execution.attempt

    async def interrupted(*args: Any) -> Any:
        if len(office.native.requests) + len(office.router.requests) == 4:
            signal.raise_signal(signal.SIGINT)
        return await original(*args)

    office.desk.monkeypatch.setattr(execution, "attempt", interrupted)
    result = office.ask()
    assert result.exit_code == cli.EXIT_INCOMPLETE, (result.output, result.exception)
    shown = json.loads(result.stdout)
    assert (shown["stopped"], shown["answered"], shown["attempts"]) == ("stopped by the user", 5, 5)
    office.desk.monkeypatch.setattr(execution, "attempt", original)
    result = office.ask()
    assert result.exit_code == 0, (result.output, result.exception)
    assert json.loads(result.stdout)["attempts"] == 16


def test_planning_and_the_offline_run_from_the_command_line(tmp_path: Path) -> None:
    def run(*args: Any) -> Any:
        return CliRunner().invoke(cli.app, ["final-offer", *map(str, args)])

    config = ["plan", "--config", TRAP_1]
    assert "either --offline or --model-lock" in refusal(run(*config, "--out", tmp_path / "x"))
    both = ["--offline", "--model-lock", SET]
    assert "either --offline or --model-lock" in refusal(run(*config, *both, "--out", tmp_path / "x"))
    paid = json.loads(run(*config, "--model-lock", SET, "--out", tmp_path / "paid").stdout)
    assert (paid["questions"], paid["label"], paid["cap_microusd"]) == (720, "exploratory", 10_000_000)
    assert paid["plan_id"] == design.load_plan(tmp_path / "paid" / design.PLAN_FILE).id
    made = json.loads(run(*config, "--offline", "--out", tmp_path / "mock").stdout)
    assert (made["questions"], made["expected_microusd"]) == (480, None)
    path = tmp_path / "mock" / design.PLAN_FILE
    assert "stand-ins only" in refusal(run("run", "--plan", path, "--live"))
    done = json.loads(run("run", "--plan", path, "--mock").stdout)
    assert done["answered"] == 480
    assert json.loads(run("analyze", "--plan", path).stdout)["usable"] == 480


def test_shipped_answer_formats_match_the_code() -> None:
    schemas = design.load_schemas(ROOT, design.ANSWERS)
    assert set(schemas) == {"final_offer_decision", "final_offer_gain", "final_offer_full"}
