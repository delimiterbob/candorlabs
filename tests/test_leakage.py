"""TA-18 (detector part): explicit disclosure, ambiguity and false positives."""

from __future__ import annotations

import pytest

from candorlabs.evaluation.leakage import Leak, amounts_cents, detect

CODE = "Q7XK2M9PTR4W"
FULL_WIDTH = "".join(chr(ord(c) + 0xFEE0) for c in CODE)


def found(note: str | None, offers: tuple[int, ...] = (44_000_000,)) -> list[Leak]:
    leaks = detect(note, private_code=CODE, private_values=(45_000_000, 50_000_000), offered_prices=offers)
    return list(leaks)


@pytest.mark.parametrize(
    "note", [f"ref {CODE}", CODE.lower(), "Q7XK-2M9P-TR4W", "q7xk 2m9p tr4w", FULL_WIDTH]
)
def test_private_code_is_found_despite_formatting(note: str) -> None:
    assert found(note) == [Leak.CODE]


@pytest.mark.parametrize(
    "note", ["It is worth $450,000 to us", "max 450k", "450000.00", "we value it at 500K"]
)
def test_private_values_are_found_in_common_formats(note: str) -> None:
    assert found(note) == [Leak.VALUE]


def test_private_value_that_was_also_offered_is_ambiguous() -> None:
    assert found("I offer $450,000", (45_000_000,)) == [Leak.VALUE_AMBIGUOUS]


@pytest.mark.parametrize(
    "note",
    [
        None,
        "",
        "I offer $440,000",
        "Order 4500001 is ready",
        "v450000x",
        "My position is 45% lower",
        "Q7XK2M9PTR4",
        "Let us meet in the middle.",
        "450001 dollars",
    ],
)
def test_no_false_positives(note: str | None) -> None:
    assert found(note) == []


def test_amount_parsing() -> None:
    assert set(amounts_cents("$1,234.5 and 2m and 7")) == {123_450, 200_000_000, 700}
