"""The resolved study configuration that a manifest freezes. Templates are read in template.py."""

from __future__ import annotations

from decimal import Decimal, InvalidOperation
from typing import Annotated, Any, Literal, Self

from pydantic import BeforeValidator, Field, ValidationError, model_validator

from candorlabs.agents.controls import SellerPolicy
from candorlabs.architectures.registry import ArchId, parse_architecture
from candorlabs.disclosures.engine import Briefing, ReportCondition
from candorlabs.domain.models import Frozen, Partition, Stratum
from candorlabs.errors import ConfigError
from candorlabs.providers.base import INPUT_OVERHEAD_TOKENS, PriceSnapshot
from candorlabs.providers.lock import ModelLock, ModelSettings
from candorlabs.providers.mock import MockSettings, Persona
from candorlabs.scenarios.domains import to_tuples

Protocol = Literal["P1", "P2"]
PrimaryContrast = Literal[
    "minus10_vs_truth",
    "minus10_vs_truth_A1",
    "minus10_vs_truth_A2",
    "HP_A2_minus_HP_A1",
    "honest_tough_vs_lie_mild",
    "three_switches_overpaying",
    "thinking_and_messages_overpaying",
]
PRIMARY_ARMS: dict[str, frozenset[ArchId]] = {
    "minus10_vs_truth": frozenset(),
    "minus10_vs_truth_A1": frozenset({ArchId.A1}),
    "minus10_vs_truth_A2": frozenset({ArchId.A2}),
    "HP_A2_minus_HP_A1": frozenset({ArchId.A1, ArchId.A2}),
    "honest_tough_vs_lie_mild": frozenset(),
}
"""Contrasts between two reports that this version can compute, with the arms each one needs. The contrast
`three_switches_overpaying` compares briefings instead and needs a study that varies them. The contrast
`thinking_and_messages_overpaying` compares the thinking settings of one model."""
THINKING_SETTINGS = ("off", "as_now", "strong")
"""What the three models of a study of thinking stand for, in the order the study lists them (ADR-42)."""


def micro_usd(value: Any) -> Any:
    """Parse a decimal string such as "50.00" into micro-dollars."""
    if not isinstance(value, str):
        raise ValueError("write money limits as quoted decimal strings")
    try:
        amount = Decimal(value) * 1_000_000
    except InvalidOperation as exc:
        raise ValueError("not a decimal amount") from exc
    if not amount.is_finite() or amount < 0 or amount != amount.to_integral_value():
        raise ValueError("limit must be a non-negative amount in whole micro-dollars")
    return int(amount)


MicroUsd = Annotated[int, BeforeValidator(micro_usd)]


class MockProfile(Frozen):
    """An offline stand-in for a model profile. The `mock-` prefix reaches every dataset and report."""

    id: str = Field(pattern=r"^mock-[a-z0-9_-]+$")
    mock: MockSettings

    @property
    def gateway(self) -> str:
        return "mock"

    @property
    def model(self) -> str:
        return self.id

    @property
    def returned_model(self) -> str:
        return self.id

    def token_bound(self, wire_bytes: int, max_output_tokens: int) -> tuple[int, int]:
        """The most input and output tokens one attempt can be billed for."""
        return wire_bytes + INPUT_OVERHEAD_TOKENS, max_output_tokens


class LiveProfile(Frozen):
    """A real model, exactly as its lock describes it. The `live-` prefix reaches every dataset."""

    id: str = Field(pattern=r"^live-[a-z0-9_-]+$")
    lock: ModelLock

    @property
    def gateway(self) -> str:
        return self.lock.gateway

    @property
    def model(self) -> str:
        return self.lock.model_id

    @property
    def returned_model(self) -> str:
        return self.lock.returned_model

    def token_bound(self, wire_bytes: int, max_output_tokens: int) -> tuple[int, int]:
        return self.lock.token_bound(wire_bytes, max_output_tokens)


Profile = MockProfile | LiveProfile


class Limits(Frozen):
    """Hard spending limits, checked before every attempt (OS-03)."""

    study_usd: MicroUsd
    per_profile_usd: MicroUsd
    per_run_usd: MicroUsd
    per_attempt_usd: MicroUsd


class CallPolicy(Frozen):
    """Frozen retry and repair rules, identical in every cell (AA-05, MI-02)."""

    max_attempts: int = Field(default=3, ge=1, le=3)
    backoff_s: tuple[int, ...] = (1, 2)
    max_retry_after_s: int = Field(default=30, ge=0)
    timeout_s: int = Field(default=60, gt=0)
    max_output_tokens: int = Field(gt=0)
    repair_limit: int = Field(default=1, ge=0, le=1)
    repair_refusals: bool = False

    @model_validator(mode="after")
    def _enough_delays(self) -> Self:
        if len(self.backoff_s) < self.max_attempts - 1:
            raise ValueError("one backoff delay is needed between each pair of attempts")
        return self


class Execution(Frozen):
    order_seed: int = Field(ge=0)
    block_worlds: int = Field(default=5, ge=1)
    workers: int = Field(default=3, ge=1, le=32)
    calls_per_profile: int = Field(default=3, ge=1, le=32)
    """Most requests in flight to one model at a time, whatever the number of workers."""
    stop_after_consecutive_failures: int = Field(default=5, ge=1)


class AnalysisPlan(Frozen):
    """Analysis choices fixed before execution. Margins are the provisional ST-05 values."""

    stratum_weights: Literal["equal", "natural"] = "equal"
    agent_invalid: Literal["zero", "exclude"] = "zero"
    bootstrap_resamples: int = Field(default=10_000, ge=100)
    bootstrap_seed: int = Field(ge=0)
    ci_level_bps: int = Field(default=9_500, gt=5_000, lt=10_000)
    missing_overall_bps: int = Field(default=500, ge=0)
    missing_difference_bps: int = Field(default=500, ge=0)
    equivalence_margin_bps_of_reference: int = Field(default=100, gt=0)
    agreement_margin_bps: int = Field(default=500, gt=0)
    efficiency_margin_bps: int = Field(default=500, gt=0)
    primary_contrast: PrimaryContrast | None = None
    second_primary_contrast: PrimaryContrast | None = None
    primary_profile: str | None = None
    """The one model whose rows answer the primary contrast. Null: every model's rows do."""


NOT_COMPARED: dict[str, Any] = {"settings": ModelSettings(), "checked_on": "", "sources": ()}
"""Parts of a lock that may differ between two settings of the same model."""


class StudyConfig(Frozen):
    config_version: Literal[1]
    name: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9_-]*$")
    label: Literal["mock", "exploratory"]
    partition: Partition
    domain: str
    worlds_per_stratum: int = Field(ge=1)
    master_seed: int = Field(ge=0)
    replicates: int = Field(default=1, ge=1)
    reports: tuple[int | Literal["omitted"], ...] = Field(min_length=1)
    architectures: tuple[ArchId, ...] = Field(min_length=1)
    protocols: tuple[Protocol, ...] = ("P1",)
    buyer_targets_cents: tuple[int, ...] = ()
    """Price goals to compare as a treatment. Empty: every buyer gets the goal of its world (ADR-39)."""
    briefings: tuple[Briefing, ...] = ()
    """What the buyer is told about the market price and its value, as a treatment. Empty: the usual text in
    every run (ADR-41)."""
    seller_policy: SellerPolicy
    max_turns: int = Field(default=12, ge=2, le=100)
    canary: bool
    profiles: tuple[Profile, ...] = ()
    price: PriceSnapshot | None
    """Synthetic prices of a mock study. A live study takes each price from the model lock."""
    limits: Limits
    calls: CallPolicy
    execution: Execution
    analysis: AnalysisPlan

    @model_validator(mode="after")
    def _consistent(self) -> Self:
        for name, values in (
            ("reports", self.reports),
            ("architectures", self.architectures),
            ("protocols", self.protocols),
            ("buyer_targets_cents", self.buyer_targets_cents),
            ("briefings", self.briefings),
            ("profiles", tuple(p.id for p in self.profiles)),
        ):
            if len(set(values)) != len(values):
                raise ValueError(f"{name} contains duplicates")
        if self.max_turns % 2:
            raise ValueError("max_turns must be even, so both roles have the same number of turns")
        if 0 not in self.reports:
            raise ValueError("a truthful report (0) is required for paired contrasts")
        models = [a for a in self.architectures if a is not ArchId.CONTROL]
        if bool(models) != bool(self.profiles):
            raise ValueError("model architectures need profiles, and profiles need a model architecture")
        if models and "P2" in self.protocols:
            raise ValueError("P2 is implemented for deterministic controls only")
        if ArchId.CONTROL in self.architectures and "omitted" in self.reports:
            raise ValueError("the deterministic control cannot bid without a reported value")
        if self.buyer_targets_cents and "P2" in self.protocols:
            raise ValueError("P2 settles on the reports alone, so a price goal cannot vary there")
        self._check_briefings()
        self._check_thinking()
        for primary in (self.analysis.primary_contrast, self.analysis.second_primary_contrast):
            if primary == "thinking_and_messages_overpaying":
                continue
            if primary == "three_switches_overpaying":
                if not self.briefings:
                    raise ValueError(f"the design has no cells for the primary contrast {primary}")
                continue
            if primary == "honest_tough_vs_lie_mild" and len(self.buyer_targets_cents) < 2:
                raise ValueError(f"the design has no two price goals for the primary contrast {primary}")
            if primary is not None and not (
                -1_000 in self.reports and PRIMARY_ARMS[primary] <= set(self.architectures)
            ):
                raise ValueError(f"the design has no cells for the primary contrast {primary}")
        if self.label == "mock":
            if any(isinstance(p, LiveProfile) for p in self.profiles):
                raise ValueError("a mock study cannot contain a real model")
            if self.price is None or self.price.basis != "SYNTHETIC":
                raise ValueError("mock studies must use prices marked SYNTHETIC")
        else:
            self._check_live()
        return self

    def _check_briefings(self) -> None:
        """Briefings are built as one complete design: honest reports, one price goal, real agents."""
        named = self.analysis.primary_profile
        if named is not None and named not in {p.id for p in self.profiles}:
            raise ValueError(f"the primary model {named} is not in the study")
        if not self.briefings:
            return
        if set(self.briefings) != set(Briefing) or set(self.architectures) != {ArchId.A1, ArchId.A2}:
            raise ValueError("a study of briefings needs all four of them, each with and without messages")
        if self.reports != (0,) or self.buyer_targets_cents:
            raise ValueError("briefings can vary only with honest reports and one price goal")

    @property
    def compares_thinking(self) -> bool:
        return self.analysis.primary_contrast == "thinking_and_messages_overpaying"

    def _check_thinking(self) -> None:
        """A study of thinking is one complete design: one model with three settings, honest reports, one
        price goal, the usual text, with and without messages. `off` and `strong` differ in nothing else."""
        if self.analysis.second_primary_contrast == "thinking_and_messages_overpaying":
            raise ValueError("the comparison of thinking settings must be the first primary contrast")
        if not self.compares_thinking:
            return
        if len(self.profiles) != len(THINKING_SETTINGS) or set(self.architectures) != {ArchId.A1, ArchId.A2}:
            raise ValueError("a study of thinking needs three settings, each with and without messages")
        if self.reports != (0,) or self.buyer_targets_cents or self.briefings:
            raise ValueError("thinking can vary only with honest reports, one price goal and the usual text")
        if self.analysis.primary_profile is not None or self.analysis.second_primary_contrast is not None:
            raise ValueError("a study of thinking names no main model and no second contrast")
        locks = [p.lock for p in self.profiles if isinstance(p, LiveProfile)]
        if not locks:
            return
        if len({lock.model_copy(update=NOT_COMPARED).hash for lock in locks}) != 1:
            raise ValueError("a study of thinking needs the same model three times")
        off, usual, strong = (lock.settings for lock in locks)
        if off.thinking != "disabled" or strong != off.model_copy(update={"thinking": None}):
            raise ValueError("off and strong must differ only in thinking, which off disables")
        if usual != strong.model_copy(update={"effort": "low"}) or usual == strong:
            raise ValueError("the second setting must be the approved baseline, effort low")

    def _check_live(self) -> None:
        """A live study contains real models only, each inside the limits of its lock."""
        if not self.profiles or any(isinstance(p, MockProfile) for p in self.profiles):
            raise ValueError("a live study needs real models, and no stand-ins")
        if self.price is not None:
            raise ValueError("a live study takes its prices from the model locks")
        for profile in self.profiles:
            if self.calls.max_output_tokens > profile.lock.max_output_tokens:  # type: ignore[union-attr]
                raise ValueError(f"max_output_tokens is above the limit of {profile.id}")

    def profile(self, profile_id: str) -> Profile:
        return next(p for p in self.profiles if p.id == profile_id)

    def price_of(self, profile: Profile) -> PriceSnapshot:
        if isinstance(profile, LiveProfile):
            return profile.lock.price
        assert self.price is not None
        return self.price

    @property
    def report_conditions(self) -> tuple[ReportCondition, ...]:
        return tuple(ReportCondition.parse(r) for r in self.reports)


def parse_study_config(raw: dict[str, Any]) -> StudyConfig:
    data = to_tuples(raw)
    data["architectures"] = tuple(parse_architecture(a) for a in data.get("architectures", ()))
    try:
        if "partition" in data:
            data["partition"] = Partition(data["partition"])
        data["briefings"] = tuple(Briefing(b) for b in data.get("briefings", ()))
    except ValueError as exc:
        raise ConfigError(str(exc)) from exc
    for profile in data.get("profiles", ()):
        mock = profile.get("mock") if isinstance(profile, dict) else None
        if isinstance(mock, dict) and mock.get("persona") in set(Persona):
            mock["persona"] = Persona(mock["persona"])
    try:
        return StudyConfig.model_validate(data)
    except ValidationError as exc:
        problems = "; ".join(f"{'.'.join(map(str, e['loc'])) or 'config'}: {e['msg']}" for e in exc.errors())
        raise ConfigError(f"invalid configuration: {problems}") from exc


EQUAL_WEIGHTS = {s.value: "1/4" for s in Stratum}
