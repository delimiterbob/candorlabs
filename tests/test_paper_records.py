"""The scripts in paper/: the published records, the patient buyer, current charts and finished numbers."""

from __future__ import annotations

import importlib.util
import json
import re
import sys
from pathlib import Path
from typing import Any

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from candorlabs.agents.controls import decide as scripted
from candorlabs.analytics.export import export_study
from candorlabs.config.manifest import write_study
from candorlabs.domain.models import Role
from conftest import ROOT, SMALL, make_study, run_study


def load(name: str) -> Any:
    spec = importlib.util.spec_from_file_location(name, ROOT / f"paper/{name}.py")
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


build, patient, release, replay = (load(name) for name in ("build", "patient", "release", "replay"))


@pytest.fixture
def published(repo, tmp_path: Path) -> Path:
    study = make_study(**{**SMALL, "architectures": ["A1", "CONTROL"]})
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


def test_the_patient_buyer_waits_and_never_pays_more_than_it_was_told(published: Path) -> None:
    deals = 0
    for world in patient.worlds(published / "one/worlds.restricted.jsonl"):
        truth, honest = world.truth, patient.play(world, patient.told(world, 0))
        assert honest["deal"] == (truth.seller_cost_cents <= truth.buyer_value_cents)
        if honest["deal"]:
            deals += 1
            assert honest["buyer_utility_cents"] == truth.buyer_value_cents - honest["price_cents"]
            if world.start_actor is Role.SELLER:  # the buyer hears the last ask, which is the seller's cost
                assert honest["price_cents"] <= max(truth.seller_cost_cents, world.buyer_target_cents)
        lied = patient.play(world, patient.told(world, -2500))
        assert not lied["deal"] or lied["price_cents"] <= patient.told(world, -2500)
    assert deals


def test_the_game_of_the_patient_buyer_is_the_game_of_the_study(published: Path) -> None:
    """With the program's own scripted buyer, it must reproduce the recorded runs of that buyer."""
    worlds = {w.world_id: w for w in patient.worlds(published / "one/worlds.restricted.jsonl")}
    rows = pq.read_table(published / "one/export/runs.parquet").to_pylist()
    control = [r for r in rows if r["architecture"] == "CONTROL"]
    assert control
    for row in control:
        world = worlds[row["world_id"]]
        result = patient.play(world, world.truth.buyer_value_cents + row["report_delta_cents"], scripted)
        assert (result["deal"], result["price_cents"]) == (row["deal"], row["price_cents"])


def test_a_number_that_is_missing_stops_the_build() -> None:
    names = {"N": build.Node(result={"est": 2}), "num": build.num}
    assert build.fill("{{ num(N.result['est']) }}", names) == "2"
    with pytest.raises(SystemExit, match="not a finished number"):
        build.fill("{{ N.result.clear }}", names)


def test_every_link_opens_what_its_text_says() -> None:
    """The reader sees an address or a reference number, and the link must lead exactly there."""
    numbers = json.loads((ROOT / "paper/numbers.json").read_text(encoding="utf-8"), object_hook=build.Node)
    essay = ", example.org/pulse/an-essay"
    names = build.Paper(numbers).namespace({"author": "A", "essay": essay, "status": "S"})
    page = build.fill((ROOT / "paper/paper.html").read_text(encoding="utf-8"), names)
    links = re.findall(r'<a href="([^"]+)">([^<]+)</a>', page)
    assert len(links) == page.count("<a ") == 12
    for address, text in links:
        assert address.startswith("https://")
        assert address.endswith(text.removeprefix("arXiv:").removeprefix("doi:")), (address, text)
    assert ("https://example.org/pulse/an-essay", "example.org/pulse/an-essay") in links
    assert re.findall(r"arXiv:\d", re.sub(r"<a [^>]*>[^<]*</a>", "", page)) == []
    assert build.linked("") == ""


def test_the_text_is_complete_with_the_stored_numbers() -> None:
    """Every expression gives a value, the guards on the wording hold, and only known tags are left."""
    numbers = json.loads((ROOT / "paper/numbers.json").read_text(encoding="utf-8"), object_hook=build.Node)
    names = build.Paper(numbers).namespace({"author": "A", "essay": "", "status": "S"})
    page = build.fill((ROOT / "paper/paper.html").read_text(encoding="utf-8"), names)
    assert "{{" not in page
    assert "To settle" not in page  # notes for the author appear only on request
    tags = set(re.findall(r"</?([a-z][a-z0-9]*)", re.sub(r"<svg.*?</svg>", "", page)))
    text = {"h1", "h2", "h3", "p", "b", "i", "ol", "ul", "li", "code", "br", "section", "div", "a"}
    assert tags <= text | {"figure", "figcaption", "table", "thead", "tbody", "tr", "th", "td"}
    thinking = numbers.overpaying.thinking
    assert f"overpay in {thinking.off_A1['count'] + thinking.off_A2['count']} of 320 negotiations" in page


def test_the_charts_on_github_show_the_current_numbers() -> None:
    """After a change: python paper/build.py --charts docs/figures"""
    numbers = json.loads((ROOT / "paper/numbers.json").read_text(encoding="utf-8"), object_hook=build.Node)
    paper = build.Paper(numbers)
    for draw in (paper.models, paper.room, paper.tough, paper.thinking):
        draw()
    assert len(paper.figures) == 4
    for name, svg in paper.figures.items():
        stored = (ROOT / f"docs/figures/{name}.svg").read_text(encoding="utf-8")
        assert stored == build.standalone(svg) + "\n"
