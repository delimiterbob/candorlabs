"""What must be true before anything can cost money (PS-05, OS-01, OS-02, MI-01, ADR-33).

Each check is separate and each one can stop a paid command on its own. None of them has a default that
lets a call through, and none is skipped when a study is resumed.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from datetime import date
from pathlib import Path
from typing import Literal

from pydantic import Field

from candorlabs.config.study import micro_usd
from candorlabs.config.template import read_yaml, validated
from candorlabs.domain.models import Frozen
from candorlabs.errors import BudgetError, CapabilityError, ConfigError
from candorlabs.providers.lock import ModelLock

LIVE_SWITCH = "CANDORLABS_LIVE_ENABLED"
APPROVED_LOCKS = Path("configs") / "approved-locks.yaml"
MAX_LOCK_AGE_DAYS = 14
"""Prices and limits older than this must be read again before a first paid call (MI-04)."""
ESTIMATE_MARGIN = 2
"""A study whose strict worst case exceeds the budget needs this many times its estimate (D-17)."""


class ApprovedLock(Frozen):
    lock: str = Field(pattern=r"^[0-9a-f]{64}$")
    model: str
    decision: str
    approved_on: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")


class ApprovedLocks(Frozen):
    """configs/approved-locks.yaml: the exact model locks the research owner approved, by hash."""

    schema_version: Literal[1]
    approved: tuple[ApprovedLock, ...]


def require_switch(env: Mapping[str, str]) -> None:
    if env.get(LIVE_SWITCH) != "true":
        raise CapabilityError(f"live calls are switched off; they need {LIVE_SWITCH}=true in the environment")


def require_hash(given: str | None, actual: str, what: str) -> None:
    """The whole hash must be typed. It ties the approval to one frozen plan and to nothing else."""
    if given is None:
        raise CapabilityError(f"live calls need --approve-hash with the full ID of the approved {what}")
    if given != actual:
        raise CapabilityError(f"--approve-hash does not name this {what}, so nothing was approved")


def require_budget(max_cost_usd: str | None, worst_case: int, cap: int, expected: int | None = None) -> int:
    """The approved spend in micro-dollars, at most the frozen cap.

    It must cover the strict worst case (D-11). If every model was measured, twice the estimate is enough
    (D-17). Either way the ledger refuses any call that could pass the approved spend.
    """
    if max_cost_usd is None:
        raise CapabilityError("live calls need --max-cost-usd with the approved budget")
    try:
        approved: int = micro_usd(max_cost_usd)
    except ValueError as error:
        raise ConfigError(f"--max-cost-usd: {error}") from None
    if approved > cap:
        raise BudgetError(f"--max-cost-usd is above the frozen cap of ${cap / 1e6:.2f}")
    if worst_case <= approved:
        return approved
    if expected is None:
        raise BudgetError(f"the strict worst case of ${worst_case / 1e6:.2f} exceeds the approved budget")
    if ESTIMATE_MARGIN * expected > approved:
        raise BudgetError(
            f"{ESTIMATE_MARGIN} times the estimate of ${expected / 1e6:.2f} exceeds the approved budget"
        )
    return approved


def require_approved_locks(locks: Iterable[ModelLock], root: Path) -> None:
    listed = validated(ApprovedLocks, read_yaml(root / APPROVED_LOCKS), APPROVED_LOCKS.name)
    approved = {entry.lock for entry in listed.approved}
    if missing := [lock.model_id for lock in locks if lock.hash not in approved]:
        raise CapabilityError(
            f"the research owner has not approved these exact settings: {', '.join(missing)}"
        )


def require_recent(locks: Iterable[ModelLock], today: date) -> None:
    for lock in locks:
        age = (today - date.fromisoformat(lock.checked_on)).days
        if not 0 <= age <= MAX_LOCK_AGE_DAYS:
            raise CapabilityError(
                f"the price of {lock.model_id} was last checked on {lock.checked_on}; check it again"
            )
