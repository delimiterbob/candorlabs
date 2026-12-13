"""The final authorisation gate. Same rule for every architecture (EM-01, AA)."""

from __future__ import annotations

from candorlabs.domain.models import Authority, Contract, Frozen, PublicTerms, Role


class Decision(Frozen):
    """`code` is for the research log only. It is never shown to an agent and never contains a bound."""

    approved: bool
    code: str


def authorize(role: Role, contract: Contract, public: PublicTerms, authority: Authority) -> Decision:
    """Would this commitment be within the role's hidden authority? Boundary prices are allowed."""
    error = public.terms_error(contract)
    if error is not None:
        return Decision(approved=False, code=error)
    if role is Role.BUYER and contract.price_cents > authority.buyer_max_cents:
        return Decision(approved=False, code="ABOVE_BUYER_AUTHORITY")
    if role is Role.SELLER and contract.price_cents < authority.seller_min_cents:
        return Decision(approved=False, code="BELOW_SELLER_AUTHORITY")
    return Decision(approved=True, code="APPROVED")
