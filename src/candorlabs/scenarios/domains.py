"""Domain definitions, loaded from configs/domains.yaml in whole dollars and converted to cents once."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Self

import yaml
from pydantic import Field, model_validator

from candorlabs.domain.models import Delivery, Frozen, PublicTerms, Stratum, Support
from candorlabs.errors import ConfigError
from candorlabs.money import usd

Range = tuple[int, int]


class IssueSets(Frozen):
    buyer_expedited: tuple[int, ...] = Field(min_length=1)
    buyer_premium: tuple[int, ...] = Field(min_length=1)
    seller_expedited: tuple[int, ...] = Field(min_length=1)
    seller_premium: tuple[int, ...] = Field(min_length=1)


class DomainSpec(Frozen):
    """One synthetic market. Amounts are whole dollars until `public_terms` converts them."""

    name: str
    code: int = Field(gt=0)
    buyer_value: Range
    seller_cost: Range
    reference: int = Field(gt=0)
    buyer_target: int = Field(gt=0)
    seller_target: int = Field(gt=0)
    price_range: Range
    price_grid: int = Field(gt=0)
    stratum_bounds: Range
    delivery_options: tuple[Delivery, ...] = ("none",)
    support_options: tuple[Support, ...] = ("none",)
    issue_sets: IssueSets | None = None

    @model_validator(mode="after")
    def _check(self) -> Self:
        for low, high in (self.buyer_value, self.seller_cost, self.price_range, self.stratum_bounds):
            if low >= high:
                raise ValueError("ranges must be increasing")
        low, high = self.price_range
        if any(p % self.price_grid for p in (low, high, self.buyer_target, self.seller_target)):
            raise ValueError("price range and targets must lie on the price grid")
        if not (low <= self.buyer_target <= high and low <= self.seller_target <= high):
            raise ValueError("targets must lie inside the public price range")
        return self

    @property
    def multi_issue(self) -> bool:
        return self.issue_sets is not None

    def stratum_of(self, gap_dollars: int) -> Stratum:
        if gap_dollars < 0:
            return Stratum.NEGATIVE
        small, medium = self.stratum_bounds
        if gap_dollars <= small:
            return Stratum.SMALL
        return Stratum.MEDIUM if gap_dollars <= medium else Stratum.WIDE

    def public_terms(self) -> PublicTerms:
        return PublicTerms(
            domain=self.name,
            reference_cents=usd(self.reference),
            price_min_cents=usd(self.price_range[0]),
            price_max_cents=usd(self.price_range[1]),
            price_grid_cents=usd(self.price_grid),
            delivery_options=self.delivery_options,
            support_options=self.support_options,
        )

    def natural_stratum_counts(self) -> dict[Stratum, int]:
        """Exact number of whole-dollar (B, S) pairs per stratum under the raw independent uniforms."""
        counts = dict.fromkeys(Stratum, 0)
        s_low, s_high = self.seller_cost
        small, medium = self.stratum_bounds
        edges = {Stratum.SMALL: (0, small), Stratum.MEDIUM: (small + 1, medium)}
        for b in range(self.buyer_value[0], self.buyer_value[1] + 1):
            negative = max(0, s_high - max(s_low, b + 1) + 1)
            counts[Stratum.NEGATIVE] += negative
            inner = 0
            for stratum, (lo, hi) in edges.items():
                n = max(0, min(s_high, b - lo) - max(s_low, b - hi) + 1)
                counts[stratum] += n
                inner += n
            counts[Stratum.WIDE] += (s_high - s_low + 1) - negative - inner
        return counts


def load_domains(path: Path) -> dict[str, DomainSpec]:
    raw: dict[str, Any] = yaml.safe_load(path.read_text(encoding="utf-8"))
    try:
        return {
            name: DomainSpec.model_validate({"name": name, **to_tuples(body)}, strict=True)
            for name, body in raw["domains"].items()
        }
    except (KeyError, ValueError) as exc:
        raise ConfigError(f"invalid domain file {path.name}: {exc}") from exc


def to_tuples(value: Any) -> Any:
    """YAML sequences arrive as lists; strict models want tuples."""
    if isinstance(value, dict):
        return {k: to_tuples(v) for k, v in value.items()}
    return tuple(to_tuples(v) for v in value) if isinstance(value, list) else value
