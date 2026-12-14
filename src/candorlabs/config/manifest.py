"""Freezes a study into an immutable manifest (PS-04).

`design_hash` covers everything that defines the study except the plan. Run IDs derive from it.
`study_id` is the hash of the whole manifest body, including the plan hash. Approval is never part of
the manifest, which avoids the circular reference described in docs/SPEC_REVIEW.md F-03.
"""

from __future__ import annotations

import json
from importlib.metadata import version
from pathlib import Path
from typing import Any

from pydantic import TypeAdapter

from candorlabs.canonical import canonical_json, sha256_json, sha256_text
from candorlabs.config.assets import code_identity, load_prompts, load_schemas, project_root
from candorlabs.config.measured import estimate_cost
from candorlabs.config.study import LiveProfile, StudyConfig
from candorlabs.domain.models import Frozen, Stratum, World
from candorlabs.errors import ConfigError, IntegrityError
from candorlabs.orchestration.planner import PlannedRun, bound_cost, plan_runs
from candorlabs.protocols import alternating, midpoint
from candorlabs.scenarios.domains import load_domains
from candorlabs.scenarios.generator import GENERATOR_VERSION, WorldSpec, generate_worlds, truth_hash

MANIFEST_VERSION = 1
MANIFEST_FILE, WORLDS_FILE, PLAN_FILE = "manifest.json", "worlds.restricted.jsonl", "run_plan.jsonl"


class FrozenStudy(Frozen):
    """A verified manifest with its worlds and plan."""

    study_id: str
    body: dict[str, Any]
    config: StudyConfig
    prompts: dict[str, str]
    worlds: tuple[World, ...]
    runs: tuple[PlannedRun, ...]


def _lines(items: list[dict[str, Any]]) -> str:
    return "".join(canonical_json(item) + "\n" for item in items)


def _config_json(config: StudyConfig) -> dict[str, Any]:
    data: dict[str, Any] = config.model_dump(mode="json")
    return data


def freeze(config: StudyConfig, root: Path | None = None) -> FrozenStudy:
    """Generate worlds and plan, and bind them to the code, prompts and schemas in use."""
    root = root or project_root()
    domains = load_domains(root / "configs" / "domains.yaml")
    if config.domain not in domains:
        raise ConfigError(f"unknown domain {config.domain!r}")
    domain = domains[config.domain]
    if domain.multi_issue:
        raise ConfigError("multi-issue negotiation is not implemented in this version (Phase 5)")
    prompts = load_prompts(root, briefings=bool(config.briefings))
    schemas = load_schemas(root)
    spec = WorldSpec(
        partition=config.partition,
        per_stratum=config.worlds_per_stratum,
        master_seed=config.master_seed,
    )
    worlds = generate_worlds(domain, spec)
    natural = domain.natural_stratum_counts()
    config_json = _config_json(config)
    design: dict[str, Any] = {
        "manifest_version": MANIFEST_VERSION,
        "mode": "offline-mock" if config.label == "mock" else "live",
        "label": config.label,
        "config": config_json,
        "config_hash": sha256_json(config_json),
        "domain": domain.model_dump(mode="json"),
        "stratum_weights": {
            "equal": {s.value: [1, len(Stratum)] for s in Stratum},
            "natural": {s.value: [natural[s], sum(natural.values())] for s in Stratum},
        },
        "prompts": {
            "provenance": prompts.provenance,
            "files": prompts.files,
            "texts": prompts.texts,
            "hashes": {name: sha256_text(text) for name, text in prompts.texts.items()},
        },
        "schemas": {name: sha256_json(schema) for name, schema in schemas.items()},
        "transmitted_schemas": {
            p.id: {name: sha256_json(p.lock.transmitted_schema(schema)) for name, schema in schemas.items()}
            for p in config.profiles
            if isinstance(p, LiveProfile)
        },
        "versions": {
            "generator": GENERATOR_VERSION,
            "protocols": [alternating.PROTOCOL_VERSION, midpoint.PROTOCOL_VERSION],
            "bit_generator": "PCG64",
            "libraries": {n: version(n) for n in ("numpy", "pyarrow", "pydantic", "scipy")},
        },
        "code": code_identity(root),
        "worlds": {"count": len(worlds), "hash": sha256_text(_lines(_dump_worlds(worlds)))},
    }
    runs = plan_runs(config, worlds, sha256_json(design))
    estimate = estimate_cost(config, runs, root)
    body = {
        **design,
        "design_hash": sha256_json(design),
        "plan": {"count": len(runs), "hash": sha256_text(_lines(_dump_runs(runs)))},
        "cost_bound": bound_cost(config, worlds, runs, prompts.texts).model_dump(mode="json"),
        "cost_estimate": None if estimate is None else estimate.model_dump(mode="json"),
    }
    return FrozenStudy(
        study_id=sha256_json(body),
        body=body,
        config=config,
        prompts=prompts.texts,
        worlds=tuple(worlds),
        runs=tuple(runs),
    )


def _dump_worlds(worlds: list[World] | tuple[World, ...]) -> list[dict[str, Any]]:
    return [{**w.model_dump(mode="json"), "truth_hash": truth_hash(w)} for w in worlds]


def _dump_runs(runs: list[PlannedRun] | tuple[PlannedRun, ...]) -> list[dict[str, Any]]:
    return [r.model_dump(mode="json") for r in runs]


def write_study(study: FrozenStudy, out: Path) -> Path:
    """Write the three plan files. An existing plan is never overwritten by a different one."""
    files = {
        MANIFEST_FILE: canonical_json({"study_id": study.study_id, "body": study.body}) + "\n",
        WORLDS_FILE: _lines(_dump_worlds(study.worlds)),
        PLAN_FILE: _lines(_dump_runs(study.runs)),
    }
    existing = out / MANIFEST_FILE
    if existing.exists() and existing.read_bytes() != files[MANIFEST_FILE].encode():
        raise ConfigError(f"{out} already holds a different study; choose another --out folder")
    out.mkdir(parents=True, exist_ok=True)
    for name, text in files.items():
        (out / name).write_bytes(text.encode("utf-8"))
    return existing


_WORLDS = TypeAdapter(World)
_RUNS = TypeAdapter(PlannedRun)


def load_study(manifest_path: Path) -> FrozenStudy:
    """Load a frozen study and verify every hash that binds its parts together."""
    folder = manifest_path.parent
    try:
        document = json.loads(manifest_path.read_text(encoding="utf-8"))
        body, study_id = document["body"], document["study_id"]
        worlds_text = (folder / WORLDS_FILE).read_bytes().decode("utf-8")
        plan_text = (folder / PLAN_FILE).read_bytes().decode("utf-8")
    except (OSError, ValueError, KeyError) as exc:
        raise IntegrityError(f"cannot read the study in {folder}: {exc}") from exc
    checks = {
        "manifest": sha256_json(body) == study_id,
        "worlds": sha256_text(worlds_text) == body["worlds"]["hash"],
        "run plan": sha256_text(plan_text) == body["plan"]["hash"],
        "prompts": all(
            sha256_text(text) == body["prompts"]["hashes"][name]
            for name, text in body["prompts"]["texts"].items()
        ),
    }
    if bad := [name for name, ok in checks.items() if not ok]:
        raise IntegrityError(f"hash mismatch in {', '.join(bad)}; a changed manifest is a new study")
    worlds = []
    for line in worlds_text.splitlines():
        data = json.loads(line)
        expected = data.pop("truth_hash")
        world = _WORLDS.validate_json(json.dumps(data))
        if truth_hash(world) != expected:
            raise IntegrityError(f"world {world.world_id} does not match its hash")
        worlds.append(world)
    return FrozenStudy(
        study_id=study_id,
        body=body,
        config=_config_from_manifest(body["config"]),
        prompts=body["prompts"]["texts"],
        worlds=tuple(worlds),
        runs=tuple(_RUNS.validate_json(line) for line in plan_text.splitlines()),
    )


def _config_from_manifest(data: dict[str, Any]) -> StudyConfig:
    """Manifests store limits as micro-dollars; the config model reads decimal dollars."""
    limits = {k: f"{v // 1_000_000}.{v % 1_000_000:06d}" for k, v in data["limits"].items()}
    return StudyConfig.model_validate_json(json.dumps({**data, "limits": limits}))


def require_same_code(study: FrozenStudy, root: Path | None = None) -> None:
    """Refuse to execute a study with code other than the code that planned it (OS-04)."""
    current = code_identity(root or project_root())["source_tree_hash"]
    if current != study.body["code"]["source_tree_hash"]:
        raise IntegrityError("the source code changed since this study was planned; create a new plan")
