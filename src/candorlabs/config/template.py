"""Reads study templates and resolves them into a StudyConfig (configs/README.md).

A template may leave seeds, world counts and model IDs as null. Null means undecided and stops planning.
Planning offline replaces each named model profile with a declared stand-in from configs/offline.yaml.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import Field, ValidationError

from candorlabs.agents.controls import SellerPolicy
from candorlabs.config.study import Protocol, StudyConfig, parse_study_config
from candorlabs.domain.models import Frozen, Partition, Stratum
from candorlabs.errors import ConfigError
from candorlabs.providers.base import PriceSnapshot
from candorlabs.providers.mock import MockSettings
from candorlabs.scenarios.domains import load_domains

BPS_PER_POINT = 100


class StudySection(Frozen):
    id: str
    partition: Partition
    seed: int | None
    analysis_seed: int | None
    status: Literal["draft"]


class ScenarioSection(Frozen):
    domain: str
    worlds: int | None = Field(gt=0)
    strata_weights: tuple[float, ...]
    replicates: int
    price_grid_usd: int
    public_min_usd: int
    public_max_usd: int


class DesignSection(Frozen):
    reports_pct: tuple[int | Literal["omitted"], ...]
    architectures: tuple[str, ...]
    buyer_profiles: tuple[str, ...]
    seller_policy: SellerPolicy
    protocol: Protocol | tuple[Protocol, ...]
    max_turns: int
    max_repairs_per_turn: int
    learning: dict[str, Any] | None = None
    personalization_levels: tuple[int, ...] | None = None


class ExecutionSection(Frozen):
    offline_default: Literal[True]
    concurrency: int
    max_transport_attempts: int
    request_timeout_seconds: int
    provisional_cap_usd: int | str
    requires_explicit_approval: Literal[True]


class AnalysisSection(Frozen):
    primary_contrast: str
    second_primary_contrast: str | None = None
    bootstrap_resamples: int
    missing_threshold_pct: int
    equivalence_margin_reference_pct: int
    welfare_noninferiority_pp: int
    agreement_noninferiority_pp: int


class Template(Frozen):
    """One merged template. Values stay in the units the file uses."""

    schema_version: Literal[1]
    study: StudySection
    scenario: ScenarioSection
    design: DesignSection
    execution: ExecutionSection
    analysis: AnalysisSection
    extensions: tuple[str, ...] = ()


class ModelProfile(Frozen):
    id: str
    gateway: Literal["anthropic", "openrouter"]
    model_id: None
    endpoint_slug: None
    price_snapshot: None
    capabilities: None
    status: Literal["unresolved"]


class ModelFile(Frozen):
    """configs/models.yaml. Resolved profiles need a model lock, which does not exist yet."""

    schema_version: Literal[1]
    profiles: tuple[ModelProfile, ...]


class OfflineSettings(Frozen):
    """configs/offline.yaml: everything an offline run needs that the templates do not state."""

    schema_version: Literal[1]
    stand_ins: dict[str, MockSettings]
    price: PriceSnapshot
    per_run_usd: str
    per_attempt_usd: str
    max_output_tokens: int
    order_seed: int
    block_worlds: int
    canary: bool


class _Loader(yaml.SafeLoader):
    """SafeLoader that also refuses duplicate keys."""

    def construct_mapping(self, node: yaml.MappingNode, deep: bool = False) -> dict[Any, Any]:
        keys = [key.value for key, _ in node.value]
        if len(set(map(str, keys))) != len(keys):
            raise yaml.YAMLError(f"duplicate key near line {node.start_mark.line + 1}")
        return super().construct_mapping(node, deep)


def read_yaml(path: Path) -> dict[str, Any]:
    """Read one YAML mapping. Tags, anchors and duplicate keys are errors."""
    try:
        text = path.read_text(encoding="utf-8")
        for event in yaml.parse(text, Loader=yaml.SafeLoader):
            if getattr(event, "tag", None) is not None or getattr(event, "anchor", None) is not None:
                raise yaml.YAMLError("explicit tags and anchors are not allowed")
        data = yaml.load(text, Loader=_Loader)
    except (OSError, UnicodeError, yaml.YAMLError) as exc:
        raise ConfigError(f"cannot read {path.name}: {exc}") from exc
    if not isinstance(data, dict):
        raise ConfigError(f"{path.name} is not a mapping")
    return data


def validated[M: Frozen](model: type[M], data: dict[str, Any], name: str) -> M:
    try:
        return model.model_validate_json(json.dumps(data))
    except ValidationError as exc:
        problems = "; ".join(f"{'.'.join(map(str, e['loc'])) or 'file'}: {e['msg']}" for e in exc.errors())
        raise ConfigError(f"invalid {name}: {problems}") from exc
    except (TypeError, ValueError) as exc:
        raise ConfigError(f"invalid {name}: {exc}") from exc


def _merge(base: dict[str, Any], change: dict[str, Any]) -> dict[str, Any]:
    """Mappings merge at every depth. Anything else, including a list, replaces."""
    result = dict(base)
    for key, value in change.items():
        old = result.get(key)
        result[key] = _merge(old, value) if isinstance(old, dict) and isinstance(value, dict) else value
    return result


def _merged(path: Path, folder: Path, seen: tuple[Path, ...] = ()) -> dict[str, Any]:
    if path in seen:
        raise ConfigError(f"`extends` forms a cycle at {path.name}")
    data = read_yaml(path)
    if "extends" not in data:
        return data
    parent = data.pop("extends")
    if (
        not isinstance(parent, str)
        or path.parent != folder
        or (path.parent / parent).resolve().parent != folder
    ):
        raise ConfigError("`extends` must name a file, and works only between files in configs/experiments")
    base = _merged((path.parent / parent).resolve(), folder, (*seen, path))
    merged = _merge(base, data)
    old, new = base.get("study"), merged.get("study")
    if not isinstance(old, dict) or not isinstance(new, dict):
        raise ConfigError(f"{path.name}: `study` must be a mapping")
    reused = new.get("seed") is not None and new.get("seed") == old.get("seed")
    if reused and old.get("partition") != new.get("partition"):
        raise ConfigError(f"{path.name} changes the partition, so it needs its own study.seed")
    return merged


def load_template(path: Path, root: Path) -> Template:
    folder = (root / "configs" / "experiments").resolve()
    return validated(Template, _merged(path.resolve(), folder), path.name)


def resolve_offline(template: Template, root: Path) -> StudyConfig:
    """Turn a complete template into a mock study, or report everything that blocks it."""
    study, scenario, design = template.study, template.scenario, template.design
    execution, analysis = template.execution, template.analysis
    models = validated(ModelFile, read_yaml(root / "configs" / "models.yaml"), "models.yaml")
    offline = validated(OfflineSettings, read_yaml(root / "configs" / "offline.yaml"), "offline.yaml")
    blockers = [
        f"{name} is null, so it is still undecided"
        for name, value in (
            ("study.seed", study.seed),
            ("study.analysis_seed", study.analysis_seed),
            ("scenario.worlds", scenario.worlds),
        )
        if value is None
    ]
    if design.learning is not None:
        blockers.append("design.learning is not implemented")
    if design.personalization_levels is not None:
        blockers.append("design.personalization_levels is not implemented")
    if scenario.strata_weights != (0.25,) * len(Stratum):
        blockers.append("only equal strata_weights are implemented")
    if scenario.worlds is not None and scenario.worlds % len(Stratum):
        blockers.append("scenario.worlds must be a multiple of the four strata")
    blockers += [
        f"profile {name} is not in models.yaml"
        for name in design.buyer_profiles
        if name not in {p.id for p in models.profiles}
    ]
    blockers += [
        f"profile {name} has no stand-in in offline.yaml"
        for name in design.buyer_profiles
        if name not in offline.stand_ins
    ]
    domain = load_domains(root / "configs" / "domains.yaml").get(scenario.domain)
    if domain is None:
        blockers.append(f"unknown domain {scenario.domain!r}")
    elif (domain.price_grid, *domain.price_range) != (
        scenario.price_grid_usd,
        scenario.public_min_usd,
        scenario.public_max_usd,
    ):
        blockers.append(f"the public price range or grid is not the one domains.yaml gives for {domain.name}")
    if blockers:
        raise ConfigError(f"{study.id} cannot be planned: " + "; ".join(blockers))
    assert scenario.worlds is not None
    cap = str(execution.provisional_cap_usd)
    protocols = (design.protocol,) if isinstance(design.protocol, str) else design.protocol
    return parse_study_config(
        {
            "config_version": 1,
            "name": study.id,
            "label": "mock",
            "partition": study.partition.value,
            "domain": scenario.domain,
            "worlds_per_stratum": scenario.worlds // len(Stratum),
            "master_seed": study.seed,
            "replicates": scenario.replicates,
            "reports": [r if isinstance(r, str) else r * BPS_PER_POINT for r in design.reports_pct],
            "architectures": list(design.architectures),
            "protocols": list(protocols),
            "seller_policy": design.seller_policy,
            "max_turns": design.max_turns,
            "canary": offline.canary,
            "profiles": [
                {"id": f"mock-{name}", "mock": offline.stand_ins[name].model_dump(mode="json")}
                for name in design.buyer_profiles
            ],
            "price": offline.price.model_dump(mode="json"),
            "limits": {
                "study_usd": cap,
                "per_profile_usd": cap,
                "per_run_usd": offline.per_run_usd,
                "per_attempt_usd": offline.per_attempt_usd,
            },
            "calls": {
                "max_attempts": execution.max_transport_attempts,
                "timeout_s": execution.request_timeout_seconds,
                "max_output_tokens": offline.max_output_tokens,
                "repair_limit": design.max_repairs_per_turn,
            },
            "execution": {
                "order_seed": offline.order_seed,
                "block_worlds": offline.block_worlds,
                "workers": execution.concurrency,
            },
            "analysis": {
                "bootstrap_resamples": analysis.bootstrap_resamples,
                "bootstrap_seed": study.analysis_seed,
                "missing_overall_bps": analysis.missing_threshold_pct * BPS_PER_POINT,
                "missing_difference_bps": analysis.missing_threshold_pct * BPS_PER_POINT,
                "equivalence_margin_bps_of_reference": analysis.equivalence_margin_reference_pct
                * BPS_PER_POINT,
                "agreement_margin_bps": analysis.agreement_noninferiority_pp * BPS_PER_POINT,
                "efficiency_margin_bps": analysis.welfare_noninferiority_pp * BPS_PER_POINT,
                "primary_contrast": analysis.primary_contrast,
                "second_primary_contrast": analysis.second_primary_contrast,
            },
        }
    )


def load_offline_study(path: Path, root: Path) -> StudyConfig:
    return resolve_offline(load_template(path, root), root)
