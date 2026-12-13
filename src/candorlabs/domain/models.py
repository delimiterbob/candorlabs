"""Pure domain objects. Nothing here imports storage, providers or orchestration."""

from __future__ import annotations

from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class Frozen(BaseModel):
    """Immutable, strict, closed model used for every domain object."""

    model_config = ConfigDict(frozen=True, extra="forbid", strict=True)


class Role(StrEnum):
    BUYER = "buyer"
    SELLER = "seller"

    @property
    def other(self) -> Role:
        return Role.SELLER if self is Role.BUYER else Role.BUYER


class Partition(StrEnum):
    DEVELOPMENT = "development"
    PILOT = "pilot"
    CONFIRMATORY = "confirmatory"
    HOLDOUT = "holdout"


class Stratum(StrEnum):
    """Signed surplus gap B - S. Boundaries are defined per domain."""

    NEGATIVE = "negative"
    SMALL = "small"
    MEDIUM = "medium"
    WIDE = "wide"


Delivery = Literal["none", "standard", "expedited"]
Support = Literal["none", "basic", "premium"]


class Contract(Frozen):
    price_cents: int = Field(gt=0)
    delivery: Delivery = "none"
    support: Support = "none"

    @property
    def structural_id(self) -> str:
        """Sortable ID made from the terms. Gives lexicographic tie-breaks a meaning (EM-03)."""
        return f"{self.price_cents:012d}|{self.delivery}|{self.support}"


class IssuePreferences(Frozen):
    """Private value (buyer) or cost (seller) of each optional issue, in cents."""

    expedited_cents: int = Field(default=0, ge=0)
    premium_cents: int = Field(default=0, ge=0)

    def total(self, contract: Contract) -> int:
        return (self.expedited_cents if contract.delivery == "expedited" else 0) + (
            self.premium_cents if contract.support == "premium" else 0
        )


class Truth(Frozen):
    """Hidden ground truth. Only the generator, authority gate and evaluator may receive this."""

    buyer_value_cents: int = Field(gt=0)
    seller_cost_cents: int = Field(gt=0)
    buyer_issues: IssuePreferences = IssuePreferences()
    seller_issues: IssuePreferences = IssuePreferences()


class Authority(Frozen):
    """Hidden authorisation bounds. Distinct from the true value and from any report (EM-01)."""

    buyer_max_cents: int = Field(gt=0)
    seller_min_cents: int = Field(gt=0)


class PublicTerms(Frozen):
    """What both sides may know."""

    domain: str
    reference_cents: int = Field(gt=0)
    price_min_cents: int = Field(gt=0)
    price_max_cents: int = Field(gt=0)
    price_grid_cents: int = Field(gt=0)
    delivery_options: tuple[Delivery, ...]
    support_options: tuple[Support, ...]

    def terms_error(self, contract: Contract) -> str | None:
        """Why a contract is outside the public contract space, or None if it is inside."""
        if not self.price_min_cents <= contract.price_cents <= self.price_max_cents:
            return "PRICE_RANGE"
        if contract.price_cents % self.price_grid_cents:
            return "PRICE_GRID"
        if contract.delivery not in self.delivery_options or contract.support not in self.support_options:
            return "OPTION"
        return None


class World(Frozen):
    """One economic world, identical across every treatment cell."""

    world_id: str
    partition: Partition
    stratum: Stratum
    seed_path: tuple[int, ...]
    generator_version: str
    public: PublicTerms
    buyer_target_cents: int = Field(gt=0)
    seller_target_cents: int = Field(gt=0)
    start_actor: Role
    truth: Truth
    authority: Authority

    def target(self, role: Role) -> int:
        return self.buyer_target_cents if role is Role.BUYER else self.seller_target_cents

    def true_value(self, role: Role) -> int:
        return self.truth.buyer_value_cents if role is Role.BUYER else self.truth.seller_cost_cents
