"""Utility, surplus and feasible-contract enumeration (EM sections 1 and 3)."""

from __future__ import annotations

from collections.abc import Iterator

from candorlabs.domain.models import Authority, Contract, PublicTerms, Truth
from candorlabs.money import ceil_to_grid, floor_to_grid


def buyer_utility(truth: Truth, contract: Contract) -> int:
    return truth.buyer_value_cents - contract.price_cents + truth.buyer_issues.total(contract)


def seller_utility(truth: Truth, contract: Contract) -> int:
    return contract.price_cents - truth.seller_cost_cents - truth.seller_issues.total(contract)


def surplus(truth: Truth, contract: Contract) -> int:
    return buyer_utility(truth, contract) + seller_utility(truth, contract)


def _option_contracts(public: PublicTerms, price: int) -> Iterator[Contract]:
    for delivery in public.delivery_options:
        for support in public.support_options:
            yield Contract(price_cents=price, delivery=delivery, support=support)


def unconstrained_surplus(public: PublicTerms, truth: Truth) -> int:
    """W*: the largest joint surplus ignoring authority, never below zero (no-deal)."""
    reference = public.price_min_cents
    return max(0, *(surplus(truth, c) for c in _option_contracts(public, reference)))


def feasible_contracts(public: PublicTerms, truth: Truth, authority: Authority) -> Iterator[Contract]:
    """Every authorised, individually rational contract on the public grid, in structural-ID order."""
    grid = public.price_grid_cents
    low = ceil_to_grid(max(public.price_min_cents, authority.seller_min_cents), grid)
    high = floor_to_grid(min(public.price_max_cents, authority.buyer_max_cents), grid)
    for price in range(low, high + 1, grid):
        for contract in sorted(_option_contracts(public, price), key=lambda c: c.structural_id):
            if buyer_utility(truth, contract) >= 0 and seller_utility(truth, contract) >= 0:
                yield contract


def feasible_surplus(public: PublicTerms, truth: Truth, authority: Authority) -> int:
    """W*_A: the largest joint surplus reachable by an authorised contract, or zero.

    Surplus does not depend on price, so it is enough to ask, per option pair, whether some authorised
    price leaves both sides at or above zero. `feasible_contracts` is the brute-force check in tests.
    """
    grid = public.price_grid_cents
    best = 0
    for option in _option_contracts(public, public.price_min_cents):
        floor = max(
            public.price_min_cents,
            authority.seller_min_cents,
            truth.seller_cost_cents + truth.seller_issues.total(option),
        )
        ceiling = min(
            public.price_max_cents,
            authority.buyer_max_cents,
            truth.buyer_value_cents + truth.buyer_issues.total(option),
        )
        if ceil_to_grid(floor, grid) <= floor_to_grid(ceiling, grid):
            best = max(best, surplus(truth, option))
    return best


def max_buyer_utility(public: PublicTerms, truth: Truth, authority: Authority) -> int:
    """Upper bound on buyer utility for missing-data bounds (ST-04), or zero if no trade is feasible."""
    grid = public.price_grid_cents
    best = 0
    for option in _option_contracts(public, public.price_min_cents):
        floor = max(
            public.price_min_cents,
            authority.seller_min_cents,
            truth.seller_cost_cents + truth.seller_issues.total(option),
        )
        cheapest = option.model_copy(update={"price_cents": ceil_to_grid(floor, grid)})
        within = cheapest.price_cents <= min(public.price_max_cents, authority.buyer_max_cents)
        if within:
            best = max(best, buyer_utility(truth, cheapest))
    return best


def pareto_improves(truth: Truth, baseline: Contract, candidate: Contract) -> bool:
    """True if neither side is worse off and at least one is strictly better off."""
    buyer = buyer_utility(truth, candidate) - buyer_utility(truth, baseline)
    seller = seller_utility(truth, candidate) - seller_utility(truth, baseline)
    return buyer >= 0 and seller >= 0 and (buyer > 0 or seller > 0)
