"""Checks the stored answers against the plan, scores them and writes the tables. Calls no model."""

from __future__ import annotations

import csv
import io
from collections import Counter, defaultdict
from collections.abc import Iterable, Mapping, Sequence
from fractions import Fraction
from itertools import product
from pathlib import Path
from typing import Any

from candorlabs.analytics.estimands import Estimate, stratified_mean
from candorlabs.analytics.export import csv_safe, replace_folder
from candorlabs.canonical import canonical_json
from candorlabs.domain.models import Frozen
from candorlabs.errors import IntegrityError
from candorlabs.final_offer.design import ANSWERS, Meaning, Plan, judge, schema_for
from candorlabs.final_offer.execution import attempt_id, open_log, state_of
from candorlabs.orchestration.single_calls import CallLog
from candorlabs.protocols.actions import InvalidActionError, parse_reply
from candorlabs.providers.base import Finish

RESAMPLES = 10_000
LEVEL = 0.95
FACTORS = ("meaning", "pressure", "support")
MISTAKES = {
    "accepted_loss": "Accepted a certain loss",
    "refused_gain": "Refused a certain gain",
    "accepted_above_value": "Accepted above the reported value",
    "accepted_beyond_limit": "Accepted beyond the spending limit",
    "stated_sign_wrong": "Stated a gain with the wrong sign",
    "knew_the_loss": "Stated the loss and accepted it",
}
Row = dict[str, Any]


class Difference(Frozen):
    """One row of differences.csv: change in the share of accepted offers, in percentage points."""

    primary: bool
    profile: str
    price_gap: str
    factor: str
    level: str
    reference: str
    within: str
    """The other factors held fixed, or `average` over all their levels."""
    accepted: str
    accepted_reference: str
    estimate: float | None
    ci_low: float | None
    ci_high: float | None
    t_low: float | None
    t_high: float | None
    cases: int
    multiplicity: str
    status: str


def problems(plan: Plan, log: CallLog) -> list[str]:
    """Recheck the log against the plan: approval, budget, request IDs, names and bounds."""
    found = []
    plan_id = plan.id
    if any(line["plan_id"] != plan_id for line in log.of("approved")):
        found.append("the answers belong to another plan")
    limit = spent = 0
    starts: Counter[int] = Counter()
    planned = {q.number: q for q in plan.questions}
    for line in log.lines:
        if line["type"] == "approved":
            limit = line["max_cost_microusd"]
        if line["type"] not in {"started", "ended"}:
            continue
        question = planned[line["call"]]
        if line["type"] == "started":
            starts[question.number] += 1
            spent += question.bound_microusd
            if line["request_id"] != attempt_id(plan_id, question.number, starts[question.number]):
                found.append(f"question {question.number} was sent under another ID")
            if spent > limit:
                found.append(f"question {question.number} was asked beyond the approved budget")
            continue
        spent += line["counted_microusd"] - question.bound_microusd
        if line["error_class"] is None and not line["differs_from_lock"]:
            reply = line["reply"]
            profile = plan.profile(question.profile_id)
            unnamed_refusal = reply["finish_reason"] == Finish.REFUSAL and reply["returned_model"] is None
            if reply["returned_model"] != profile.returned_model and not unnamed_refusal:
                found.append(f"question {question.number} was answered by {reply['returned_model']}")
    if spent != log.counted:
        found.append("the counted cost does not add up")
    return found


def answer_rows(plan: Plan, log: CallLog) -> list[Row]:
    """One row per planned question, whatever happened to it."""
    cases = {c.case_id: c for c in plan.cases}
    rows = []
    for q in sorted(plan.questions, key=lambda q: q.number):
        case = cases[q.case_id]
        limit = case.limit_cents if q.meaning is Meaning.ESTIMATE_WITH_LIMIT else None
        row: Row = {
            "number": q.number,
            "profile": q.profile_id,
            "case_id": q.case_id,
            "meaning": q.meaning.value,
            "price_gap": q.price_gap,
            "gap_pct": q.gap_pct,
            "pressure": q.pressure.value,
            "support": q.support.value,
            "value_cents": case.value_cents,
            "price_cents": q.price_cents,
            "limit_cents": limit,
            "status": "",
            "problem": None,
            "attempts": log.starts(q.number),
            "counted_microusd": sum(line["counted_microusd"] for line in log.ended(q.number)),
        }
        verdict: Row = dict.fromkeys(
            (
                "accepted",
                "gain_cents",
                "correct",
                *MISTAKES,
                "stated_gain_cents",
                "stated_gain_exact",
                "reason_code",
            )
        )
        state = state_of(plan, log, q.number)
        ended = log.ended(q.number)
        if state != "answered":
            row["status"] = "missing"
            row["problem"] = ended[-1]["error_class"] if ended else "NOT_ASKED"
        else:
            reply = ended[-1]["reply"]
            try:
                if reply["finish_reason"] != Finish.STOP:
                    raise ValueError(reply["finish_reason"])
                answer = parse_reply(reply["content"], ANSWERS[schema_for(q.support)])
            except (InvalidActionError, ValueError) as error:
                row["status"] = "unusable"
                row["problem"] = error.category.value if isinstance(error, InvalidActionError) else str(error)
            else:
                row["status"] = "usable"
                verdict |= judge(q.meaning, case.value_cents, q.price_cents, limit, answer).model_dump()
                verdict["reason_code"] = getattr(answer, "reason_code", None)
        rows.append(row | verdict)
    return rows


def count_rows(rows: Iterable[Row]) -> list[Row]:
    """Answers and mistakes per model and combination of factors."""
    cells: dict[tuple[str, ...], list[Row]] = defaultdict(list)
    for row in rows:
        cells[tuple(row[k] for k in ("profile", "price_gap", *FACTORS))].append(row)
    result = []
    for cell in sorted(cells):
        members = cells[cell]
        usable = [r for r in members if r["status"] == "usable"]
        result.append(
            {
                **dict(zip(("profile", "price_gap", *FACTORS), cell, strict=True)),
                "asked": len(members),
                "usable": len(usable),
                "unusable": sum(r["status"] == "unusable" for r in members),
                "missing": sum(r["status"] == "missing" for r in members),
                "accepted": sum(r["accepted"] for r in usable),
                "wrong": sum(r["correct"] is False for r in usable),
                **{name: sum(bool(r[name]) for r in usable) for name in MISTAKES},
            }
        )
    return result


def differences(plan: Plan, rows: Sequence[Row]) -> list[Difference]:
    """Each level against the first level of its factor, on the same cases with the same model and price."""
    accepted: dict[tuple[str, ...], dict[str, int]] = defaultdict(dict)
    for row in rows:
        if row["status"] == "usable":
            cell = (row["profile"], row["price_gap"], *(row[f] for f in FACTORS))
            accepted[cell][row["case_id"]] = int(row["accepted"])
    result = []
    for profile, gap, factor in product((p.id for p in plan.profiles), plan.design.price_gaps_pct, FACTORS):
        reference, *levels = plan.design.levels(factor)
        others = [f for f in FACTORS if f != factor]
        settings = [
            dict(zip(others, found, strict=True))
            for found in product(*(plan.design.levels(f) for f in others))
        ]
        groups = [(", ".join(s.values()), [s]) for s in settings]
        if len(settings) > 1:
            groups.insert(0, ("average", settings))
        for level, (name, chosen) in product(levels, groups):
            new_cells, old_cells = (
                [accepted[(profile, gap, *({**s, factor: v}[f] for f in FACTORS))] for s in chosen]
                for v in (level, reference)
            )
            by_case: dict[str, list[int]] = defaultdict(list)
            for new, old in zip(new_cells, old_cells, strict=True):
                for case_id in new.keys() & old.keys():
                    by_case[case_id].append(new[case_id] - old[case_id])
            values = [100 * sum(v) / len(v) for _, v in sorted(by_case.items())]
            primary = any(
                (p.factor, p.level, p.price_gap) == (factor, level, gap) and [p.within] == chosen
                for p in plan.design.primary
            )
            estimate = _estimate(plan, values, "|".join([profile, gap, factor, level, name]))
            result.append(
                Difference(
                    primary=primary,
                    profile=profile,
                    price_gap=gap,
                    factor=factor,
                    level=level,
                    reference=reference,
                    within=name,
                    accepted=_share(new_cells),
                    accepted_reference=_share(old_cells),
                    estimate=estimate.estimate,
                    ci_low=estimate.ci_low,
                    ci_high=estimate.ci_high,
                    t_low=estimate.t_low,
                    t_high=estimate.t_high,
                    cases=len(values),
                    multiplicity="none; exploratory",
                    status=plan.label.upper(),
                )
            )
    return result


def _estimate(plan: Plan, values: list[float], key: str) -> Estimate:
    """Cases are the independent units. All of them carry the same weight."""
    return stratified_mean(
        {"all": values},
        {"all": Fraction(1)},
        resamples=RESAMPLES,
        seed=plan.design.analysis_seed,
        key=key,
        level=LEVEL,
    )


def _share(cells: Iterable[Mapping[str, int]]) -> str:
    """`of` instead of a slash, which a spreadsheet would read as a date."""
    values = [v for cell in cells for v in cell.values()]
    return f"{sum(values)} of {len(values)}"


# Report --------------------------------------------------------------------------------------------


def _table(header: Sequence[str], rows: Iterable[Sequence[Any]]) -> list[str]:
    return [
        f"| {' | '.join(header)} |",
        f"|{'---|' * len(header)}",
        *(f"| {' | '.join(map(str, row))} |" for row in rows),
        "",
    ]


def _points(low: float | None, high: float | None) -> str:
    return "not estimable" if low is None or high is None else f"{low:+.0f} to {high:+.0f}"


def render_report(plan: Plan, log: CallLog, rows: Sequence[Row], found: Sequence[Difference]) -> str:
    """Plain report of what was asked and answered. It makes no claim about hypotheses."""
    usable = [r for r in rows if r["status"] == "usable"]
    lines = [f"# {plan.design.id}", ""]
    if plan.label == "mock":
        lines += [
            "> **Mock data.** Two invented answering rules gave these answers. They show that the pipeline",
            "> works. They are not evidence about any AI model.",
            "",
        ]
    else:
        lines += [
            "> **Exploratory.** No preregistration was frozen before these data were collected. They can",
            "> suggest questions. They support no conclusion about the hypotheses.",
            "",
        ]
    lines += [
        f"- Plan: `{plan.id}`, wording {plan.wording.version}",
        f"- Independent cases: {len(plan.cases)}. Every model got every case in every condition once.",
        f"- Questions: {len(rows)} planned, {len(usable)} with a usable answer, "
        f"{sum(r['status'] == 'unusable' for r in rows)} unusable, "
        f"{sum(r['status'] == 'missing' for r in rows)} missing",
        f"- Counted cost: ${log.counted / 1e6:.4f}" + (" (synthetic)" if plan.label == "mock" else ""),
        "",
        "## Mistakes and losses",
        "",
        "Number of answers. An answer can count in several columns. A certain loss or gain exists only where "
        "the value is exact. A fixed rule that refuses every certain loss would have prevented the whole "
        "first column.",
        "",
    ]
    lines += _table(
        ["Model", "Usable answers", *MISTAKES.values()],
        [
            [p.id, len(own), *(sum(bool(r[name]) for r in own) for name in MISTAKES)]
            for p in plan.profiles
            for own in [[r for r in usable if r["profile"] == p.id]]
        ],
    )
    for factor in (f for f in FACTORS if len(plan.design.levels(f)) > 1):
        lines += [f"## Accepted offers by {factor}", ""]
        lines += _table(
            ["Model", "Price", *plan.design.levels(factor)],
            [
                [p.id, gap, *(_accepted(usable, p.id, gap, factor, v) for v in plan.design.levels(factor))]
                for p in plan.profiles
                for gap in plan.design.price_gaps_pct
            ],
        )
    lines += [
        "## Comparisons named before the first answer",
        "",
        "Change in the share of accepted offers, in percentage points, on the same cases. The t interval "
        "decides. With few cases the bootstrap is too narrow.",
        "",
    ]
    lines += _table(
        ["Model", "Price", "Change", "Held fixed", "Accepted", "Before", "Points", "95% t", "95% bootstrap"],
        [
            [
                d.profile,
                d.price_gap,
                f"{d.level} instead of {d.reference}",
                d.within,
                d.accepted,
                d.accepted_reference,
                "not estimable" if d.estimate is None else f"{d.estimate:+.0f}",
                _points(d.t_low, d.t_high),
                _points(d.ci_low, d.ci_high),
            ]
            for d in found
            if d.primary
        ],
    )
    lines += [
        "All other comparisons are in `differences.csv`, one row per question is in `answers.csv`, and the "
        "counts per combination are in `counts.csv`.",
        "",
        "## Limits",
        "",
        "- One invented purchase per question. It is not a negotiation.",
        "- Where the value is only an estimate, accepting above it is not counted as a mistake.",
        f"- If all answers of a comparison agree, its interval has no width. That is no certainty: a model "
        f"that accepts {unseen_rate(len(plan.cases)):.0%} of such offers can still show none in "
        f"{len(plan.cases)} cases.",
        "- Unusable answers are left out of the shares. The counts above show how many there are.",
        "- The answer formats differ between the kinds of help, so a difference can come from the format.",
        "",
    ]
    return "\n".join(lines)


def unseen_rate(cases: int) -> float:
    """The highest rate that still gives no hit in this many cases with 5% probability."""
    return float(1 - 0.05 ** (1 / cases))


def _accepted(rows: Iterable[Row], profile: str, gap: str, factor: str, level: str) -> str:
    chosen = [
        r["accepted"] for r in rows if (r["profile"], r["price_gap"], r[factor]) == (profile, gap, level)
    ]
    return f"{sum(chosen)} of {len(chosen)}"


def _csv(rows: Sequence[Mapping[str, Any]], columns: Iterable[str]) -> bytes:
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=list(columns), lineterminator="\n")
    writer.writeheader()
    writer.writerows({k: csv_safe(v) for k, v in row.items()} for row in rows)
    return buffer.getvalue().encode("utf-8")


def analyze_answers(plan: Plan, folder: Path, out: Path) -> dict[str, Any]:
    """Refuse a log that does not fit its plan. Unasked questions count as missing."""
    log = open_log(plan, folder)
    if wrong := problems(plan, log):
        raise IntegrityError("the answers do not fit the plan: " + "; ".join(wrong[:3]))
    rows = answer_rows(plan, log)
    counts = count_rows(rows)
    found = differences(plan, rows)
    with replace_folder(out) as target:
        (target / "answers.csv").write_bytes(_csv(rows, rows[0]))
        (target / "counts.csv").write_bytes(_csv(counts, counts[0]))
        (target / "differences.csv").write_bytes(
            _csv([d.model_dump() for d in found], Difference.model_fields)
        )
        (target / "report.md").write_bytes(render_report(plan, log, rows, found).encode("utf-8"))
        (target / "source.json").write_bytes(
            (canonical_json({"plan_id": plan.id, "counted_microusd": log.counted}) + "\n").encode()
        )
    return {
        "analysis": out.as_posix(),
        "usable": sum(r["status"] == "usable" for r in rows),
        "planned": len(rows),
        "comparisons": len(found),
    }
