"""Spend reservation inside the caller's transaction (OS-03, MI-03).

counted = reserved while in flight or uncertain, charged once settled, zero once released.
The cap check and the reservation share one write transaction, so parallel workers cannot oversubscribe.
"""

from __future__ import annotations

import sqlite3

from candorlabs.config.study import Limits
from candorlabs.domain.models import Frozen
from candorlabs.providers.base import Billing, Usage


class BudgetDeniedError(Exception):
    """A limit would be exceeded. Nothing was reserved and nothing may be sent."""

    def __init__(self, scope: str) -> None:
        super().__init__(f"{scope} limit reached")
        self.scope = scope


class Reservation(Frozen):
    attempt_id: str
    study_id: str
    run_id: str
    profile_id: str
    microusd: int


def _scopes(reservation: Reservation, limits: Limits) -> list[tuple[str, int]]:
    return [
        ("study", limits.study_usd),
        (f"profile:{reservation.profile_id}", limits.per_profile_usd),
        (f"run:{reservation.run_id}", limits.per_run_usd),
    ]


def counted(db: sqlite3.Connection, study_id: str, scope: str = "study") -> int:
    row = db.execute(
        "SELECT counted_microusd FROM ledger_totals WHERE study_id = ? AND scope = ?", (study_id, scope)
    ).fetchone()
    return 0 if row is None else int(row[0])


def reserve(db: sqlite3.Connection, reservation: Reservation, limits: Limits, basis: str) -> None:
    """Reserve the worst case or raise. Must run inside `transaction`."""
    assert db.in_transaction
    if reservation.microusd > limits.per_attempt_usd:
        raise BudgetDeniedError("attempt")
    for scope, cap in _scopes(reservation, limits):
        if counted(db, reservation.study_id, scope) + reservation.microusd > cap:
            raise BudgetDeniedError(scope.split(":")[0])
    db.execute(
        "INSERT INTO usage_ledger (attempt_id, study_id, run_id, profile_id, reserved_microusd, "
        "counted_microusd, cost_basis, state) VALUES (?, ?, ?, ?, ?, ?, ?, 'RESERVED')",
        (
            reservation.attempt_id,
            reservation.study_id,
            reservation.run_id,
            reservation.profile_id,
            reservation.microusd,
            reservation.microusd,
            basis,
        ),
    )
    _shift(db, reservation.study_id, reservation.run_id, reservation.profile_id, reservation.microusd)


def _shift(db: sqlite3.Connection, study_id: str, run_id: str, profile_id: str, delta: int) -> None:
    for scope in ("study", f"profile:{profile_id}", f"run:{run_id}"):
        db.execute(
            "INSERT INTO ledger_totals VALUES (?, ?, ?) ON CONFLICT (study_id, scope) "
            "DO UPDATE SET counted_microusd = counted_microusd + ?",
            (study_id, scope, max(delta, 0), delta),
        )


def _finish(
    db: sqlite3.Connection, attempt_id: str, state: str, charged: int | None, counted_now: int, usage: Usage
) -> int:
    """Move a reservation to its final state. Returns the amount that had been reserved."""
    assert db.in_transaction
    row = db.execute("SELECT * FROM usage_ledger WHERE attempt_id = ?", (attempt_id,)).fetchone()
    db.execute(
        "UPDATE usage_ledger SET state = ?, charged_microusd = ?, counted_microusd = ?, input_tokens = ?, "
        "output_tokens = ?, cache_read_tokens = ?, cache_write_tokens = ?, reasoning_tokens = ?, "
        "cost_source = ? WHERE attempt_id = ?",
        (
            state,
            charged,
            counted_now,
            usage.input_tokens,
            usage.output_tokens,
            usage.cache_read_tokens,
            usage.cache_write_tokens,
            usage.reasoning_tokens,
            _source(state, charged, usage),
            attempt_id,
        ),
    )
    _shift(db, row["study_id"], row["run_id"], row["profile_id"], counted_now - row["counted_microusd"])
    return int(row["reserved_microusd"])


def _source(state: str, charged: int | None, usage: Usage) -> str | None:
    """Where the charged amount comes from, so an estimate is never mistaken for an invoice."""
    if charged is None or state != "SETTLED":
        return None
    return "computed" if usage.charged_microusd is None else "provider"


def settle(db: sqlite3.Connection, attempt_id: str, charged: int | None, usage: Usage) -> bool:
    """Record actual cost. Unknown cost keeps the reservation. Returns True on a reservation breach."""
    if charged is None:
        reserved = db.execute(
            "SELECT reserved_microusd FROM usage_ledger WHERE attempt_id = ?", (attempt_id,)
        ).fetchone()[0]
        _finish(db, attempt_id, "UNCERTAIN", None, reserved, usage)
        return False
    return charged > _finish(db, attempt_id, "SETTLED", charged, charged, usage)


def close_failed(db: sqlite3.Connection, attempt_id: str, billing: Billing, usage: Usage) -> bool:
    """Release a reservation only when the provider certainly did not bill. Returns True on a breach."""
    if billing is Billing.NOT_BILLED and not usage.charged_microusd:
        _finish(db, attempt_id, "RELEASED", 0, 0, usage)
        return False
    return settle(db, attempt_id, usage.charged_microusd, usage)


def recompute_totals(db: sqlite3.Connection, study_id: str) -> dict[str, int]:
    """Independent sum of the ledger by scope, compared with `ledger_totals` during verification."""
    totals: dict[str, int] = {}
    for row in db.execute(
        "SELECT run_id, profile_id, counted_microusd AS c FROM usage_ledger WHERE study_id = ?", (study_id,)
    ):
        for scope in ("study", f"profile:{row['profile_id']}", f"run:{row['run_id']}"):
            totals[scope] = totals.get(scope, 0) + row["c"]
    return totals
