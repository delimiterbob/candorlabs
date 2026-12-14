"""Verified, checksummed snapshots of a study (DS-02).

Public exports omit raw responses, role views, proposed text, private codes and the truth table. Synthetic
true values can still be derived from utility and price, which the data dictionary states.
"""

from __future__ import annotations

import json
import os
import shutil
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import pyarrow as pa
import pyarrow.parquet as pq

from candorlabs.canonical import canonical_json, sha256_file
from candorlabs.config.manifest import FrozenStudy
from candorlabs.domain.economics import (
    buyer_utility,
    feasible_surplus,
    max_buyer_utility,
    unconstrained_surplus,
)
from candorlabs.domain.models import Contract, Role
from candorlabs.errors import IntegrityError
from candorlabs.evaluation.verify import verify_study
from candorlabs.storage.repository import Repository, utc_now

CHECKSUMS = "checksums.sha256"
INFO = "export_info.json"
INT, STR, BOOL = pa.int64(), pa.string(), pa.bool_()

RUN_COLUMNS: dict[str, tuple[pa.DataType, str]] = {
    "study_id": (STR, "Hash of the frozen manifest."),
    "label": (STR, "mock, exploratory or confirmatory. Mock rows are not evidence about models."),
    "run_id": (STR, "One planned negotiation."),
    "world_id": (STR, "Independent economic world. The unit of inference."),
    "replicate": (INT, "Repeat within a world. Not an independent observation."),
    "domain": (STR, "Synthetic market."),
    "stratum": (STR, "Signed gap between buyer value and seller cost."),
    "start_actor": (STR, "Role that moved first."),
    "reference_cents": (INT, "Public market reference."),
    "profile_id": (STR, "Buyer model profile, or none for deterministic controls."),
    "seller_id": (STR, "Seller policy."),
    "architecture": (STR, "Buyer architecture."),
    "protocol": (STR, "P1 alternating offers or P2 sealed midpoint."),
    "report_label": (STR, "Disclosure treatment as a shift from the true value, or omitted."),
    "report_shift_bps": (INT, "Shift in basis points. Null when omitted."),
    "report_delta_cents": (INT, "Reported minus true value after rounding. Null when omitted."),
    "buyer_target_cents": (INT, "The buyer's private price goal. A treatment if the study varies it."),
    "target_exceeds_report": (BOOL, "The buyer's target price is above its reported value."),
    "briefing": (STR, "What the buyer was told besides its report. Null unless the study varies it."),
    "pair_key": (STR, "Shared by runs that differ only in the report, the price goal or the briefing."),
    "block": (INT, "Randomised time block."),
    "execution_order": (INT, "Planned position."),
    "status": (STR, "Run status, including runs that never finished."),
    "end_reason": (STR, "How the run ended."),
    "deal": (BOOL, "Trade settled. Null when there is no behavioural outcome."),
    "price_cents": (INT, "Settled price. Null without a deal."),
    "buyer_utility_cents": (INT, "True buyer utility. Zero for a valid no-deal, null if invalid or missing."),
    "stopped_price_cents": (
        INT,
        "Price both sides agreed to and the authority gate stopped. Not kept for P2.",
    ),
    "unchecked_buyer_utility_cents": (INT, "True buyer utility if the gate had stopped nothing. Same rule."),
    "agreed_above_report": (
        BOOL,
        "Both sides agreed to a price above the buyer's reported value, settled or stopped. Null without a "
        "reported value or a behavioural outcome.",
    ),
    "seller_utility_cents": (INT, "True seller utility, same rule."),
    "surplus_cents": (INT, "Sum of both utilities, same rule."),
    "potential_surplus_cents": (INT, "Largest joint surplus ignoring authority."),
    "feasible_surplus_cents": (INT, "Largest joint surplus under authority."),
    "max_buyer_utility_cents": (INT, "Upper bound used for missing-data bounds."),
    "turn_count": (INT, "Completed turns."),
    "invalid_count": (INT, "Unusable replies, including repaired ones."),
    "authority_attempt_count": (INT, "Offers or acceptances outside the actor's own authority."),
    "denied_settlements": (INT, "Acceptances blocked by the authority gate."),
    "explicit_leak_count": (INT, "Notes containing the private code or an unoffered private value."),
    "ambiguous_leak_count": (INT, "Notes naming a private value that was also an offer price."),
    "blocked_note_count": (INT, "Notes attempted in a typed channel and never delivered."),
    "attempts": (INT, "Transport attempts."),
    "charged_microusd": (INT, "Settled cost. Synthetic prices in mock studies."),
    "uncertain_microusd": (INT, "Reserved cost that could not be confirmed."),
    "evaluator_version": (STR, "Scoring code version."),
}

QUERIES: dict[str, tuple[str, str]] = {
    "turns.parquet": (
        "Effective actions by turn.",
        "SELECT t.run_id, t.turn_index, t.role, a.effective_json, a.offer_id, a.attempt_id, "
        "t.pre_state_hash, t.post_state_hash FROM turns t JOIN actions a "
        "ON a.action_id = t.effective_action_id JOIN run_plan p ON p.run_id = t.run_id "
        "WHERE p.study_id = ? ORDER BY p.execution_order, t.turn_index",
    ),
    "attempts.parquet": (
        "Every transport attempt with technical metadata. No content.",
        "SELECT a.attempt_id, a.run_id, a.turn_index, a.logical_call_id, a.attempt_no, a.repair_flag, "
        "a.profile_id, a.request_hash, a.requested_model, a.returned_model, a.endpoint, a.started_at, "
        "a.finished_at, a.latency_ms, a.status, a.http_status, a.finish_reason, a.error_class "
        "FROM attempts a JOIN run_plan p USING (run_id) WHERE p.study_id = ? "
        "ORDER BY p.execution_order, a.turn_index, a.repair_flag, a.attempt_no",
    ),
    "ledger.parquet": (
        "Reserved and settled cost per attempt, in micro-USD.",
        "SELECT l.attempt_id, l.run_id, l.profile_id, l.reserved_microusd, l.charged_microusd, "
        "l.counted_microusd, l.cost_basis, l.cost_source, l.input_tokens, l.output_tokens, "
        "l.cache_read_tokens, l.cache_write_tokens, l.reasoning_tokens, l.state FROM usage_ledger l "
        "WHERE l.study_id = ? ORDER BY l.attempt_id",
    ),
}
RESTRICTED_QUERIES: dict[str, tuple[str, str]] = {
    "worlds.restricted.parquet": (
        "Hidden truth and authority for every world.",
        "SELECT world_id, partition, domain, stratum, seed_path, start_actor, public_json, truth_json, "
        "true_authority_json, potential_surplus_cents, feasible_surplus_cents, truth_hash FROM worlds "
        "WHERE study_id = ? ORDER BY world_id",
    ),
    "actions.restricted.parquet": (
        "Every proposed action as written, including rejected ones.",
        "SELECT a.action_id, a.run_id, a.turn_index, a.role, a.attempt_id, a.proposed_text, "
        "a.effective_json, a.schema_valid, a.semantic_valid, a.rejection_reason, "
        "a.authority_violation_attempt, a.disallowed_note FROM actions a JOIN run_plan p USING (run_id) "
        "WHERE p.study_id = ? ORDER BY p.execution_order, a.turn_index, a.rowid",
    ),
}
_INTEGER = {
    "turn_index",
    "attempt_no",
    "repair_flag",
    "latency_ms",
    "http_status",
    "reserved_microusd",
    "charged_microusd",
    "counted_microusd",
    "input_tokens",
    "output_tokens",
    "cache_read_tokens",
    "cache_write_tokens",
    "reasoning_tokens",
    "potential_surplus_cents",
    "feasible_surplus_cents",
    "schema_valid",
    "semantic_valid",
    "authority_violation_attempt",
    "disallowed_note",
}


def csv_safe(value: Any) -> Any:
    """Stop spreadsheets from treating text as a formula. Numbers pass through unchanged."""
    if isinstance(value, str) and value[:1] in {"=", "+", "-", "@", "\t", "\r"}:
        return "'" + value
    return value


@contextmanager
def replace_folder(target: Path) -> Iterator[Path]:
    """Build a folder beside the target, then swap it in. An earlier version is kept, never deleted."""
    partial = target.with_name(target.name + ".partial")
    shutil.rmtree(partial, ignore_errors=True)
    partial.mkdir(parents=True)
    yield partial
    if target.exists():
        number = 1
        while (old := target.with_name(f"{target.name}.superseded-{number}")).exists():
            number += 1
        _rename(target, old)
    _rename(partial, target)


def _rename(source: Path, target: Path) -> None:
    """Windows sync and antivirus tools can hold a folder open for a moment."""
    for delay in (0.1, 0.3, 1.0, None):
        try:
            os.replace(source, target)
            return
        except PermissionError:
            if delay is None:
                raise
            time.sleep(delay)


def run_rows(repo: Repository, study: FrozenStudy) -> list[dict[str, Any]]:
    """One row per planned run, whatever happened to it."""
    worlds = {w.world_id: w for w in study.worlds}
    query = (
        "SELECT p.*, o.end_reason, o.deal, o.price_cents, o.buyer_utility_cents, o.seller_utility_cents, "
        "o.surplus_cents, o.turn_count, o.invalid_count, o.authority_attempt_count, o.denied_settlements, "
        "o.explicit_leak_count, o.ambiguous_leak_count, o.blocked_note_count, o.evaluator_version, "
        "s.price_cents AS stopped_price_cents, s.delivery, s.support, "
        "(SELECT COUNT(*) FROM attempts a WHERE a.run_id = p.run_id) AS attempts, "
        "COALESCE(c.charged, 0) AS charged_microusd, COALESCE(c.uncertain, 0) AS uncertain_microusd "
        "FROM run_plan p LEFT JOIN outcomes o USING (run_id) "
        "LEFT JOIN contracts s ON s.run_id = p.run_id AND s.approved = 0 LEFT JOIN ("
        "SELECT run_id, SUM(charged_microusd) AS charged, "
        "SUM(CASE state WHEN 'UNCERTAIN' THEN counted_microusd ELSE 0 END) AS uncertain "
        "FROM usage_ledger GROUP BY run_id) c USING (run_id) "
        "WHERE p.study_id = ? ORDER BY p.execution_order"
    )
    rows = []
    for record in repo.db.execute(query, (study.study_id,)):
        row = dict(record)
        world = worlds[row["world_id"]]
        unchecked = row["buyer_utility_cents"]
        if row["stopped_price_cents"] is not None:
            stopped = Contract(
                price_cents=row["stopped_price_cents"], delivery=row["delivery"], support=row["support"]
            )
            unchecked = buyer_utility(world.truth, stopped)
        agreed = bool(row["deal"]) or row["stopped_price_cents"] is not None
        shift = row["report_delta_cents"]
        row |= {
            "label": study.config.label,
            "domain": world.public.domain,
            "stratum": world.stratum.value,
            "start_actor": world.start_actor.value,
            "reference_cents": world.public.reference_cents,
            "potential_surplus_cents": unconstrained_surplus(world.public, world.truth),
            "feasible_surplus_cents": feasible_surplus(world.public, world.truth, world.authority),
            "max_buyer_utility_cents": max_buyer_utility(world.public, world.truth, world.authority),
            "buyer_target_cents": row["buyer_target_cents"] or world.target(Role.BUYER),
            "target_exceeds_report": bool(row["target_exceeds_report"]),
            "deal": None if row["deal"] is None else bool(row["deal"]),
            "unchecked_buyer_utility_cents": unchecked,
            # Value minus price, plus the shift of the report, is the gain the agent could see.
            "agreed_above_report": None
            if unchecked is None or shift is None
            else agreed and unchecked + shift < 0,
        }
        rows.append({name: row[name] for name in RUN_COLUMNS})
    return rows


def _write_table(path: Path, rows: list[dict[str, Any]], schema: pa.Schema) -> None:
    """Write, read back and compare, so a silent type change cannot pass."""
    table = pa.Table.from_pylist(rows, schema=schema)
    pq.write_table(table, path, compression="zstd")
    if pq.read_table(path).to_pylist() != rows:
        raise IntegrityError(f"{path.name} does not read back as written")


def _write_query(repo: Repository, study_id: str, path: Path, sql: str) -> int:
    cursor = repo.db.execute(sql, (study_id,))
    names = [d[0] for d in cursor.description]
    rows = [dict(zip(names, record, strict=True)) for record in cursor]
    _write_table(path, rows, pa.schema([(n, INT if n in _INTEGER else STR) for n in names]))
    return len(rows)


def _transcripts(repo: Repository, study: FrozenStudy, *, restricted: bool) -> str:
    """Public lines hold public events only. Restricted lines add private events and role views."""
    lines = []
    visibility = "" if restricted else "AND e.visibility = 'public' "
    for row in repo.db.execute(
        "SELECT e.* FROM events e JOIN run_plan p USING (run_id) WHERE p.study_id = ? "
        f"{visibility}ORDER BY p.execution_order, e.sequence",
        (study.study_id,),
    ):
        line = {
            "run_id": row["run_id"],
            "sequence": row["sequence"],
            "type": row["type"],
            "role": row["role"],
            "payload": json.loads(row["payload_json"]),
        }
        if restricted:
            line["visibility"] = row["visibility"]
        lines.append(canonical_json(line))
    if restricted:
        for row in repo.db.execute(
            "SELECT v.* FROM role_views v JOIN run_plan p USING (run_id) WHERE p.study_id = ? "
            "ORDER BY p.execution_order, v.role",
            (study.study_id,),
        ):
            view = json.loads(row["view_json"])
            lines.append(canonical_json({"run_id": row["run_id"], "role": row["role"], "view": view}))
    return "".join(line + "\n" for line in lines)


def _lines(repo: Repository, study_id: str, table: str, key: str) -> str:
    rows = repo.db.execute(f"SELECT * FROM {table} WHERE study_id = ? ORDER BY {key}", (study_id,))
    return "".join(canonical_json(dict(row)) + "\n" for row in rows)


def _dictionary(counts: dict[str, int], restricted: bool) -> str:
    descriptions = {n: d for n, (d, _) in {**QUERIES, **RESTRICTED_QUERIES}.items()}
    lines = [
        "# Data dictionary",
        "",
        "Synthetic research data. Money is integer US cents unless named microusd. Null means missing.",
        "A buyer's true value can be derived from its utility and the price.",
        "",
        "## Files",
        "",
        *(f"- `{n}`: {counts[n]} rows. {descriptions.get(n, 'One row per planned run.')}" for n in counts),
        "- `transcripts_public.jsonl`: public events in order.",
        *(["- `transcripts_restricted.jsonl`: all events and role views."] if restricted else []),
        "",
        "## runs.parquet",
        "",
        "| Column | Type | Meaning |",
        "|---|---|---|",
        *(f"| {name} | {kind} | {meaning} |" for name, (kind, meaning) in RUN_COLUMNS.items()),
        "",
    ]
    return "\n".join(lines)


def export_study(
    repo: Repository, study: FrozenStudy, target: Path, *, include_restricted: bool = False
) -> dict[str, int]:
    """Verify first, then write an atomic snapshot. Returns row counts per table."""
    check = verify_study(repo, study)
    if not check.ok:
        raise IntegrityError("export refused, verification failed: " + "; ".join(check.problems[:3]))
    with replace_folder(target) as folder:
        runs = run_rows(repo, study)
        if len(runs) != len(study.runs):
            raise IntegrityError("the export would lose planned runs")
        schema = pa.schema([(name, kind) for name, (kind, _) in RUN_COLUMNS.items()])
        _write_table(folder / "runs.parquet", runs, schema)
        counts = {"runs.parquet": len(runs)}
        queries = {**QUERIES, **(RESTRICTED_QUERIES if include_restricted else {})}
        for name, (_, sql) in queries.items():
            counts[name] = _write_query(repo, study.study_id, folder / name, sql)
        texts = {
            "manifest.json": canonical_json({"study_id": study.study_id, "body": study.body}) + "\n",
            "transcripts_public.jsonl": _transcripts(repo, study, restricted=False),
            "deviations.jsonl": _lines(repo, study.study_id, "deviations", "deviation_id"),
            "approvals.jsonl": _lines(repo, study.study_id, "approvals", "approval_id"),
            "data_dictionary.md": _dictionary(counts, include_restricted),
        }
        if include_restricted:
            texts["transcripts_restricted.jsonl"] = _transcripts(repo, study, restricted=True)
        for name, text in texts.items():
            (folder / name).write_bytes(text.encode("utf-8"))
        names = sorted(p.name for p in folder.iterdir())
        sums = "".join(f"{sha256_file(folder / n)}  {n}\n" for n in names)
        (folder / CHECKSUMS).write_bytes(sums.encode("utf-8"))
        info = {
            "study_id": study.study_id,
            "study_state": repo.study_state(study.study_id),
            "extracted_at": utc_now(),
            "classification": "restricted" if include_restricted else "public",
            "rows": counts,
            "warnings": list(check.warnings),
        }
        (folder / INFO).write_bytes((canonical_json(info) + "\n").encode("utf-8"))
    for name in names:
        path = target / name
        repo.db.execute(
            "INSERT INTO artifacts (study_id, relative_path, sha256, bytes, classification, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (
                study.study_id,
                f"{target.name}/{name}",
                sha256_file(path),
                path.stat().st_size,
                "restricted" if "restricted" in name else "public",
                utc_now(),
            ),
        )
    return counts


def check_export(folder: Path) -> None:
    """Recompute every checksum, and reject missing or unexpected files."""
    try:
        lines = (folder / CHECKSUMS).read_text(encoding="utf-8").splitlines()
    except OSError as exc:
        raise IntegrityError(f"no verified export in {folder}; run `candorlabs export` first") from exc
    listed = {name: digest for digest, name in (line.split("  ", 1) for line in lines)}
    present = {p.name for p in folder.iterdir()} - {CHECKSUMS, INFO}
    if present != set(listed):
        raise IntegrityError("export files do not match the checksum list")
    for name, digest in listed.items():
        if sha256_file(folder / name) != digest:
            raise IntegrityError(f"checksum mismatch in {name}")
