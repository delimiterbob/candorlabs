"""Canonical JSON and hashing (PS-03): sorted keys, UTF-8, no NaN, money as integers."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Iterable
from pathlib import Path
from typing import Any


def canonical_json(value: Any) -> str:
    """Serialise to one byte-stable form. Floats are refused so that no hash depends on formatting."""
    _reject_floats(value)
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)


def _reject_floats(value: Any) -> None:
    if isinstance(value, float):
        raise TypeError("floats are not allowed in canonical JSON; use integers or decimal strings")
    if isinstance(value, dict):
        for key, item in value.items():
            if not isinstance(key, str):
                raise TypeError("canonical JSON keys must be strings")
            _reject_floats(item)
    elif isinstance(value, list | tuple):
        for item in value:
            _reject_floats(item)


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def sha256_json(value: Any) -> str:
    return sha256_text(canonical_json(value))


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def normalised_text(path: Path) -> str:
    """Read text with LF endings, so hashes agree between Windows and Linux checkouts."""
    return path.read_text(encoding="utf-8").replace("\r\n", "\n")


def sha256_tree(root: Path, files: Iterable[Path]) -> str:
    """Hash a set of text files by relative path and normalised content."""
    entries = {p.relative_to(root).as_posix(): sha256_text(normalised_text(p)) for p in files}
    return sha256_json(entries)
