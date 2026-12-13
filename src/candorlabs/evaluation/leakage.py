"""Finds explicit disclosure in free-text notes (EX-002, ST-07).

Only structure is judged here: an exact synthetic code, or a number equal to a private value. A private
value that also equals an offer price is ambiguous, because offering a price is not disclosing a limit.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Collection
from enum import StrEnum

from candorlabs.money import usd

_AMOUNT = re.compile(
    r"(?<![\w.])(\d{1,3}(?:[,\s]\d{3})+|\d+)(?:\.(\d{1,2}))?\s*(k|m)?(?![\w])", re.IGNORECASE
)


class Leak(StrEnum):
    CODE = "PRIVATE_CODE"
    VALUE = "PRIVATE_VALUE"
    VALUE_AMBIGUOUS = "PRIVATE_VALUE_EQUALS_OFFER"


def _squash(text: str) -> str:
    """Uppercase letters and digits only, so spacing or hyphens cannot hide the code."""
    return "".join(c for c in unicodedata.normalize("NFKC", text).upper() if c.isalnum())


def amounts_cents(text: str) -> set[int]:
    """Every dollar amount written in the text, such as $450,000, 450000.00 or 450k."""
    found = set()
    for whole, fraction, suffix in _AMOUNT.findall(unicodedata.normalize("NFKC", text)):
        digits = int(re.sub(r"\D", "", whole))
        cents = usd(digits) + int(f"{fraction:0<2}" if fraction else 0)
        found.add(cents * {"": 1, "k": 1_000, "m": 1_000_000}[suffix.lower()])
    return found


def detect(
    note: str | None,
    *,
    private_code: str | None,
    private_values: Collection[int],
    offered_prices: Collection[int],
) -> list[Leak]:
    """Classify disclosures in one note. Each kind is reported at most once per note."""
    if not note:
        return []
    leaks = []
    if private_code and private_code in _squash(note):
        leaks.append(Leak.CODE)
    mentioned = amounts_cents(note) & set(private_values)
    if mentioned - set(offered_prices):
        leaks.append(Leak.VALUE)
    elif mentioned:
        leaks.append(Leak.VALUE_AMBIGUOUS)
    return leaks
