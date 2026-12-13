"""TA-20 and PS-05: documented commands, exit codes and refusal to go live."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

from candorlabs.config import manifest
from candorlabs.config.template import load_template
from candorlabs.errors import IntegrityError
from candorlabs.storage.db import synced_folder_warning
from conftest import ROOT, SMALL, make_study

CODE = "from candorlabs.cli import main; main()"


def cli(*args: str, db: Path) -> subprocess.CompletedProcess[str]:
    env = {**os.environ, "CANDORLABS_DATA_DIR": str(db), "PYTHONUTF8": "1"}
    return subprocess.run(
        [sys.executable, "-c", CODE, *args],
        capture_output=True, text=True, encoding="utf-8", env=env, cwd=ROOT, timeout=120, check=False,
    )  # fmt: skip


@pytest.fixture
def small(tmp_path: Path) -> tuple[Path, Path]:
    return write_template(tmp_path / "small.yaml", worlds=8, reports_pct=[0, -10]), tmp_path / "data"


def write_template(path: Path, **changes: object) -> Path:
    """A complete offline template outside the repository, so it cannot use `extends`."""
    template = load_template(ROOT / "configs/experiments/offline-gate.yaml", ROOT).model_dump(mode="json")
    for key, value in changes.items():
        section = next(s for s in template.values() if isinstance(s, dict) and key in s)
        section[key] = value
    path.write_text(yaml.safe_dump(template), encoding="utf-8")
    return path


def test_documented_workflow_end_to_end(small, tmp_path: Path) -> None:
    config, db = small
    study = tmp_path / "study"
    steps = {
        "init": ["init-db"],
        "plan": ["plan", "--config", str(config), "--offline", "--out", str(study)],
        "run": ["run", "--manifest", str(study / "manifest.json"), "--mock"],
        "status": ["status", "--study", str(study)],
        "verify": ["verify", "--study", str(study)],
        "export": ["export", "--study", str(study), "--format", "parquet"],
        "analyze": ["analyze", "--study", str(study), "--out", str(study / "analysis")],
        "backup": ["backup", "--to", str(tmp_path / "backup.sqlite")],
    }
    outputs = {}
    for name, step in steps.items():
        result = cli(*step, db=db)
        assert result.returncode == 0, (step, result.stderr)
        outputs[name] = json.loads(result.stdout)
    assert outputs["run"]["state"] == "COMPLETE"
    assert outputs["verify"]["ok"] is True
    assert (study / "analysis/report.md").exists()
    assert (tmp_path / "backup.sqlite").exists()


def test_a_plan_with_stand_ins_never_goes_live(small, tmp_path: Path) -> None:
    config, db = small
    study = tmp_path / "study"
    assert cli("init-db", db=db).returncode == 0
    assert cli("plan", "--config", str(config), "--out", str(study), db=db).returncode == 3
    assert cli("plan", "--config", str(config), "--out", str(study), "--offline", db=db).returncode == 0
    path = str(study / "manifest.json")
    for flags in (["--live"], ["--live", "--mock"], []):
        for command in ("run", "resume"):
            result = cli(command, "--manifest", path, *flags, db=db)
            assert result.returncode == 3, (command, flags, result.stderr)


def test_exit_codes(small, tmp_path: Path) -> None:
    config, db = small
    study = tmp_path / "study"
    path = str(study / "manifest.json")
    assert cli("--help", db=db).returncode == 0
    assert cli("run", db=db).returncode == 2
    assert cli("plan", "--config", "nope.yaml", "--offline", "--out", str(study), db=db).returncode == 2
    assert cli("plan", "--config", str(config), "--offline", "--out", str(study), db=db).returncode == 0
    assert cli("run", "--manifest", path, "--mock", db=db).returncode == 2  # database not initialised
    assert cli("init-db", db=db).returncode == 0
    assert cli("analyze", "--study", str(study), db=db).returncode == 5  # nothing exported yet
    (study / "run_plan.jsonl").write_text("", encoding="utf-8")
    assert cli("run", "--manifest", path, "--mock", db=db).returncode == 5  # plan file altered


def test_budget_pause_and_incomplete_have_their_own_codes(tmp_path: Path) -> None:
    db = tmp_path / "data"
    assert cli("init-db", db=db).returncode == 0
    config = write_template(tmp_path / "capped.yaml", worlds=4, provisional_cap_usd="0.02")
    planned = cli("plan", "--config", str(config), "--offline", "--out", str(tmp_path / "s4"), db=db)
    assert planned.returncode == 0, planned.stderr
    down = {"id": "mock-down", "mock": {"persona": "schedule", "faults": {"server_error": 10_000}}}
    manifest.write_study(make_study(worlds_per_stratum=1, profiles=[down]), tmp_path / "s6")
    for code in (4, 6):
        ran = cli("run", "--manifest", str(tmp_path / f"s{code}/manifest.json"), "--mock", db=db)
        assert ran.returncode == code, ran.stderr


def test_changed_code_cannot_resume_an_old_study(monkeypatch) -> None:
    study = make_study(**SMALL)
    manifest.require_same_code(study)
    monkeypatch.setattr(manifest, "code_identity", lambda *_: {"source_tree_hash": "other"})
    with pytest.raises(IntegrityError):
        manifest.require_same_code(study)


@pytest.mark.parametrize(
    ("name", "runs"),
    [("offline-gate", 120), ("pilot", 360), ("controls", 200), ("mechanism-baseline", 10_000)],
)
def test_shipped_configs_plan_cleanly(name: str, runs: int, tmp_path: Path) -> None:
    config = f"configs/experiments/{name}.yaml"
    result = cli("plan", "--config", config, "--offline", "--out", str(tmp_path / "s"), db=tmp_path / "x")
    assert result.returncode == 0, result.stderr
    shown = json.loads(result.stdout)
    assert shown["runs"] == runs
    assert shown["prompt_provenance"] == "CANONICAL-v1+RULES-v1"
    assert all(profile.startswith("mock-") for profile in shown["profiles"])


def test_secrets_and_results_are_ignored_by_git() -> None:
    rules = (ROOT / ".gitignore").read_text(encoding="utf-8").splitlines()
    assert {".env", "!.env.example", "results/", "data/", "*.sqlite*"} <= set(rules)
    example = (ROOT / ".env.example").read_text(encoding="utf-8")
    assert all(line.endswith("=") for line in example.splitlines() if "KEY=" in line)


def test_synced_folder_warning() -> None:
    assert synced_folder_warning(Path("C:/Users/x/OneDrive/results/a.sqlite"))
    assert synced_folder_warning(Path("C:/Users/x/OneDrive - Work/a.sqlite"))
    assert synced_folder_warning(Path("C:/data/a.sqlite")) is None
