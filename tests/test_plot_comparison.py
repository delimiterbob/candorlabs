"""scripts/plot_comparison.py: the chart shows every model with its own numbers, or fails."""

from __future__ import annotations

import importlib.util
import xml.etree.ElementTree as ET

import pytest

from candorlabs.config.template import load_model_set
from conftest import ROOT

SPEC = importlib.util.spec_from_file_location("plot_comparison", ROOT / "scripts/plot_comparison.py")
assert SPEC is not None
assert SPEC.loader is not None
plot = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(plot)


def rows(estimate: str = "-4000", model: str = "live-claude-haiku-5-5") -> list[dict[str, str]]:
    table = []
    for report in ("under_1000bps", "under_2500bps"):
        for question, name in (
            ("1", "all 1 models"),
            ("1", model),
            ("9", "fixed rule alone"),
            ("9", "other"),
        ):
            for outcome in ("utility_usd", "deal_share"):
                value = estimate if name == model else "-1000"
                table.append(
                    {"question": question, "comparison": f"{report}, {name}", "outcome": outcome}
                    | {"estimate": value, "t_low": "-9000", "t_high": "2000"}
                )
    return table


def test_the_chart_shows_every_row_with_its_own_numbers() -> None:
    root = ET.fromstring(plot.draw(rows()))
    tips = [t.text for t in root.iter("{http://www.w3.org/2000/svg}title")][1:]
    assert tips == 2 * [
        "All 1 models: -1,000 dollars (-9,000 to 2,000)",
        "Claude Haiku 5.5: -4,000 dollars (-9,000 to 2,000)",
        "Fixed rule, no AI: -1,000 dollars (-9,000 to 2,000)",
    ]


def test_nothing_is_cut_off_or_left_unnamed() -> None:
    wide = rows()
    wide[0]["t_low"] = "-50001"
    with pytest.raises(SystemExit, match="outside the axis"):
        plot.draw(wide)
    with pytest.raises(SystemExit, match="no name for live-unknown"):
        plot.draw(rows(model="live-unknown"))


def test_every_model_of_every_set_has_a_name() -> None:
    models = set()
    for path in (ROOT / "configs/model-sets").glob("*.yaml"):
        models |= {lock.model_id for lock in load_model_set(path).locks.values()}
    assert len(plot.NAMES) == len(models) == 15
