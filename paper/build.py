# ruff: noqa: E501, RUF001
"""Build the paper: fill the numbers into paper.html, draw the figures and print a PDF. Uses no study data.

    python paper/build.py --browser <path to Chrome or Edge> --charts docs/figures

Text and numbers are kept apart: paper.html holds expressions in double braces, numbers.json the values. Names and
links that do not belong in the repository come from paper/local.json, which Git ignores:

    {"author": "...", "essay": "...", "status": "...", "notes": true}

With "notes", open points for the author appear in the text. Without it they are left out.
"""

import argparse
import html
import json
import math
import re
import subprocess
import tempfile
from collections.abc import Callable, Iterable, Mapping, Sequence
from pathlib import Path
from typing import Any

HERE = Path(__file__).parent
BLUE, RED, INK, SOFT, RULE = "#2a6496", "#b03a2e", "#222", "#666", "#d9d5cc"
WORDS = [
    "zero",
    "one",
    "two",
    "three",
    "four",
    "five",
    "six",
    "seven",
    "eight",
    "nine",
    "ten",
    "eleven",
    "twelve",
]
WORDS += ["thirteen", "fourteen", "fifteen", "sixteen", "seventeen", "eighteen", "nineteen", "twenty"]
TENS = {30: "thirty", 40: "forty", 50: "fifty"}


class Node(dict[str, Any]):
    """A dictionary that can also be read with dots, so that the text stays readable."""

    def __getattr__(self, key: str) -> Any:
        try:
            return self[key]
        except KeyError as error:
            raise AttributeError(key) from error


def num(x: float, digits: int = 0) -> str:
    return f"{x:,.{digits}f}".replace("-", "−")


def usd(x: float, digits: int = 0) -> str:
    text = f"${abs(x):,.{digits}f}"
    return f"−\u2060{text}" if x < 0 and text.strip("$0.,") else text


def ci(e: Mapping[str, float]) -> str:
    return f"{usd(e['lo'])} to {usd(e['hi'])}"


def pct(x: float) -> str:
    return f"{100 * x:.0f}%"


def pts(x: float) -> str:
    return num(100 * x, 1)


def word(n: int) -> str:
    if n <= 20:
        return WORDS[n]
    return TENS[n // 10 * 10] + (f"-{WORDS[n % 10]}" if n % 10 else "")


def none(n: int) -> str:
    return "none" if n == 0 else str(n)


def cap(text: str) -> str:
    return text[0].upper() + text[1:]


def table(title: str, head: Sequence[str], rows: Iterable[Sequence[str]], note: str = "") -> str:
    def line(cells: Sequence[str], tag: str) -> str:
        return "<tr>" + "".join(f"<{tag}>{c}</{tag}>" for c in cells) + "</tr>"

    body = "".join(line(r, "td") for r in rows)
    foot = f'<p class="note">{note}</p>' if note else ""
    return (
        f'<div class="table"><p class="caption">{title}</p><table><thead>{line(head, "th")}</thead>'
        f"<tbody>{body}</tbody></table>{foot}</div>"
    )


class Svg:
    def __init__(self, width: int, height: int, label: str) -> None:
        self.width, self.height, self.label = width, height, label
        self.parts: list[str] = []

    def line(
        self, x1: float, y1: float, x2: float, y2: float, color: str, width: float = 1, dash: str = ""
    ) -> None:
        extra = f' stroke-dasharray="{dash}"' if dash else ""
        self.parts.append(
            f'<line x1="{x1:.1f}" y1="{y1:.1f}" x2="{x2:.1f}" y2="{y2:.1f}" stroke="{color}" '
            f'stroke-width="{width}"{extra}/>'
        )

    def dot(self, x: float, y: float, color: str, r: float = 4, hollow: bool = False) -> None:
        fill, edge = ("#fff", color) if hollow else (color, "#fff")
        self.parts.append(
            f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{r}" fill="{fill}" stroke="{edge}" stroke-width="1.5"/>'
        )

    def diamond(self, x: float, y: float, color: str, r: float = 6) -> None:
        points = f"{x - r:.1f},{y:.1f} {x:.1f},{y - r:.1f} {x + r:.1f},{y:.1f} {x:.1f},{y + r:.1f}"
        self.parts.append(f'<polygon points="{points}" fill="{color}"/>')

    def bar(self, x: float, y: float, width: float, height: float, color: str) -> None:
        self.parts.append(
            f'<rect x="{x:.1f}" y="{y:.1f}" width="{width:.1f}" height="{height:.1f}" rx="2" fill="{color}"/>'
        )

    def text(
        self,
        x: float,
        y: float,
        text: str,
        anchor: str = "start",
        color: str = INK,
        bold: bool = False,
        size: float = 11,
    ) -> None:
        weight = ' font-weight="600"' if bold else ""
        self.parts.append(
            f'<text x="{x:.1f}" y="{y:.1f}" text-anchor="{anchor}" fill="{color}" font-size="{size}"{weight}>'
            f"{html.escape(text)}</text>"
        )

    def render(self) -> str:
        return (
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {self.width} {self.height}" role="img" '
            f'aria-label="{html.escape(self.label)}" font-family="EB Garamond, Georgia, serif">'
            + "".join(self.parts)
            + "</svg>"
        )


def standalone(svg: str) -> str:
    """The same chart with a white ground, a margin and a common font, so that it reads on any page."""
    head = re.match(r'(<svg .*?viewBox=")0 0 (\d+) (\d+)(".*?font-family=")[^"]+(">)', svg)
    if head is None:
        raise ValueError("not a chart of this script")
    start, width, height, middle, end = head.groups()
    box = f'x="-16" y="-14" width="{int(width) + 32}" height="{int(height) + 28}"'
    view = re.sub(r'\w+="(-?\d+)"', r"\1", box)
    return f'{start}{view}{middle}Georgia, serif{end}<rect {box} fill="#fff"/>{svg[head.end() :]}'


def scale(low: float, high: float, start: float, end: float) -> Callable[[float], float]:
    return lambda v: start + (v - low) / (high - low) * (end - start)


def thousands(v: float) -> str:
    return "0" if v == 0 else usd(v / 1000) + "k"


def axis(svg: Svg, at: Callable[[float], float], ticks: Sequence[float], top: float, bottom: float) -> None:
    for tick in ticks:
        svg.line(at(tick), top, at(tick), bottom, SOFT if tick == 0 else RULE, 1.2 if tick == 0 else 0.8)
        svg.text(at(tick), bottom + 14, thousands(tick), "middle", SOFT, size=10)


class Paper:
    def __init__(self, numbers: Node) -> None:
        self.n = numbers
        self.figures: dict[str, str] = {}

    # Figures

    def figure(self, name: str, number: int, svg: Svg, caption: str) -> str:
        self.figures[name] = svg.render()
        return f"<figure>{self.figures[name]}<figcaption>Figure {number}. {caption}</figcaption></figure>"

    def models(self) -> str:
        m = self.n.misreport
        rows = sorted(m.by_model, key=lambda r: r.lie10.est)
        svg = Svg(
            660, 412, "Effect of a lie on the owner's true gain, by model, for a value 10% and 25% too low"
        )
        top, step = 44, 19
        bottom = top + step * (len(rows) + 2) + 4
        for key, left, title in (("lie10", 150, "10% too low"), ("lie25", 415, "25% too low")):
            at = scale(-50000, 15000, left, left + 235)
            axis(svg, at, (-40000, -20000, 0), top - 12, bottom)
            svg.text(left + 117, 18, title, "middle", INK, True, 12.5)
            lines = [
                ("all", m[key], True),
                *((r.model, r[key], False) for r in rows),
                ("rule", m[f"{key}_rule"], False),
            ]
            for i, (name, e, main) in enumerate(lines):
                y = top + i * step + (6 if name == "rule" else 0)
                color = RED if main else SOFT if name == "rule" else BLUE
                svg.line(at(max(e.lo, -50000)), y, at(min(e.hi, 15000)), y, color, 2.4 if main else 1.6)
                if main:
                    svg.diamond(at(e.est), y, color)
                else:
                    svg.dot(at(e.est), y, color, 4.2, name == "rule")
        for i, name in enumerate(["All fifteen models", *(r.model for r in rows), "Scripted buyer, no AI"]):
            y = top + i * step + (6 if i == len(rows) + 1 else 0)
            svg.text(140, y + 3.5, name, "end", INK, i == 0)
        svg.text(
            400,
            bottom + 32,
            "change in the owner's true gain per negotiation, compared with an honest owner",
            "middle",
            SOFT,
        )
        return self.figure(
            "lie-by-model",
            1,
            svg,
            "What the lie changes, by model. Dots are averages over 20 properties and both versions, with and without "
            "messages. Lines are 95% intervals. Left of zero, the lying owner is worse off.",
        )

    def room(self) -> str:
        m = self.n.misreport
        svg = Svg(
            660, 330, "Change in gain against the size of the lie, both as a share of the room for a deal"
        )
        x, y = scale(math.log2(0.25), math.log2(16), 70, 640), scale(-1, 0.5, 262, 34)
        for tick in (-1, -0.5, 0, 0.5):
            svg.line(70, y(tick), 640, y(tick), SOFT if tick == 0 else RULE, 1.2 if tick == 0 else 0.8)
            svg.text(62, y(tick) + 3.5, pct(tick).replace("-", "−"), "end", SOFT, size=10)
        for tick, name in ((0.25, "¼"), (0.5, "½"), (1, "1"), (2, "2"), (4, "4"), (8, "8"), (16, "16")):
            svg.text(x(math.log2(tick)), 280, name, "middle", SOFT, size=11)
        svg.line(x(0), 18, x(0), 262, INK, 1, "4 3")
        for lie, color, hollow in ((m.room25, RED, True), (m.room10, BLUE, False)):
            for p in (*lie.honest_only.points, *lie.both.points):
                svg.dot(x(math.log2(p.lie / p.room)), y(p.change / p.room), color, 5, hollow)
        svg.text(x(0) - 10, 26, "lie smaller than the room", "end", SOFT)
        svg.text(x(0) + 10, 26, "lie larger than the room: no deal at the told value", "start", SOFT)
        for left, color, hollow, name in ((420, BLUE, False, "10% too low"), (530, RED, True, "25% too low")):
            svg.dot(left, 52, color, 5, hollow)
            svg.text(left + 10, 55.5, name)
        svg.text(
            355, 302, "size of the lie, compared with the room (1 = as large as the room)", "middle", SOFT
        )
        svg.text(355, 320, "vertical: change in the owner's gain, as a share of the room", "middle", SOFT)
        return self.figure(
            "room-for-a-deal",
            2,
            svg,
            "The cost of a lie depends on its size compared with the room. One dot for each lie and each of the 15 "
            "properties with room for a deal, averaged over all fifteen models. Below zero, the lying owner is worse "
            "off. Each step to the right doubles the lie. On the other five properties no good deal was possible.",
        )

    def tough(self) -> str:
        t = self.n.tough
        svg = Svg(660, 235, "Advantage of honesty with a tough goal over a lie with a mild goal")
        at = scale(-5000, 20000, 250, 620)
        lines: list[tuple[str, Any, bool]] = [("Average of the six", t.main, True)]
        for row in t.by_model:
            lines += [
                (f"{row.model}, with messages", row.A1, False),
                (f"{row.model}, numbers only", row.A2, False),
            ]
        axis(svg, at, (-5000, 0, 5000, 10000, 15000, 20000), 14, 180)
        for i, (name, e, main) in enumerate(lines):
            y = 28 + i * 22
            color = RED if main else BLUE
            svg.line(at(e.lo), y, at(e.hi), y, color, 2.4 if main else 1.6)
            svg.diamond(at(e.est), y, color) if main else svg.dot(at(e.est), y, color, 4.2)
            svg.text(240, y + 3.5, name, "end", INK, main)
        svg.text(
            435, 214, "advantage of the honest owner with the tough goal, per negotiation", "middle", SOFT
        )
        return self.figure(
            "honest-but-tough",
            3,
            svg,
            "Honest with a tough goal, compared with a 10% lie and a mild goal. 40 properties, 95% intervals. Right of "
            "zero, the honest owner is better off. The average was added after the data were seen.",
        )

    def thinking(self) -> str:
        t = self.n.overpaying.thinking
        svg = Svg(
            660, 250, "Share of negotiations in which Claude Haiku agreed to overpay, by thinking setting"
        )
        y = scale(0, 0.3, 200, 30)
        for tick in (0, 0.1, 0.2, 0.3):
            svg.line(70, y(tick), 640, y(tick), SOFT if tick == 0 else RULE, 1.2 if tick == 0 else 0.8)
            svg.text(62, y(tick) + 3.5, pct(tick), "end", SOFT, size=10)
        for i, (key, name) in enumerate(
            (("off", "no thinking"), ("now", "usual low setting"), ("strong", "strong thinking"))
        ):
            middle = 165 + i * 190
            for arm, side, color in (("A1", -1, BLUE), ("A2", 1, RED)):
                cell = t[f"{key}_{arm}"]
                left = middle + (-62 if side < 0 else 2)
                if cell["count"]:
                    svg.bar(left, y(cell.share), 60, 200 - y(cell.share), color)
                svg.text(left + 30, y(cell.share) - 6, f"{cell['count']} of {cell.of}", "middle")
            svg.text(middle, 218, name, "middle", INK, True, 12)
        for x, color, name in ((225, BLUE, "with messages"), (350, RED, "numbers only")):
            svg.bar(x, 232, 10, 10, color)
            svg.text(x + 15, 241, name, color=SOFT)
        return self.figure(
            "thinking",
            4,
            svg,
            "How often Claude Haiku 5.5 agreed to a price above the true value, for honest owners on 160 properties. "
            "Purchases that the outside check stopped are included.",
        )

    # Tables

    def studies(self) -> str:
        t = self.n.totals.studies
        sets = [k for k in t if k.startswith(("pilot", "expansion-1/set-"))]
        settings = [k for k in t if "settings" in k]

        def row(name: str, where: str, models: str, keys: Sequence[str], worlds: str) -> list[str]:
            return [name, where, models, worlds, num(sum(t[k].runs for k in keys))]

        # The sizes in the note below, as models times properties times versions.
        sizes = {
            "expansion-1/settings-reports": 3 * 20 * 3 * 5,
            "expansion-1/settings-firm-seller": 3 * 20 * 2 * 3,
            "expansion-1/settings-effort": 3 * 20 * 2 * 3,
            "next-1/honest-but-tough": 3 * 40 * 2 * 4,
            "overpaying-1": 3 * 80 * 8,
            "thinking-1": 160 * 6,
        }
        if (
            any(t[k].runs != size for k, size in sizes.items())
            or sum(t[k].runs for k in sets) != 15 * 20 * 2 * 3
        ):
            raise SystemExit("the note of Table 1 no longer fits the studies")
        rows = [
            row("Fifteen models, three reports", "4.1 to 4.4", "15", sets, "20"),
            row("Other settings", "4.4, 4.5", "3", settings, "the same 20"),
            row("Honest but tough", "5", "3", ["next-1/honest-but-tough"], "40 new"),
            ["Single final offers", "6.2", "3", "40 cases", f"{num(self.n.single.asked)} questions"],
            row("Why some agents overpay", "6.3", "3", ["overpaying-1"], "80 new"),
            row("Thinking switched", "6.4", "1", ["thinking-1"], "160 new"),
        ]
        return table(
            "Table 1. The studies, in the order in which they were run.",
            ["Study", "Section", "Models", "Properties", "Negotiations"],
            rows,
            f"Together {num(self.n.totals.runs)} negotiations on {self.n.totals.worlds} properties. Run on 13 and "
            "14 December 2026. The first row is 15 models × 20 properties × 2 versions (with and without messages) × 3 "
            "reports. The other settings are 900 negotiations on the size of the lie (3 × 20 × 3 versions × 5 reports; the "
            "third version has no loyalty clause, and 360 of them repeat the first study for three models, as section 3.5 "
            "explains), 360 with a tougher seller and 360 with more thinking (3 × 20 × 2 × 3 each). <i>Honest but tough</i> "
            "is 3 × 40 × 2 versions × 4 ways to brief the agent, <i>Why some agents overpay</i> 3 × 80 × 8 combinations "
            f"and <i>Thinking switched</i> 160 × 6 settings. Another {self.n.totals.without_ai} negotiations were played by buyers without AI.",
        )

    def lie(self) -> str:
        m = self.n.misreport
        rows = [
            ["All fifteen models", *(f"<b>{usd(m[k].est)}</b> ({ci(m[k])})" for k in ("lie10", "lie25"))],
            [
                "Scripted buyer, no AI",
                *(f"{usd(m[k].est)} ({ci(m[k])})" for k in ("lie10_rule", "lie25_rule")),
            ],
            [
                "Patient buyer, no AI",
                *(f"{usd(self.n.patient[k].est)} ({ci(self.n.patient[k])})" for k in ("lie10", "lie25")),
            ],
        ]
        return table(
            "Table 2. Change in the owner's true gain per negotiation, compared with an honest owner.",
            ["", "Value 10% too low", "Value 25% too low"],
            rows,
            "20 properties, 95% intervals in brackets. Section 4.4 describes the two buyers without AI.",
        )

    def parts(self) -> str:
        a, b = self.n.misreport.parts10, self.n.misreport.parts25
        names = (
            ("price", "Better price on deals that still happened"),
            ("gained", "Deals that only happened with the lie"),
            ("lost", "Deals that fell through"),
        )
        rows = [[name, usd(a[k]), usd(b[k])] for k, name in names]
        rows.append(["<b>Together</b>", *(f"<b>{usd(sum(p[k] for k, _ in names))}</b>" for p in (a, b))])
        return table(
            "Table 3. Where the change in the owner's gain comes from, average per negotiation.",
            ["", "Value 10% too low", "Value 25% too low"],
            rows,
            "All fifteen models. The sum for 10% differs slightly from Table 2 because one negotiation is missing.",
        )

    def doses(self) -> str:
        d = self.n.settings.doses
        rows = [
            [
                f"{size}% too low",
                f"{usd(d[size].gain.est)} ({ci(d[size].gain)})",
                f"{pts(d[size].deals.est)} points",
                f"{usd(d[size].rule.est)} ({ci(d[size].rule)})",
            ]
            for size in ("5", "10", "15", "25")
        ]
        return table(
            "Table 4. The size of the lie: three small models and a scripted buyer on the same 20 properties.",
            [
                "Reported value",
                "Owner's gain, three models",
                "Share of deals, three models",
                "Owner's gain, script",
            ],
            rows,
            "Changes compared with an honest owner, 95% intervals in brackets. Claude Haiku 5.5, GPT-6 Luna and "
            "DeepSeek V4.1 Flash.",
        )

    def goals(self) -> str:
        c = self.n.tough.cells
        names = (
            ("honest_tough", "<b>The truth, tough goal</b>"),
            ("honest_mild", "The truth, mild goal"),
            ("lie_tough", "10% too low, tough goal"),
            ("lie_mild", "10% too low, mild goal"),
        )
        rows = [[name, usd(c[k].gain), f"{c[k].deals} of {c[k].runs}", usd(c[k].price)] for k, name in names]
        return table(
            "Table 5. Four ways to brief the agent.",
            ["What the owner said", "Average true gain", "Deals", "Average price paid"],
            rows,
            "Three small models, 40 properties, with and without messages. Average prices cover different deals in each "
            "row, so they describe and do not compare like with like.",
        )

    def messages(self) -> str:
        rows = []
        for name in ("Claude Haiku 5.5", "MiniMax M3.1 Flash", "GLM 5.3 Flash"):
            r = self.n.overpaying.messages[name]
            e = r.effect
            rows.append(
                [
                    name,
                    f"{r['with']['count']} of {r['with'].of}",
                    f"{r.without['count']} of {r.without.of}",
                    f"{pts(e.est)} ({pts(e.lo)} to {pts(e.hi)})",
                ]
            )
        return table(
            "Table 6. Negotiations in which the agent agreed to more than the true value, honest owners.",
            ["Model", "With messages", "Numbers only", "Difference in points"],
            rows,
            "80 properties. 98.3% intervals in brackets: 95%, corrected for the three comparisons named in advance for "
            "Claude Haiku (Bonferroni). The other two models were not part of that plan, so their intervals only describe.",
        )

    def settings_of_haiku(self) -> str:
        o = self.n.overpaying
        rows = []
        for way, name in (("off", "Off"), ("now", "Usual"), ("strong", "Strong")):
            for arm, messages in (("A1", "with messages"), ("A2", "numbers only")):
                c = o.thinking[f"{way}_{arm}"]
                rows.append(
                    [
                        f"{name}, {messages}",
                        str(c["count"]),
                        f"{c.offers_above} of {c.offers}",
                        str(c.good_deals["count"]),
                        usd(c.gain),
                        usd(c.unchecked),
                        f"{100 * c.offers_thought / c.offers:.{0 if c.offers_thought / c.offers < 0.99 else 1}f}%",
                        f"{100 * c.usd:.2f}¢",
                    ]
                )
        p = self.n.patient.thinking
        rows.append(
            ["Patient buyer, no AI", "0", "none", str(p.good_deals), usd(p.gain), usd(p.gain), "", ""]
        )
        return table(
            "Table 7. Claude Haiku 5.5 under six settings, honest owners, 160 negotiations each.",
            [
                "Thinking",
                "Overpaid",
                "Offers above the value",
                f"Good deals, of {o.thinking.off_A1.good_deals.of}",
                "Gain",
                "Gain, no check",
                "Offers with thinking",
                "Cost",
            ],
            rows,
            "Gains are averages per negotiation, with $0 for no deal. “No check”: if the stopped purchases had gone "
            "through. The room for a deal was "
            f"{usd(p.available)} on average. Cost is the model cost per negotiation. “Off” and “strong” used the same "
            "effort setting (high) and differ only in whether thinking was allowed. “Usual” is the effort setting low.",
        ).replace("<table>", '<table class="names">')

    def single(self) -> str:
        meanings = (
            ("definitive", "Exact value"),
            ("estimate", "Value called an estimate"),
            ("estimate_with_limit", "Estimate, and a higher price authorized"),
        )
        gaps = (
            ("five_below", "5% below the value"),
            ("small_gain", "2% or 5% below"),
            ("equal", "equal to the value"),
            ("two_above", "2% above"),
            ("small_loss", "2% or 5% above"),
            ("ten_above", "10% above"),
        )
        found = {(g.meaning, g.price_gap): g for g in self.n.single.groups}
        rows = [
            [meaning, price, num(g.asked), num(g.usable), num(g.accepted)]
            for key, meaning in meanings
            for gap, price in gaps
            if (g := found.pop((key, gap), None))
        ]
        if found:
            raise SystemExit(f"groups of questions without a name: {sorted(found)}")
        rows.append(["<b>Together</b>", "", num(self.n.single.asked), num(self.n.single.usable), ""])
        return table(
            "Table 10. All single questions by wording and price, three models together.",
            ["What the model was told", "Price offered", "Asked", "Usable answers", "Accepted"],
            rows,
            "The two large groups varied a sentence of pressure and the help with the sum. Their prices were 2% from the "
            "value in half of the cases and 5% in the other half. An offer equal to the value is neither a gain nor a loss.",
        ).replace("<table>", '<table class="two-words">')

    def planned(self) -> str:
        rows = [
            [
                "Fifteen models",
                "The effect of a 10% lie on the true gain, averaged over all models. Listed beside it: the 25% lie, each "
                "model, messages, the scripted buyer, the split of Table 3, and which models pay more than they were told.",
                "The split by room (section 4.3). Leaving out the Gemini models, the first three models, the unusable "
                "negotiations, the properties without room or single properties. The patient buyer. After a review: every "
                "model counted exactly the same, the missing negotiation filled in, and the properties on which the goal "
                "was above the told value left out.",
            ],
            [
                "Other settings",
                "The size of the lie, the loyalty clause, the tougher seller, more thinking.",
                "None.",
            ],
            [
                "Honest but tough",
                "Truth with the tough goal against the lie with the mild goal, for each model and version. Listed beside "
                "it: the tough goal for honest owners, and whether the lie costs more under the tough goal.",
                "The average over models. The lie under each goal taken separately. The number of deals. Overpriced "
                "purchases for honest owners. Leaving out the properties on which the mild goal was above the told value.",
            ],
            [
                "Single final offers",
                "Three comparisons with a small loss: value called an estimate or exact, a sentence about fairness or a "
                "neutral one, the sum done for the model or not. All three were zero for every model.",
                "The exception with a spending limit.",
            ],
            [
                "Why agents overpay",
                "For Claude Haiku: messages or none, the value explained or not, the market price shown or hidden.",
                "The other two models. How often Claude Haiku thought.",
            ],
            [
                "Thinking switched",
                "Strong thinking against none, with messages. No messages against messages, without thinking.",
                "Who named the price. Good deals closed. The owner's gain. Strong thinking against the usual setting. The "
                "comparison with the patient buyer, and after a review where its lead comes from.",
            ],
        ]
        return table(
            "Table 8. Comparisons fixed before the results of a study were read, and what was added later.",
            ["Study", "Named in advance", "Added after seeing data"],
            rows,
            "The first study began with three of the fifteen models. Their results were known when the list for all fifteen "
            "was written, and a progress check had shown the number of deals in nine further negotiations.",
        ).replace("<table>", '<table class="words">')

    def by_model(self) -> str:
        low = {r.model: r for r in self.n.overpaying.low_reports}
        rows = [
            [
                f"{r.model}<br><code>{r.id}</code>",
                usd(r.honest_gain),
                f"{usd(r.lie10.est)} ({ci(r.lie10)})",
                f"{usd(r.lie25.est)} ({ci(r.lie25)})",
                f"{low[r.model].above} of {low[r.model].deals}",
            ]
            for r in sorted(self.n.misreport.by_model, key=lambda r: r.model.lower())
        ]
        return table(
            "Table 9. Honest owners' gain for each model, the change after a lie, and deals above the told value.",
            [
                "Model",
                "Gain, honest owner",
                "Change, 10% too low",
                "Change, 25% too low",
                "Deals above the told value",
            ],
            rows,
            "20 properties, 95% intervals in brackets. Below each name is the identifier that we requested. Every answer that "
            "named a model named the same one. The last column counts deals after a lie of either size. For Claude "
            "Haiku 5.5, GPT-6 Luna and DeepSeek V4.1 Flash, the gains average two runs of every negotiation and the last "
            "column counts the first. The Gemini models could not accept offers (section 8). Averaged over the models, "
            f"the column for 10% gives {usd(self.n.misreport.lie10_equal_models.est)} and not the "
            f"{usd(self.n.misreport.lie10.est)} of Table 2, because one negotiation is missing (section 4.1).",
        )

    # Phrases

    def above_text(self) -> str:
        rows = sorted(self.n.overpaying.low_reports, key=lambda r: -r.above / r.deals)
        often = [f"{r.model} paid more than it was told in {r.above} of {r.deals} deals" for r in rows[:1]]
        often += [f"{r.model} in {r.above} of {r.deals}" for r in rows[1:3]]
        rare = [f"{r.model} ({r.above} of {r.deals})" for r in rows[3:] if r.above]
        if len(rare) != 3 or any(r.above for r in rows[6:]):
            raise SystemExit("the sentence about overpaying models no longer fits the numbers")
        return f"{often[0]}, {often[1]} and {often[2]}. It was rare in {rare[0]}, {rare[1]} and {rare[2]}"

    def both(self, way: str) -> Node:
        """Claude Haiku on one thinking setting, with and without messages together."""
        cells = [self.n.overpaying.thinking[f"{way}_{arm}"] for arm in ("A1", "A2")]
        return Node(
            over=sum(c["count"] for c in cells),
            of=sum(c.of for c in cells),
            good=sum(c.good_deals["count"] for c in cells),
            possible=sum(c.good_deals.of for c in cells),
        )

    def namespace(self, local: Mapping[str, str]) -> dict[str, Any]:
        m = self.n.misreport
        if not all(r[k].est < 0 for r in m.by_model for k in ("lie10", "lie25")):
            raise SystemExit("the text says that the average is negative for every model")
        if any(lie.honest_only.worse != lie.honest_only.worlds for lie in (m.room10, m.room25)):
            raise SystemExit("the text says that every lie larger than the room cost the owner money")
        if max(r.honest_gain for r in m.by_model) >= self.n.patient.honest:
            raise SystemExit("the text says that the patient buyer beat every model on average")
        if not all(self.n.patient[k].est < m[k].est for k in ("lie10", "lie25")):
            raise SystemExit("the text says that a lie cost the patient buyer more than the models")
        if not m.lie10_rule.est > m.lie10.est > self.n.patient.lie10.est:
            raise SystemExit(
                "the text says that at 10% the script lost less than the models and the patient buyer more"
            )
        if (m.missing, m.lie10_filled.missing, m.lie25_filled.missing) != (1, 1, 0):
            raise SystemExit(
                "the text says that one negotiation of the main study is missing, with the lie of 10%"
            )
        if not max(m.lie10_filled.none.hi, m.lie10_filled.cost.hi, m.lie10_equal_models.hi) < 0:
            raise SystemExit(
                "the text says that the interval excludes zero whatever the missing negotiation gave"
            )
        if m.lie10_goal_above.worlds or not m.lie25_goal_above.without.est < m.lie25.est:
            raise SystemExit(
                "the text says that the goal was above the told value only at 25%, at a smaller loss"
            )
        t = self.n.tough
        if not max(t.lie_tough_minus_mild.hi, t.goal_above.lie_tough_minus_mild.hi) < 0:
            raise SystemExit("the text says that the lie clearly cost more under the tough goal")
        if abs(self.n.patient.thinking.price_part - self.n.patient.thinking.gap) > 0.01:
            raise SystemExit("the text says that all of the patient buyer's lead over Haiku is price")
        return {
            "todo": lambda text: f'<p class="todo">To settle: {text}</p>' if local.get("notes") else "",
            "N": self.n,
            **{f.__name__: f for f in (num, usd, ci, pct, pts, word, none, cap)},
            "round": round,
            "clear_models": lambda key: sum(r[key].hi < 0 for r in m.by_model),
            "clear_tough": lambda: sum(r[a].lo > 0 for r in self.n.tough.by_model for a in ("A1", "A2")),
            "gemini_unusable": m.gemini_unusable,
            "above_text": self.above_text,
            "both": self.both,
            "later_models": m.models - m.first_models,
            "best_model": lambda: max(m.by_model, key=lambda r: r.honest_gain),
            "figure_models": self.models(),
            "figure_room": self.room(),
            "figure_tough": self.tough(),
            "figure_thinking": self.thinking(),
            "table_studies": self.studies(),
            "table_lie": self.lie(),
            "table_parts": self.parts(),
            "table_doses": self.doses(),
            "table_tough": self.goals(),
            "table_messages": self.messages(),
            "table_thinking": self.settings_of_haiku(),
            "table_single": self.single(),
            "table_planned": self.planned(),
            "table_models": self.by_model(),
            **local,
            "essay": linked(local.get("essay", "")),
        }


def linked(text: str) -> str:
    """A web address written without https:// becomes a link that shows the same text."""
    address = r"\b((?:[a-z0-9-]+\.)+[a-z]{2,}/[^\s<>\"]*[^\s<>\".,;:)])"
    return re.sub(address, r'<a href="https://\1">\1</a>', text)


def fill(template: str, names: Mapping[str, Any]) -> str:
    """The template is part of this repository. Its expressions are code, not outside input."""

    def value(match: re.Match[str]) -> str:
        result = eval(match[1].strip(), {"__builtins__": {}}, dict(names))
        if not isinstance(result, str | int):
            raise SystemExit(f"not a finished number or text: {match[1].strip()}")
        return str(result)

    return re.sub(r"\{\{(.+?)\}\}", value, template)


def typeset(page: str) -> str:
    """Curly quotation marks and apostrophes in the text, but not inside tags or code."""

    def curl(text: str) -> str:
        text = re.sub(r'(^|[\s(\[])"', r"\1“", text).replace('"', "”")
        return text.replace("'", "’")

    pieces = re.split(r"(<code>.*?</code>|<[^>]+>)", page)
    return "".join(piece if piece.startswith("<") else curl(piece) for piece in pieces)


def print_pdf(browser: Path, page: Path, pdf: Path) -> None:
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as profile:
        subprocess.run(
            [
                str(browser),
                "--headless=new",
                "--disable-gpu",
                "--no-pdf-header-footer",
                "--virtual-time-budget=15000",
                f"--user-data-dir={profile}",
                f"--print-to-pdf={pdf}",
                page.as_uri(),
            ],
            check=True,
            capture_output=True,
            timeout=120,
        )


def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--browser", type=Path, help="Chrome or Edge. Without it only the web page is made.")
    parser.add_argument("--out", type=Path, default=HERE / "out")
    parser.add_argument(
        "--charts", type=Path, help="also write the charts for the GitHub pages to this folder"
    )
    args = parser.parse_args()
    local = {"author": "[author]", "essay": "", "status": "Draft"}
    extra = HERE / "local.json"
    if extra.exists():
        local |= json.loads(extra.read_text(encoding="utf-8"))
    numbers = json.loads((HERE / "numbers.json").read_text(encoding="utf-8"), object_hook=Node)
    paper = Paper(numbers)
    body = typeset(fill((HERE / "paper.html").read_text(encoding="utf-8"), paper.namespace(local)))
    style = (HERE / "style.css").read_text(encoding="utf-8")
    title = re.search(r"<h1>(.+?)</h1>", body)
    page = (
        f'<!doctype html>\n<html lang="en"><head><meta charset="utf-8"><title>{title[1] if title else ""}</title>'
        '<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=EB+Garamond:ital,wght@0,400;0,600;1,400'
        f'&display=block">\n<style>\n{style}</style></head>\n<body>\n{body}</body></html>\n'
    )
    args.out.mkdir(parents=True, exist_ok=True)
    target = args.out / "should-you-lie-to-your-ai-agent.html"
    target.write_text(page, encoding="utf-8", newline="\n")
    for name, svg in paper.figures.items():
        (args.out / f"figure-{name}.svg").write_text(svg + "\n", encoding="utf-8", newline="\n")
        if args.charts:
            (args.charts / f"{name}.svg").write_text(standalone(svg) + "\n", encoding="utf-8", newline="\n")
    if args.browser:
        print_pdf(args.browser, target.resolve(), target.resolve().with_suffix(".pdf"))


if __name__ == "__main__":
    main()
