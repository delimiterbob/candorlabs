"""Shared fixtures. Every test runs with outbound network access blocked."""

from __future__ import annotations

import asyncio
import copy
import json
import socket
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from candorlabs.config.manifest import FrozenStudy, freeze
from candorlabs.config.study import parse_study_config
from candorlabs.config.template import load_offline_study
from candorlabs.orchestration.scheduler import StudyStatus, execute, mock_providers
from candorlabs.providers.base import ModelProvider
from candorlabs.storage.db import connect
from candorlabs.storage.repository import Repository

ROOT = Path(__file__).resolve().parents[1]
GATE = load_offline_study(ROOT / "configs/experiments/offline-gate.yaml", ROOT)
_BASE: dict[str, Any] = {
    **GATE.model_dump(mode="json"),
    "limits": {name: f"{value / 1_000_000:.6f}" for name, value in GATE.limits.model_dump().items()},
    "profiles": [{"id": "mock-schedule", "mock": {"persona": "schedule"}}],
}
_BASE["analysis"]["primary_contrast"] = None


def action(kind: str, **fields: Any) -> str:
    """One reply in the flat wire format. Pass `note` (None is allowed) for the narrative channel."""
    option = "none" if kind == "OFFER" else None
    empty = {"type": kind, "price_cents": None, "delivery": option, "support": option, "offer_id": None}
    return json.dumps({**empty, **fields})


@pytest.fixture(autouse=True)
def no_network(monkeypatch: pytest.MonkeyPatch) -> None:
    """Fail on any connection except the loopback pair that asyncio needs on Windows."""
    real = socket.socket.connect

    def guarded(self: socket.socket, address: Any) -> None:
        if isinstance(address, tuple) and address[0] in {"127.0.0.1", "::1"}:
            return real(self, address)
        raise AssertionError(f"a test tried to open a network connection to {address!r}")

    monkeypatch.setattr(socket.socket, "connect", guarded)
    monkeypatch.setattr(socket.socket, "connect_ex", guarded)


def raw_config(**overrides: Any) -> dict[str, Any]:
    """The resolved offline gate with top-level overrides. Dicts are merged one level deep."""
    raw = copy.deepcopy(_BASE)
    for key, value in overrides.items():
        raw[key] = {**raw[key], **value} if isinstance(value, dict) and key in raw else value
    return raw


def make_study(**overrides: Any) -> FrozenStudy:
    return freeze(parse_study_config(raw_config(**overrides)), ROOT)


SMALL: dict[str, Any] = {"worlds_per_stratum": 1, "reports": [0, -1000], "architectures": ["A1"]}


@pytest.fixture
def db_path(tmp_path: Path) -> Path:
    path = tmp_path / "test.sqlite"
    connect(path, create=True).close()
    return path


@pytest.fixture
def repo(db_path: Path) -> Any:
    connection = connect(db_path)
    yield Repository(connection)
    connection.close()


def run_study(
    repo: Repository,
    study: FrozenStudy,
    providers: dict[str, ModelProvider] | None = None,
    should_stop: Callable[[], bool] = lambda: False,
) -> StudyStatus:
    repo.register(study)
    return asyncio.run(execute(repo, study, providers or mock_providers(study), should_stop=should_stop))
