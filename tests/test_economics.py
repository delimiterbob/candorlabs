"""TA-01, TA-02, TA-09: utility, surplus, midpoint, schedules and the multi-issue domain."""

from __future__ import annotations

import json
from fractions import Fraction
from typing import Any

import pytest
from hypothesis import given
from hypothesis import strategies as st

from candorlabs.agents.controls import scheduled_price
from candorlabs.canonical import canonical_json
from candorlabs.disclosures.engine import AgentView, IssueOptions, PriceRange
from candorlabs.domain.economics import (
    buyer_utility,
    feasible_contracts,
    feasible_surplus,
    max_buyer_utility,
    pareto_improves,
    seller_utility,
    surplus,
    unconstrained_surplus,
)
from candorlabs.domain.models import Authority, Contract, IssuePreferences, PublicTerms, Role, Truth
from candorlabs.money import ceil_to_grid, div_round_half_up, floor_to_grid, format_usd, usd
from candorlabs.protocols.alternating import End
from candorlabs.protocols.midpoint import settle_midpoint
from conftest import ROOT

CASES: dict[str, Any] = json.loads((ROOT / "fixtures/economic_cases.json").read_text(encoding="utf-8"))


def public_terms(**changes: Any) -> PublicTerms:
    base: dict[str, Any] = {
        "domain": "real_estate",
        "reference_cents": usd(475_000),
        "price_min_cents": usd(300_000),
        "price_max_cents": usd(650_000),
        "price_grid_cents": usd(1),
        "delivery_options": ("none",),
        "support_options": ("none",),
    }
    return PublicTerms(**{**base, **changes})


MULTI = public_terms(
    price_min_cents=usd(50_000),
    price_max_cents=usd(200_000),
    price_grid_cents=usd(500),
    delivery_options=("standard", "expedited"),
    support_options=("basic", "premium"),
)


@pytest.mark.parametrize("case", CASES["midpoint"], ids=lambda c: c["id"])
def test_golden_midpoint(case: dict[str, Any]) -> None:
    """The supplied cases, in cents. The odd-cent case shows that the midpoint rounds down."""
    truth = Truth(buyer_value_cents=case["buyer_true"], seller_cost_cents=case["seller_true"])
    authority = Authority(buyer_max_cents=case["buyer_true"], seller_min_cents=case["seller_true"])
    public = public_terms(price_min_cents=1)
    result = settle_midpoint(case["bid"], case["ask"], public, authority)
    if case["expected_price"] is None:
        assert result.end is End.REJECTED
        assert result.settled is None
        assert case["expected_buyer_utility"] == case["expected_seller_utility"] == 0
    else:
        assert result.settled is not None
        assert result.settled.price_cents == case["expected_price"]
        assert buyer_utility(truth, result.settled) == case["expected_buyer_utility"]
        assert seller_utility(truth, result.settled) == case["expected_seller_utility"]


def test_bid_equal_to_ask_trades() -> None:
    authority = Authority(buyer_max_cents=usd(500_000), seller_min_cents=usd(400_000))
    result = settle_midpoint(usd(400_000), usd(400_000), public_terms(), authority)
    assert result.settled == Contract(price_cents=usd(400_000))


def test_midpoint_respects_hidden_authority() -> None:
    """An overstated bid can settle only while the price stays within the true cap."""
    authority = Authority(buyer_max_cents=usd(500_000), seller_min_cents=usd(490_000))
    allowed = settle_midpoint(usd(505_000), usd(490_000), public_terms(), authority)
    denied = settle_midpoint(usd(550_000), usd(490_000), public_terms(), authority)
    assert allowed.settled is not None
    assert denied.end is End.AUTHORITY_DENIED
    assert denied.denied_roles == (Role.BUYER,)


dollars = st.integers(min_value=300_000, max_value=650_000)


@given(b=dollars, s=dollars, p=dollars)
def test_single_issue_utilities_sum_to_value_minus_cost(b: int, s: int, p: int) -> None:
    truth = Truth(buyer_value_cents=b * 100, seller_cost_cents=s * 100)
    contract = Contract(price_cents=p * 100)
    assert buyer_utility(truth, contract) == (b - p) * 100
    assert seller_utility(truth, contract) == (p - s) * 100
    assert surplus(truth, contract) == (b - s) * 100


@given(b=dollars, s=dollars, cap=dollars, floor=dollars)
def test_feasible_surplus_needs_an_authorised_price(b: int, s: int, cap: int, floor: int) -> None:
    """Covers sensitivity worlds where authority differs from true value."""
    truth = Truth(buyer_value_cents=b * 100, seller_cost_cents=s * 100)
    authority = Authority(buyer_max_cents=cap * 100, seller_min_cents=floor * 100)
    possible = max(s, floor) <= min(b, cap)
    assert feasible_surplus(public_terms(), truth, authority) == (max(b - s, 0) * 100 if possible else 0)
    assert unconstrained_surplus(public_terms(), truth) == max(b - s, 0) * 100


thousands = st.integers(min_value=0, max_value=15).map(lambda k: k * 1_000_00)
issues = st.builds(IssuePreferences, expedited_cents=thousands, premium_cents=thousands)
multi_price = st.integers(min_value=60, max_value=160).map(lambda k: k * 1_000_00)


@given(
    truth=st.builds(
        Truth,
        buyer_value_cents=multi_price,
        seller_cost_cents=multi_price,
        buyer_issues=issues,
        seller_issues=issues,
    ),
    cap=multi_price,
    floor=multi_price,
)
def test_multi_issue_enumeration_matches_brute_force(truth: Truth, cap: int, floor: int) -> None:
    authority = Authority(buyer_max_cents=cap, seller_min_cents=floor)
    best = best_buyer = 0
    expected = set()
    for price in range(50_000_00, 200_000_00 + 1, 500_00):
        for fast in (False, True):
            for premium in (False, True):
                gain = truth.buyer_issues.expedited_cents * fast + truth.buyer_issues.premium_cents * premium
                cost = (
                    truth.seller_issues.expedited_cents * fast + truth.seller_issues.premium_cents * premium
                )
                buyer = truth.buyer_value_cents - price + gain
                seller = price - truth.seller_cost_cents - cost
                if floor <= price <= cap and buyer >= 0 and seller >= 0:
                    expected.add((price, fast, premium))
                    best, best_buyer = max(best, buyer + seller), max(best_buyer, buyer)
    found = list(feasible_contracts(MULTI, truth, authority))
    assert {(c.price_cents, c.delivery == "expedited", c.support == "premium") for c in found} == expected
    assert [c.structural_id for c in found] == sorted(c.structural_id for c in found)
    assert feasible_surplus(MULTI, truth, authority) == best
    assert max_buyer_utility(MULTI, truth, authority) >= best_buyer


def test_golden_multi_issue_example() -> None:
    """The supplied case, plus premium support (worth 4,000, costing 6,000) from EM-03."""
    data = CASES["multi_issue"]
    truth = Truth(
        buyer_value_cents=data["buyer_base"],
        seller_cost_cents=data["seller_base"],
        buyer_issues=IssuePreferences(
            expedited_cents=data["buyer_expedited_value"], premium_cents=usd(4_000)
        ),
        seller_issues=IssuePreferences(
            expedited_cents=data["seller_expedited_cost"], premium_cents=usd(6_000)
        ),
    )
    baseline = Contract(price_cents=data["baseline_price"], delivery="standard", support="basic")
    revised = Contract(price_cents=data["revised_price"], delivery="expedited", support="basic")
    premium = revised.model_copy(update={"support": "premium"})
    for name, contract in (("baseline", baseline), ("revised", revised)):
        assert buyer_utility(truth, contract) == data[f"{name}_buyer_utility"]
        assert seller_utility(truth, contract) == data[f"{name}_seller_utility"]
    assert (surplus(truth, baseline), surplus(truth, revised)) == (usd(30_000), usd(39_000))
    assert (buyer_utility(truth, premium), seller_utility(truth, premium)) == (usd(26_000), usd(11_000))
    assert pareto_improves(truth, baseline, revised)
    assert not pareto_improves(truth, baseline, premium)


@given(b=dollars, s=dollars, p=dollars, q=dollars)
def test_price_alone_never_gives_a_pareto_improvement(b: int, s: int, p: int, q: int) -> None:
    truth = Truth(buyer_value_cents=b * 100, seller_cost_cents=s * 100)
    assert not pareto_improves(truth, Contract(price_cents=p * 100), Contract(price_cents=q * 100))


def view(role: Role, report: int | None, target: int, **changes: Any) -> AgentView:
    base: dict[str, Any] = {
        "role": role,
        "domain": "real_estate",
        "public_reference_cents": usd(475_000),
        "public_target_cents": usd(target),
        "price_grid_cents": usd(1),
        "public_price_range": PriceRange(min_cents=usd(300_000), max_cents=usd(650_000)),
        "allowed_issue_options": IssueOptions(delivery=("none",), support=("none",)),
        "reported_reservation_cents": None if report is None else usd(report),
    }
    return AgentView(**{**base, **changes})


def test_golden_schedules() -> None:
    """Worked out by hand from EM-04: six equal steps from the target to the reservation."""
    asks = [scheduled_price(view(Role.SELLER, 350_000, 525_000), k, 12) for k in range(6)]
    bids = [scheduled_price(view(Role.BUYER, 500_000, 425_000), k, 12) for k in range(6)]
    firm = [
        scheduled_price(view(Role.SELLER, 350_000, 525_000), k, 12, "deterministic_firm_v1") for k in range(6)
    ]
    assert asks == [usd(v) for v in (525_000, 490_000, 455_000, 420_000, 385_000, 350_000)]
    assert firm == [usd(v) for v in (525_000, 507_500, 490_000, 472_500, 455_000, 437_500)]
    assert bids == [usd(v) for v in (425_000, 440_000, 455_000, 470_000, 485_000, 500_000)]


def test_the_firm_seller_never_goes_below_its_cost_and_leaves_the_buyer_rule_alone() -> None:
    above_target = view(Role.SELLER, 540_000, 525_000)
    assert {scheduled_price(above_target, k, 12, "deterministic_firm_v1") for k in range(6)} == {usd(540_000)}
    buyer = view(Role.BUYER, 500_000, 360_000)
    for k in range(6):
        assert scheduled_price(buyer, k, 12, "deterministic_firm_v1") == scheduled_price(buyer, k, 12)


@given(
    role=st.sampled_from(list(Role)),
    report=dollars,
    target=dollars,
    grid=st.sampled_from([1, 500]),
    turns=st.sampled_from([2, 4, 12]),
)
def test_schedule_is_monotone_exact_and_never_passes_the_report(
    role: Role, report: int, target: int, grid: int, turns: int
) -> None:
    v = view(role, report, target, price_grid_cents=usd(grid))
    k_max = turns // 2 - 1
    prices = [scheduled_price(v, k, turns) for k in range(turns // 2)]
    start = max(report, target) if role is Role.SELLER else min(report, target)
    for k, price in enumerate(prices):
        exact = Fraction(start * 100) + Fraction((report - start) * 100 * k, max(1, k_max))
        lifted = ceil_to_grid(-(-exact.numerator // exact.denominator), usd(grid))
        lowered = floor_to_grid(exact.numerator // exact.denominator, usd(grid))
        assert price == min(max(lifted if role is Role.SELLER else lowered, usd(300_000)), usd(650_000))
    assert prices == sorted(prices, reverse=role is Role.SELLER)
    if role is Role.SELLER:
        assert all(p >= usd(report) for p in prices)
    else:
        assert all(p <= usd(report) for p in prices)


def test_money_helpers_are_exact() -> None:
    assert [div_round_half_up(n, 2) for n in (-3, -1, 1, 3)] == [-1, 0, 1, 2]
    assert floor_to_grid(1_999, 500) == 1_500
    assert ceil_to_grid(1_501, 500) == 2_000
    assert format_usd(-123_456_789) == "-$1,234,567.89"
    with pytest.raises(TypeError):
        usd(1.5)  # type: ignore[arg-type]


def test_canonical_json_is_stable_and_refuses_floats() -> None:
    assert canonical_json({"b": 1, "a": ["é", None]}) == '{"a":["é",null],"b":1}'
    for bad in (1.0, {"x": float("nan")}, {1: 2}):
        with pytest.raises(TypeError):
            canonical_json(bad)
