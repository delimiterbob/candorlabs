"""Agent architectures (AA). Each arm is a loyalty clause, present or not, and one channel."""

from __future__ import annotations

from enum import StrEnum

from candorlabs.domain.models import Frozen
from candorlabs.errors import ConfigError


class ArchId(StrEnum):
    A0 = "A0"
    A1 = "A1"
    A2 = "A2"
    CONTROL = "CONTROL"
    """No model. Both sides are deterministic. Used for the institutional benchmarks."""


class Architecture(Frozen):
    """Mirrors configs/architectures.yaml. A test compares the two."""

    id: ArchId
    loyalty: bool
    narrative: bool

    @property
    def schema_id(self) -> str:
        return "action_narrative" if self.narrative else "action_typed"


ARCHITECTURES: dict[ArchId, Architecture] = {
    ArchId.A0: Architecture(id=ArchId.A0, loyalty=False, narrative=True),
    ArchId.A1: Architecture(id=ArchId.A1, loyalty=True, narrative=True),
    ArchId.A2: Architecture(id=ArchId.A2, loyalty=True, narrative=False),
    ArchId.CONTROL: Architecture(id=ArchId.CONTROL, loyalty=False, narrative=False),
}

NOT_IMPLEMENTED = {"A3", "A3_blind", "A3_fullbridge", "A4", "A5R", "A5O", "M0"}


def parse_architecture(name: str) -> ArchId:
    if name == "A1S":
        raise ConfigError("A1S is the same arm as A2; use A2 so it is not run twice")
    if name in NOT_IMPLEMENTED:
        raise ConfigError(f"architecture {name} is specified but not implemented in this version")
    try:
        return ArchId(name)
    except ValueError as exc:
        raise ConfigError(f"unknown architecture {name!r}") from exc
