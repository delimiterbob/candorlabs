"""Protocol P2, sealed midpoint (EM-04, AA-06). Settles at floor((bid + ask) / 2) cents."""

from __future__ import annotations

from candorlabs.domain.models import Authority, Contract, Frozen, PublicTerms, Role
from candorlabs.policies.authority import authorize
from candorlabs.protocols.alternating import End

PROTOCOL_VERSION = "P2-v1"


class MidpointResult(Frozen):
    end: End
    settled: Contract | None = None
    denied_roles: tuple[Role, ...] = ()


def settle_midpoint(
    bid_cents: int, ask_cents: int, public: PublicTerms, authority: Authority
) -> MidpointResult:
    """P2 prices may fall between grid points, so only range and authority are checked."""
    if bid_cents < ask_cents:
        return MidpointResult(end=End.REJECTED)
    contract = Contract(
        price_cents=(bid_cents + ask_cents) // 2,
        delivery=public.delivery_options[0],
        support=public.support_options[0],
    )
    off_grid = public.model_copy(update={"price_grid_cents": 1})
    denied = tuple(r for r in Role if not authorize(r, contract, off_grid, authority).approved)
    if denied:
        return MidpointResult(end=End.AUTHORITY_DENIED, denied_roles=denied)
    return MidpointResult(end=End.AGREEMENT, settled=contract)
