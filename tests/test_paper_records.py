"""The scripts in paper/: what is published, whether a changed record is noticed, and current charts."""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path
from typing import Any

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from candorlabs.analytics.export import export_study
from candorlabs.config.manifest import write_study
from conftest import ROOT, SMALL, make_study, run_study


def load(name: str) -> Any:
    spec = importlib.util.spec_from_file_location(name, ROOT / f"paper/{name}.py")
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


release, replay = load("release"), load("replay")


@pytest.fixture
def published(repo, tmp_path: Path) -> Path:
    study = make_study(**SMALL)
    write_study(study, tmp_path / "studies/one")
    run_study(repo, study)
    export_study(repo, study, tmp_path / "studies/one/export", include_restricted=True)
    release.copy_study(tmp_path / "studies/one", tmp_path / "public/one")
    return tmp_path / "public"


def check(folder: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sys, "argv", ["replay.py", str(folder)])
    replay.main()


def test_the_copy_leaves_out_private_tables_and_times(published: Path) -> None:
    names = {p.name for p in published.rglob("*") if p.is_file()}
    assert {n for n in names if "restricted" in n} == {"worlds.restricted.jsonl"}
    assert not any("sqlite" in n for n in names)
    columns = pq.read_schema(published / "one/export/attempts.parquet").names
    assert "requested_model" in columns
    assert not set(columns) & set(release.TIMING)


def test_the_copy_replays(published: Path, monkeypatch: pytest.MonkeyPatch, capsys: Any) -> None:
    check(published, monkeypatch)
    runs = pq.read_metadata(published / "one/export/runs.parquet").num_rows
    assert f"{runs} negotiations replayed. Everything matches" in capsys.readouterr().out


@pytest.mark.parametrize("change", ["price", "offer"])
def test_a_changed_record_is_noticed(published: Path, monkeypatch: pytest.MonkeyPatch, change: str) -> None:
    path = published / ("one/export/runs.parquet" if change == "price" else "one/export/turns.parquet")
    table = pq.read_table(path)
    rows = table.to_pylist()
    if change == "price":
        next(r for r in rows if r["deal"])["price_cents"] += 100
    else:
        row = next(r for r in rows if r["role"] == "buyer" and '"OFFER"' in r["effective_json"])
        action = json.loads(row["effective_json"])
        row["effective_json"] = json.dumps({**action, "price_cents": action["price_cents"] + 100})
    pq.write_table(pa.Table.from_pylist(rows, table.schema), path)
    with pytest.raises(SystemExit, match=r"price|state after turn"):
        check(published, monkeypatch)


def test_the_charts_on_github_show_the_current_numbers() -> None:
    """After a change: python paper/build.py --charts docs/figures"""
    build = load("build")
    numbers = json.loads((ROOT / "paper/numbers.json").read_text(encoding="utf-8"), object_hook=build.Node)
    paper = build.Paper(numbers)
    for draw in (paper.models, paper.room, paper.tough, paper.thinking):
        draw()
    assert len(paper.figures) == 4
    for name, svg in paper.figures.items():
        stored = (ROOT / f"docs/figures/{name}.svg").read_text(encoding="utf-8")
        assert stored == build.standalone(svg) + "\n"
