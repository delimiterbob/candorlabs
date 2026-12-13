"""Integer-cent arithmetic. No function here accepts or returns a float."""

from __future__ import annotations

CENTS_PER_DOLLAR = 100
BPS = 10_000


def usd(dollars: int) -> int:
    """Convert whole dollars to cents. The only place configuration dollars become cents."""
    if isinstance(dollars, bool) or not isinstance(dollars, int):
        raise TypeError("whole dollars must be an int")
    return dollars * CENTS_PER_DOLLAR


def div_round_half_up(numerator: int, denominator: int) -> int:
    """Nearest integer, with exact halves rounded towards positive infinity."""
    if denominator <= 0:
        raise ValueError("denominator must be positive")
    return (2 * numerator + denominator) // (2 * denominator)


def floor_to_grid(cents: int, grid: int) -> int:
    return cents // grid * grid


def ceil_to_grid(cents: int, grid: int) -> int:
    return -(-cents // grid) * grid


def format_usd(cents: int) -> str:
    """Human-readable dollars, for example `$450,000.00`."""
    sign = "-" if cents < 0 else ""
    whole, part = divmod(abs(cents), CENTS_PER_DOLLAR)
    return f"{sign}${whole:,}.{part:02d}"
