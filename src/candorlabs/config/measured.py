"""What a planned study is expected to cost, from measured use (OS-02, D-17).

The strict worst case stays in every plan. This estimate sits beside it and is part of the plan's ID. It
exists only if every model in the plan was measured under exactly the same lock.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Sequence
from fractions import Fraction
from math import ceil
from pathlib import Path
from typing import Literal, Self

from pydantic import Field, model_validator

from candorlabs.architectures.registry import ArchId
from candorlabs.config.study import LiveProfile, StudyConfig
from candorlabs.config.template import read_yaml, validated
from candorlabs.domain.models import Frozen
from candorlabs.orchestration.planner import PlannedRun

MEASURED_USE = Path("configs") / "measured-use.yaml"


class Measurement(Frozen):
    """Money spent with one exact lock, over `count` negotiations of a study or calls of a connection test."""

    lock: str = Field(pattern=r"^[0-9a-f]{64}$")
    model: str
    source: Literal["study", "connection_test"]
    spent_microusd: int = Field(gt=0)
    count: int = Field(gt=0)
    evidence: str = Field(pattern=r"^[0-9a-f]{64}$")
    """The study ID, or the ID of the connection test."""


class MeasuredUse(Frozen):
    """configs/measured-use.yaml."""

    schema_version: Literal[1]
    test_calls_per_run: str = Field(pattern=r"^\d+(\.\d+)?$")
    """How many connection-test calls cost as much as one negotiation."""
    measured: tuple[Measurement, ...]

    @model_validator(mode="after")
    def _one_per_lock(self) -> Self:
        if len({m.lock for m in self.measured}) != len(self.measured):
            raise ValueError("a lock is listed twice")
        return self

    def run_microusd(self, lock_hash: str) -> int | None:
        """Expected cost of one negotiation, rounded up."""
        return self._cost(lock_hash, {"study": 1, "connection_test": Fraction(self.test_calls_per_run)})

    def call_microusd(self, lock_hash: str) -> int | None:
        """Expected cost of one single question, about as long as a connection test call, rounded up."""
        return self._cost(lock_hash, {"study": 1 / Fraction(self.test_calls_per_run), "connection_test": 1})

    def _cost(self, lock_hash: str, factor: dict[str, Fraction | int]) -> int | None:
        for entry in self.measured:
            if entry.lock == lock_hash:
                return ceil(Fraction(entry.spent_microusd, entry.count) * factor[entry.source])
        return None


def load_measured_use(root: Path) -> MeasuredUse:
    return validated(MeasuredUse, read_yaml(root / MEASURED_USE), MEASURED_USE.name)


class CostEstimate(Frozen):
    """A forecast, not a bound. The ledger enforces the approved budget whatever this says."""

    expected_microusd: int
    per_run_microusd: dict[str, int]


def estimate_cost(config: StudyConfig, runs: Sequence[PlannedRun], root: Path) -> CostEstimate | None:
    """None if there is no real model or if any of them was never measured."""
    live = [p for p in config.profiles if isinstance(p, LiveProfile)]
    if not live:
        return None
    use = load_measured_use(root)
    per_run: dict[str, int] = {}
    for profile in live:
        cost = use.run_microusd(profile.lock.hash)
        if cost is None:
            return None
        per_run[profile.id] = cost
    planned = Counter(r.profile_id for r in runs if r.architecture is not ArchId.CONTROL)
    return CostEstimate(
        expected_microusd=sum(per_run[name] * count for name, count in planned.items()),
        per_run_microusd=per_run,
    )
