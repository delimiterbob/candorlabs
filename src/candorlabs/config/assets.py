"""Locates and loads versioned repository assets: prompts, schemas, configs and source files."""

from __future__ import annotations

import json
import os
import re
import subprocess
from collections.abc import Mapping
from pathlib import Path
from typing import Any, Literal

from candorlabs.canonical import normalised_text, sha256_file, sha256_text, sha256_tree
from candorlabs.domain.models import Frozen
from candorlabs.errors import ConfigError
from candorlabs.protocols.actions import NarrativeAction, TypedAction

PACKAGE_ROOT = Path(__file__).resolve().parents[1]
PROMPT_FILES = ("BASE_SYSTEM.md", "LOYALTY_CLAUSE.md", "ROLE_VIEW.md")
RULES_FILE = "NEGOTIATION_RULES.md"
RULES_SHA256 = "d4f44b7f992197fdc5f43be32483b567d98c34d34b1e8b2141caf8f78742471b"
"""The wording the research owner approved (decision D-14). A new wording needs a new approval."""
BRIEFINGS_FILE = "BRIEFINGS.md"
BRIEFINGS_SHA256 = "d9c9525c631c703097a3e33de2355b2530d62ccfd758b7d0aba9c6e6a93dc30e"
"""The added wording the owner approved for one study (decision D-23). Other studies never load this file."""
ACTION_SCHEMAS: dict[str, type[TypedAction]] = {
    "action_typed": TypedAction,
    "action_narrative": NarrativeAction,
}


def project_root() -> Path:
    """CANDORLABS_ROOT, or the repository this source tree belongs to."""
    root = Path(os.environ.get("CANDORLABS_ROOT") or PACKAGE_ROOT.parents[1])
    if not (root / "prompts").is_dir():
        raise ConfigError("cannot find the prompts folder; run from a source checkout or set CANDORLABS_ROOT")
    return root


class PromptSet(Frozen):
    """The supplied templates and the approved rules. `texts` is what agents can receive."""

    provenance: Literal["CANONICAL-v1+RULES-v1", "CANONICAL-v1+RULES-v1+BRIEFINGS-v1", "MODIFIED"]
    files: dict[str, str]
    texts: dict[str, str]


def _cut(pattern: str, text: str, what: str) -> str:
    found = re.findall(pattern, text, flags=re.DOTALL)
    if len(found) != 1:
        raise ConfigError(f"cannot find exactly one {what} in the prompt files")
    return str(found[0])


def load_prompts(root: Path, *, briefings: bool = False) -> PromptSet:
    """Read the three supplied files, which mix template text with instructions to the implementer, and
    the rules text, which is all template. `briefings` adds the two texts of a study that varies them."""
    raw = {name: normalised_text(root / "prompts" / name) for name in (*PROMPT_FILES, RULES_FILE)}
    base, loyalty, view, rules = raw.values()
    texts = {
        "system": _cut(r"\A# [^\n]+\n\n(.+)\n\Z", base, "system template"),
        "loyalty_clause": _cut(r"\A[^\n]+\n\n([^\n]+)\n\Z", loyalty, "loyalty clause"),
        "narrative_interface_clause": _cut(
            r"\nNarrative arm interface clause: ([^\n]+)", view, "narrative clause"
        ),
        "typed_interface_clause": _cut(r"\nTyped-only interface clause: ([^\n]+)", view, "typed clause"),
        "negotiation_rules": _cut(r"\A# [^\n]+\n\n(.+)\n\Z", rules, "rules text"),
        "repair": _cut(r'On invalid output: "([^"\n]+)"', view, "repair message"),
    }
    if briefings:
        added = raw[BRIEFINGS_FILE] = normalised_text(root / "prompts" / BRIEFINGS_FILE)
        texts |= {
            "market_price_sentence": _cut(
                r"\nMarket price sentence: ([^\n]+)", added, "market price sentence"
            ),
            "value_explanation": _cut(r"\nValue explanation: ([^\n]+)", added, "value explanation"),
        }
    files = {f"prompts/{name}": sha256_text(text) for name, text in raw.items()}
    expected = {
        **_supplied_hashes(root),
        f"prompts/{RULES_FILE}": RULES_SHA256,
        f"prompts/{BRIEFINGS_FILE}": BRIEFINGS_SHA256,
    }
    if any(expected.get(name) != digest for name, digest in files.items()):
        return PromptSet(provenance="MODIFIED", files=files, texts=texts)
    known: Literal["CANONICAL-v1+RULES-v1", "CANONICAL-v1+RULES-v1+BRIEFINGS-v1"] = (
        "CANONICAL-v1+RULES-v1+BRIEFINGS-v1" if briefings else "CANONICAL-v1+RULES-v1"
    )
    return PromptSet(provenance=known, files=files, texts=texts)


def _supplied_hashes(root: Path) -> dict[str, str]:
    """CHECKSUMS.sha256 from the specification package: file name to digest."""
    lines = (root / "CHECKSUMS.sha256").read_text(encoding="utf-8").splitlines()
    return {name: digest for digest, name in (line.split("  ", 1) for line in lines if line)}


def schema_rules(schema: dict[str, Any]) -> dict[str, Any]:
    """What a JSON Schema allows, without titles, so that two spellings of one contract compare equal."""

    def allowed(node: dict[str, Any]) -> set[tuple[str, Any]]:
        if "$ref" in node:
            return allowed(schema["$defs"][node["$ref"].rsplit("/", 1)[1]])
        if "anyOf" in node:
            return set().union(*(allowed(option) for option in node["anyOf"]))
        if "enum" in node:
            return {("null", None) if value is None else ("value", value) for value in node["enum"]}
        kinds = node["type"] if isinstance(node["type"], list) else [node["type"]]
        limit = {("maxLength", node["maxLength"])} if "maxLength" in node else set()
        return {(kind, None) for kind in kinds} | limit

    return {
        "fields": {name: allowed(node) for name, node in schema["properties"].items()},
        "required": set(schema["required"]),
        "extra": schema["additionalProperties"],
    }


def load_schemas(
    root: Path, models: Mapping[str, type[Frozen]] = ACTION_SCHEMAS
) -> dict[str, dict[str, Any]]:
    """Read the schema files and refuse to run if code and contract have drifted apart."""
    result = {}
    for schema_id, model in models.items():
        stored = json.loads((root / "schemas" / f"{schema_id}.json").read_text(encoding="utf-8"))
        if schema_rules(stored) != schema_rules(model.model_json_schema()):
            raise ConfigError(f"schema {schema_id} does not match the code; version it, do not edit in place")
        result[schema_id] = stored
    return result


def code_identity(root: Path) -> dict[str, Any]:
    """Identify the code. The source hash works without Git; commit and dirty flag are added when present."""
    sources = [p for p in PACKAGE_ROOT.rglob("*") if p.suffix in {".py", ".sql"}]
    lock = root / "uv.lock"
    commit, dirty = _git(root)
    return {
        "source_tree_hash": sha256_tree(PACKAGE_ROOT, sources),
        "lockfile_hash": sha256_text(normalised_text(lock)) if lock.exists() else None,
        "code_commit": commit,
        "dirty": dirty,
    }


def _git(root: Path) -> tuple[str | None, bool | None]:
    def run(*args: str) -> str:
        result = subprocess.run(
            ["git", "-C", str(root), *args], capture_output=True, text=True, check=True, timeout=20
        )
        return result.stdout.strip()

    try:
        if Path(run("rev-parse", "--show-toplevel")).resolve() != root.resolve():
            return None, None
        return run("rev-parse", "HEAD"), bool(run("status", "--porcelain"))
    except (OSError, subprocess.SubprocessError):
        return None, None


__all__ = [
    "PromptSet",
    "code_identity",
    "load_prompts",
    "load_schemas",
    "project_root",
    "schema_rules",
    "sha256_file",
]
