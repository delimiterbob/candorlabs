"""Draws the main comparison of scripts/compare_studies.py: the effect of a lie for each model. Reads its CSV.

uv run python scripts/plot_comparison.py <folder>/comparisons.csv docs/figures/effect-of-a-lie.svg
"""

from __future__ import annotations

import csv
import sys
from pathlib import Path
from xml.sax.saxutils import escape

NAMES = {
    "live-claude-haiku-5-5": "Claude Haiku 5.5",
    "live-openai-gpt-6-luna": "GPT-6 Luna",
    "live-deepseek-deepseek-v4-1-flash-1017": "DeepSeek V4.1 Flash",
    "live-qwen-qwen4-35b-a3b": "Qwen4 35B A3B",
    "live-z-ai-glm-5-3-flash": "GLM 5.3 Flash",
    "live-minimax-minimax-m3-1-flash": "MiniMax M3.1 Flash",
    "live-google-gemini-3-8-flash": "Gemini 3.8 Flash",
    "live-openai-gpt-6-1-terra": "GPT-6.1 Terra",
    "live-qwen-qwen4-max": "Qwen4 Max",
    "live-claude-sonnet-5-5": "Claude Sonnet 5.5",
    "live-openai-gpt-6-2-sol": "GPT-6.2 Sol",
    "live-google-gemini-4-hydrogen": "Gemini 4 Hydrogen",
    "live-x-ai-grok-4-7": "Grok 4.7",
    "live-z-ai-glm-5-4": "GLM 5.4",
    "live-moonshotai-kimi-k3-1-pro": "Kimi K3.1 Pro",
}
PANELS = (("under_1000bps", "Told 10% too little"), ("under_2500bps", "Told 25% too little"))
LOW, HIGH, STEP = -50_000, 25_000, 25_000
LEFT, WIDTH, GAP, TOP, ROW = 180, 300, 64, 92, 26
Interval = tuple[float, float, float]


def intervals(rows: list[dict[str, str]], report: str) -> list[tuple[str, Interval, str]]:
    """Label, interval and kind, from top to bottom: all models, each model, the fixed rule."""
    found = {
        (r["question"], r["comparison"]): (float(r["estimate"]), float(r["t_low"]), float(r["t_high"]))
        for r in rows
        if r["outcome"] == "utility_usd"
    }
    models = {c.removeprefix(f"{report}, "): v for (q, c), v in found.items() if q == "1" and report in c}
    (everyone,) = (k for k in models if k.startswith("all "))
    missing = set(models) - set(NAMES) - {everyone}
    if missing:
        raise SystemExit(f"no name for {', '.join(sorted(missing))}")
    table = [(f"All {everyone.split()[1]} models", models[everyone], "all")]
    table += [(name, models[key], "model") for key, name in NAMES.items() if key in models]
    return [*table, ("Fixed rule, no AI", found["9", f"{report}, fixed rule alone"], "rule")]


def usd(value: float) -> str:
    return "0" if value == 0 else f"{'+' if value > 0 else '-'}${abs(value) / 1000:,.0f}k"


def draw(rows: list[dict[str, str]]) -> str:
    tables = {report: intervals(rows, report) for report, _ in PANELS}
    count = len(tables[PANELS[0][0]])
    bottom = TOP + (count + 1) * ROW
    total = LEFT + 2 * WIDTH + GAP + 24
    out = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {total} {bottom + 48}" role="img" '
        'font-family="system-ui, -apple-system, Segoe UI, sans-serif" font-size="13" fill="#191919">',
        "<title>Effect of understating the value on the buyer's true gain, for each model</title>",
        f'<rect width="{total}" height="{bottom + 48}" fill="#ffffff"/>',
        '<text x="16" y="28" font-size="16" font-weight="600">What the lie changes for the buyer, in dollars '
        "per negotiation</text>",
        '<text x="16" y="48" fill="#666666">Compared with an honest report. Dot: average. Line: 95% '
        "interval. Left of zero, the buyer loses.</text>",
    ]
    for panel, (report, title) in enumerate(PANELS):
        start = LEFT + panel * (WIDTH + GAP)

        def x(value: float, start: int = start) -> float:
            return round(start + (min(max(value, LOW), HIGH) - LOW) / (HIGH - LOW) * WIDTH, 1)

        out.append(f'<text x="{start}" y="{TOP - 14}" font-weight="600">{title}</text>')
        for tick in range(LOW, HIGH + 1, STEP):
            color, width = ("#9c9c9c", 1.5) if tick == 0 else ("#e6e6e6", 1)
            out.append(
                f'<line x1="{x(tick)}" x2="{x(tick)}" y1="{TOP - 4}" y2="{bottom}" stroke="{color}" '
                f'stroke-width="{width}"/><text x="{x(tick)}" y="{bottom + 18}" text-anchor="middle" '
                f'font-size="12" fill="#666666">{usd(tick)}</text>'
            )
        for number, (label, (estimate, low, high), kind) in enumerate(tables[report]):
            y = (
                TOP
                + ROW * number
                + ROW / 2
                + (ROW / 2 if kind != "all" else 0)
                + (4 if kind == "rule" else 0)
            )
            color = "#767676" if kind == "rule" else "#257de0"
            if panel == 0:
                weight = ' font-weight="600"' if kind == "all" else ""
                out.append(f'<text x="16" y="{y + 4.5}"{weight}>{escape(label)}</text>')
            tip = f"{label}: {estimate:,.0f} dollars ({low:,.0f} to {high:,.0f})"
            out.append(
                f"<g><title>{escape(tip)}</title>"
                f'<line x1="{x(low)}" x2="{x(high)}" y1="{y}" y2="{y}" stroke="{color}" '
                f'stroke-width="{3 if kind == "all" else 2}" stroke-linecap="round"/>'
                f'<circle cx="{x(estimate)}" cy="{y}" r="{6 if kind == "all" else 4.5}" fill="{color}" '
                'stroke="#ffffff" stroke-width="2"/></g>'
            )
            for value, edge in ((low, LOW), (high, HIGH)):
                if (value - edge) * (1 if edge == LOW else -1) < 0:
                    raise SystemExit(f"{label}: {value:,.0f} lies outside the axis")
    out.append("</svg>")
    return "\n".join(out) + "\n"


def main(source: Path, target: Path) -> None:
    with source.open(encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(draw(rows), encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]))
