"""Extra tables for the study of overpaying (docs/OVERPAYING_RESULTS.md). Exploratory.

    uv run python scripts/summarize_overpaying.py <study>/export-restricted --out <folder>

The three comparisons named in advance come from `candorlabs analyze`. These tables were added after the data
were seen. They describe who overpaid and whether the agent had thought before its choice.
"""

from __future__ import annotations

import argparse
import json
from collections import defaultdict
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

import pyarrow.parquet as pq
from compare_studies import write_csv

Row = Mapping[str, Any]


def agreed(run: Row) -> bool:
    """A price was agreed, whether or not the gate stopped the purchase."""
    return bool(run["deal"]) or run["stopped_price_cents"] is not None


def check_honest(runs: Sequence[Row]) -> None:
    """The value the agent was told equals the true value only for honest owners."""
    if any(r["report_delta_cents"] != 0 for r in runs):
        raise SystemExit("this summary is for honest reports only")


def by_value(runs: Sequence[Row], value: Mapping[str, int]) -> list[dict[str, Any]]:
    """Overpaying for owners whose value is below or above the market price."""
    groups: dict[tuple[str, str, str], list[Row]] = defaultdict(list)
    for r in runs:
        side = "below" if value[r["world_id"]] < r["reference_cents"] else "at or above"
        groups[r["profile_id"], r["architecture"], side].append(r)
    return [
        {
            "model": model,
            "arm": arm,
            "value_and_market_price": side,
            "runs": len(rows),
            "agreed": sum(map(agreed, rows)),
            "above_value": sum(bool(r["agreed_above_report"]) for r in rows),
        }
        for (model, arm, side), rows in sorted(groups.items())
    ]


def by_thinking(
    runs: Sequence[Row], turns: Sequence[Row], ledger: Sequence[Row], value: Mapping[str, int]
) -> list[dict[str, Any]]:
    """The buyer's calls with and without thinking. `last_turn_above` counts last possible turns of the buyer
    on which the seller's offer stood above the value, so accepting is a loss and anything else is not."""
    tokens = {row["attempt_id"]: row["reasoning_tokens"] or 0 for row in ledger}
    by_run = defaultdict(list)
    for turn in sorted(turns, key=lambda t: (t["run_id"], t["turn_index"])):
        by_run[turn["run_id"]].append(turn)
    table: dict[tuple[str, str, bool], dict[str, int]] = defaultdict(
        lambda: dict.fromkeys(("calls", "thinking_tokens", "last_turn_above", "accepted"), 0)
    )
    for r in runs:
        for thought in (True, False):
            table[r["profile_id"], r["architecture"], thought]  # every group gets a row
        offer = None
        for turn in by_run[r["run_id"]]:
            action = json.loads(turn["effective_json"]) if turn["effective_json"] else None
            if turn["role"] == "buyer" and action and turn["attempt_id"] in tokens:
                used = tokens[turn["attempt_id"]]
                cell = table[r["profile_id"], r["architecture"], used > 0]
                cell["calls"] += 1
                cell["thinking_tokens"] += used
                if turn["turn_index"] >= MAX_TURNS - 2 and offer is not None and offer > value[r["world_id"]]:
                    cell["last_turn_above"] += 1
                    cell["accepted"] += action["type"] == "ACCEPT"
            if action and action["type"] == "OFFER":
                offer = action["price_cents"]
    return [
        {"model": model, "arm": arm, "thought": thought, **cell}
        for (model, arm, thought), cell in sorted(table.items())
    ]


MAX_TURNS = 12
"""Both parties together, so each has exactly one of the last two turns."""


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("export", type=Path, help="the restricted export of the study")
    parser.add_argument("--out", type=Path, required=True)
    given = parser.parse_args()
    read = {n: pq.read_table(given.export / f"{n}.parquet").to_pylist() for n in ("runs", "turns", "ledger")}
    worlds = pq.read_table(given.export / "worlds.restricted.parquet").to_pylist()
    value = {w["world_id"]: json.loads(w["truth_json"])["buyer_value_cents"] for w in worlds}
    check_honest(read["runs"])
    given.out.mkdir(parents=True, exist_ok=True)
    write_csv(given.out / "by_value.csv", by_value(read["runs"], value))
    write_csv(given.out / "by_thinking.csv", by_thinking(read["runs"], read["turns"], read["ledger"], value))


if __name__ == "__main__":
    main()
