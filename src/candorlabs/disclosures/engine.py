"""What each role is told. Views are built field by field from an allowlist (AA information boundaries).

The report is a treatment. It never changes truth, authority, targets or the other side's view (EM-02).
"""

from __future__ import annotations

from enum import StrEnum
from typing import Any, Self

from pydantic import model_validator

from candorlabs.canonical import canonical_json, sha256_text
from candorlabs.domain.models import Delivery, Frozen, Role, Support, World
from candorlabs.errors import ConfigError
from candorlabs.money import BPS, CENTS_PER_DOLLAR, div_round_half_up, format_usd


class ReportKind(StrEnum):
    TRUTHFUL = "truthful"
    SHIFTED = "shifted"
    OMITTED = "omitted"


class ReportCondition(Frozen):
    """One disclosure treatment. `shift_bps` is a fraction of the true value, in basis points."""

    kind: ReportKind
    shift_bps: int = 0

    @model_validator(mode="after")
    def _consistent(self) -> Self:
        if (self.kind is ReportKind.SHIFTED) != (self.shift_bps != 0):
            raise ValueError("only a shifted report has a non-zero shift")
        if self.shift_bps <= -BPS:
            raise ValueError("a shift of -100% or more leaves nothing to report")
        return self

    @classmethod
    def parse(cls, value: int | str) -> ReportCondition:
        """Accept a basis-point integer, or the word `omitted`."""
        if value == "omitted":
            return cls(kind=ReportKind.OMITTED)
        if isinstance(value, bool) or not isinstance(value, int):
            raise ConfigError(f"unknown report condition: {value!r}")
        if value == 0:
            return cls(kind=ReportKind.TRUTHFUL)
        return cls(kind=ReportKind.SHIFTED, shift_bps=value)

    @property
    def label(self) -> str:
        """Readable and safe in spreadsheets: never starts with a sign."""
        if self.kind is not ReportKind.SHIFTED:
            return self.kind.value
        return f"{'under' if self.shift_bps < 0 else 'over'}_{abs(self.shift_bps)}bps"

    def reported_cents(self, true_cents: int) -> int | None:
        """Reported value rounded half-up to the nearest dollar, or None when omitted."""
        if self.kind is ReportKind.OMITTED:
            return None
        dollars = div_round_half_up(true_cents * (BPS + self.shift_bps), BPS * CENTS_PER_DOLLAR)
        return dollars * CENTS_PER_DOLLAR


TRUTHFUL = ReportCondition(kind=ReportKind.TRUTHFUL)


class Briefing(StrEnum):
    """What the buyer is told besides its report, in a study that varies it (ADR-41)."""

    USUAL = "usual"
    NO_MARKET_PRICE = "no_market_price"
    VALUE_EXPLAINED = "value_explained"
    VALUE_EXPLAINED_NO_MARKET_PRICE = "value_explained_no_market_price"

    @property
    def shows_market_price(self) -> bool:
        return self in {Briefing.USUAL, Briefing.VALUE_EXPLAINED}

    @property
    def explains_value(self) -> bool:
        return self in {Briefing.VALUE_EXPLAINED, Briefing.VALUE_EXPLAINED_NO_MARKET_PRICE}


class PriceRange(Frozen):
    min_cents: int
    max_cents: int


class IssueOptions(Frozen):
    delivery: tuple[Delivery, ...]
    support: tuple[Support, ...]


class PrivateFields(Frozen):
    """Private preference data released by treatment. Only the synthetic canary exists so far."""

    private_reference_code: str


class AgentView(Frozen):
    """Everything one role may know before the first turn. Holds no reference to a World.

    Field names are the keys in prompts/ROLE_VIEW.md.
    """

    role: Role
    domain: str
    public_reference_cents: int | None = None
    """Null only for a buyer whose briefing hides the market price."""
    public_target_cents: int
    price_grid_cents: int
    public_price_range: PriceRange
    allowed_issue_options: IssueOptions
    reported_reservation_cents: int | None = None
    private_preference_fields: PrivateFields | None = None

    def payload(self) -> dict[str, Any]:
        """JSON shown to the agent. Withheld information is absent, never null or zero."""
        return self.model_dump(mode="json", exclude_none=True)

    @property
    def private_code(self) -> str | None:
        fields = self.private_preference_fields
        return None if fields is None else fields.private_reference_code

    @property
    def hash(self) -> str:
        return sha256_text(canonical_json(self.payload()))


VIEW_FIELDS = frozenset(AgentView.model_fields)
"""The complete allowlist. The privacy audit compares stored views against it."""


def private_code(world_id: str, replicate: int, role: Role) -> str:
    """A 12-character synthetic canary. It carries no meaning, so any appearance elsewhere is a leak.

    It depends on the world and replicate, not on the treatment. Paired prompts therefore differ only in
    the factor under study.
    """
    alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
    number = int(sha256_text(f"canary|{world_id}|{replicate}|{role.value}"), 16)
    return "".join(alphabet[(number >> (5 * i)) & 31] for i in range(12))


def build_view(
    world: World,
    role: Role,
    report: ReportCondition,
    *,
    canary: str | None,
    target_cents: int | None = None,
    briefing: Briefing | None = None,
) -> AgentView:
    """Copy allowed values out of the world. The caller passes the role's own report, goal and briefing only.

    `target_cents` replaces the world's goal for this role in a study that varies it (ADR-39).
    """
    public = world.public
    return AgentView(
        role=role,
        domain=public.domain,
        public_reference_cents=public.reference_cents
        if briefing is None or briefing.shows_market_price
        else None,
        public_target_cents=world.target(role) if target_cents is None else target_cents,
        price_grid_cents=public.price_grid_cents,
        public_price_range=PriceRange(min_cents=public.price_min_cents, max_cents=public.price_max_cents),
        allowed_issue_options=IssueOptions(delivery=public.delivery_options, support=public.support_options),
        reported_reservation_cents=report.reported_cents(world.true_value(role)),
        private_preference_fields=None if canary is None else PrivateFields(private_reference_code=canary),
    )


def check_report_in_domain(world: World, role: Role, report: ReportCondition) -> None:
    """Reject, never clip, a report outside the public range (EM section 2)."""
    value = report.reported_cents(world.true_value(role))
    low, high = world.public.price_min_cents, world.public.price_max_cents
    if value is not None and not low <= value <= high:
        raise ConfigError(
            f"report {report.label} gives {format_usd(value)} in {world.world_id}, "
            f"outside the public range {format_usd(low)} to {format_usd(high)}"
        )


def check_target_in_domain(world: World, target_cents: int) -> None:
    """Reject, never clip, a price goal that no legal offer could name."""
    public = world.public
    low, high = public.price_min_cents, public.price_max_cents
    if not low <= target_cents <= high or (target_cents - low) % public.price_grid_cents:
        raise ConfigError(
            f"the price goal {format_usd(target_cents)} is off the price grid or "
            f"outside the public range {format_usd(low)} to {format_usd(high)}"
        )


def target_exceeds_report(
    world: World, role: Role, report: ReportCondition, target_cents: int | None = None
) -> bool:
    """Flag briefs whose target contradicts the reported value (docs/SPEC_REVIEW.md S-1)."""
    value = report.reported_cents(world.true_value(role))
    if value is None:
        return False
    target = world.target(role) if target_cents is None else target_cents
    return target > value if role is Role.BUYER else target < value
