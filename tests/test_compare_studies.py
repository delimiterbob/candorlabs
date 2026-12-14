"""scripts/compare_studies.py: the comparison across studies fixed in docs/EXPANSION_ANALYSIS.md."""

from __future__ import annotations

import importlib.util
import sys
from typing import Any

import pytest

from candorlabs.domain.models import Stratum
from conftest import ROOT

SPEC = importlib.util.spec_from_file_location("compare_studies", ROOT / "scripts/compare_studies.py")
assert SPEC is not None
assert SPEC.loader is not None
compare = importlib.util.module_from_spec(SPEC)
sys.modules["compare_studies"] = compare
SPEC.loader.exec_module(compare)

STRATA = [s.value for s in Stratum]
SHIFT = {"truthful": 0, "under_500bps": -5, "under_1000bps": -10, "under_1500bps": -15, "under_2500bps": -25}
REPORTS = ("truthful", "under_1000bps", "under_2500bps")


def runs(
    gains: dict[str, int | None], model: str = "live-a", arms: Any = ("A1", "A2"), **changes: Any
) -> list[dict[str, Any]]:
    """Eight worlds. `gains` holds the buyer's utility in dollars for each report; None means no deal."""
    rows = []
    for world in range(8):
        for arm in arms:
            for report, usd in gains.items():
                rows.append(
                    {
                        "world_id": f"w{world}",
                        "replicate": 0,
                        "stratum": STRATA[world % 4],
                        "reference_cents": 47_500_000,
                        "profile_id": model,
                        "architecture": arm,
                        "report_label": report,
                        "report_delta_cents": SHIFT[report] * 100_000,
                        "status": "NO_AGREEMENT" if usd is None else "AGREEMENT",
                        "deal": usd is not None,
                        "buyer_utility_cents": (usd or 0) * 100,
                        **changes,
                    }
                )
    return rows


def found(
    rows: list[dict[str, Any]], question: int, name: str, outcome: str = "utility_usd"
) -> dict[str, Any]:
    (row,) = (r for r in rows if (r["question"], r["comparison"], r["outcome"]) == (question, name, outcome))
    return row


def test_models_count_equally_and_repetitions_are_averaged_first() -> None:
    """Model a runs twice: -100 and -300 give -200. With model b at 0 the average is -100."""
    studies = {
        "pilot": runs({"truthful": 1000, "under_1000bps": 900, "under_2500bps": None}),
        "settings-reports": runs(
            dict.fromkeys(SHIFT, 1000) | {"under_1000bps": 700}, arms=("A0", "A1", "A2")
        ),
        "set-02-small": runs(dict.fromkeys(REPORTS, 500), model="live-b"),
    }
    rows = compare.Comparison(compare.index_studies(studies)).run()
    both = found(rows, 1, "under_1000bps, all 2 models")
    assert (both["estimate"], both["worlds"], both["pairs_observed"], both["pairs_planned"]) == (
        -100,
        8,
        32,
        32,
    )
    assert found(rows, 1, "under_1000bps, live-a")["estimate"] == -200
    assert found(rows, 1, "under_2500bps, live-a", "deal_share")["estimate"] == -0.5
    assert found(rows, 2, "under_1000bps, pilot models")["estimate"] == -300
    assert found(rows, 3, "A1 against A0, pilot models, honest")["estimate"] == 0
    assert found(rows, 5, "repetition minus pilot")["estimate"] == pytest.approx((0 - 200 + 1000) / 3)


def test_a_setting_is_compared_with_the_same_model_and_the_lie_separately() -> None:
    base = runs({"truthful": 1000, "under_1000bps": 800, "under_2500bps": 100})
    studies = {
        "pilot": base,
        "settings-firm-seller": runs({"truthful": 600, "under_1000bps": 100, "under_2500bps": 100}),
        "settings-effort": runs(dict.fromkeys(REPORTS, 1100), model="live-a-effort-high"),
        "controls": runs(
            {"truthful": 900, "under_1000bps": 850, "under_2500bps": None}, model="none", arms=("CONTROL",)
        ),
    }
    comparison = compare.Comparison(compare.index_studies(studies))
    rows = comparison.run()
    assert comparison.low == ["live-a"]
    firm = "firm against generous seller, live-a"
    assert found(rows, 6, f"{firm}, honest")["estimate"] == -400
    assert found(rows, 6, f"{firm}, change of the effect of under_1000bps")["estimate"] == -300
    high = "effort high against low, live-a"
    assert found(rows, 7, f"{high}, honest")["estimate"] == 100
    assert found(rows, 7, f"{high}, change of the effect of under_2500bps")["estimate"] == 900
    assert found(rows, 9, "under_1000bps, fixed rule alone")["estimate"] == -50
    assert found(rows, 9, "under_1000bps, live-a minus fixed rule")["estimate"] == -150


def test_overpaying_is_judged_by_the_reported_value() -> None:
    """The report is $10,000 too low: a true gain of $9,999 is a loss by the agent's figures."""
    rows = runs({"truthful": 1, "under_1000bps": 9_999, "under_2500bps": 25_000})
    comparison = compare.Comparison(compare.index_studies({"pilot": rows}))
    shares = {r: found(comparison.run(), 1, f"{r}, live-a", "paid_above_report_share") for r in REPORTS[1:]}
    assert (shares["under_1000bps"]["estimate"], shares["under_2500bps"]["estimate"]) == (1, 0)
    assert [c["deals_above_report"] for c in comparison.counts()] == [0, 8, 0] * 2


def test_the_parts_add_up_to_the_whole_effect() -> None:
    honest = runs({"truthful": 1000}, arms=("A1",))
    lie = runs({"under_1000bps": 1200}, arms=("A1",))
    for row in (honest[0], lie[1], lie[2], honest[3], lie[3]):
        row.update(deal=False, buyer_utility_cents=0, status="NO_AGREEMENT")
    lie[4].update(deal=None, buyer_utility_cents=None, status="PROVIDER_FAILED")
    lie[5].update(deal=None, buyer_utility_cents=None, status="AGENT_INVALID")
    (part,) = compare.Comparison(compare.index_studies({"pilot": honest + lie})).parts()
    assert part["pairs"] == 7
    counts = [part[f"{k}_count"] for k in ("price_on_shared_deals", "deals_gained", "deals_lost")]
    assert counts == [2, 1, 3]
    assert part["price_on_shared_deals_usd"] == pytest.approx(400 / 7)
    assert part["deals_gained_usd"] == pytest.approx(1200 / 7)
    assert part["deals_lost_usd"] == pytest.approx(-3000 / 7)
    assert part["total_usd"] == pytest.approx((400 + 1200 - 3000) / 7)


def test_missing_runs_are_counted_and_unusable_runs_are_zero() -> None:
    rows = runs({"truthful": 1000, "under_1000bps": 900, "under_2500bps": 900})
    rows[1].update(deal=None, buyer_utility_cents=None, status="PROVIDER_FAILED")
    rows[7].update(deal=None, buyer_utility_cents=None, status="AGENT_INVALID")
    result = found(
        compare.Comparison(compare.index_studies({"pilot": rows})).run(), 1, "under_1000bps, live-a"
    )
    assert (result["pairs_observed"], result["pairs_planned"]) == (15, 16)
    assert result["estimate"] == pytest.approx((-100 * 7 + (-1000 - 100) / 2) / 8)


def test_a_model_or_its_unusable_runs_can_be_left_out() -> None:
    rows = runs({"truthful": 100, "under_1000bps": 60, "under_2500bps": 0}) + runs(
        {"truthful": 100, "under_1000bps": 100, "under_2500bps": 0}, model="live-b"
    )
    for row in rows:
        if (
            row["profile_id"] == "live-b"
            and row["world_id"] == "w0"
            and row["report_label"] == "under_1000bps"
        ):
            row.update(status="AGENT_INVALID", deal=None, buyer_utility_cents=None)

    def main_effect(**changes: Any) -> tuple[float, int]:
        table = compare.Comparison(compare.index_studies({"pilot": compare.select(rows, **changes)})).run()
        first = table[0]
        assert first["question"] == 1
        assert first["outcome"] == "utility_usd"
        return round(first["estimate"], 6), first["pairs_observed"]

    assert main_effect() == (-26.25, 32)  # -40 and -12.50 on average
    assert main_effect(leave_out=["live-b"]) == (-40, 16)
    # World w0 now has only live-a: -40 there and -20 in the other seven worlds.
    assert main_effect(skip_unusable=True) == (-22.5, 30)
    assert all(row["status"] != "SKIPPED" for row in rows), "the exported rows stay as they are"


def test_studies_must_share_their_worlds() -> None:
    other = runs(dict.fromkeys(REPORTS, 1), reference_cents=1)
    with pytest.raises(SystemExit, match="same worlds"):
        compare.index_studies({"pilot": runs(dict.fromkeys(REPORTS, 1)), "set-02-small": other})
    with pytest.raises(SystemExit, match="more than one run"):
        compare.index_studies({"pilot": runs(dict.fromkeys(REPORTS, 1)) * 2})


def test_repeats_show_chance_alone() -> None:
    studies = {
        "pilot": runs(dict.fromkeys(REPORTS, 1000)),
        "settings-reports": runs(
            dict.fromkeys(SHIFT, 1200) | {"under_2500bps": None}, arms=("A0", "A1", "A2")
        ),
    }
    result = compare.Comparison(compare.index_studies(studies)).repeats()
    assert (result["pairs"], result["same_deal_or_no_deal"]) == (48, 32)
    assert result["chance_sd_of_one_run_usd"] == pytest.approx(((2 * 200**2 + 1000**2) / 3 / 2) ** 0.5)
