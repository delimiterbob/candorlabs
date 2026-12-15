# The paper

The source of the preprint [*Should You Lie to Your AI Agent?*](https://bitandbeing.com/research/should-you-lie-to-your-ai-agent/),
published on Bit & Being in December 2026 ([PDF](https://bitandbeing.com/papers/should-you-lie-to-your-ai-agent-preprint.pdf)).
It is exploratory work. No study was registered in advance. The code is in
this repository, and [the records are a download](https://github.com/delimiterbob/candorlabs/releases/tag/records-1) (10.5 MB).

| File | What it is |
|---|---|
| `paper.html` | The text. Every number from the studies is an expression in double braces. |
| `calculate.py` | Calculates these numbers from the exported records, apart from the program's own analysis. |
| `patient.py` | A patient buyer without AI that plays the same games, for comparison. |
| `numbers.json` | Its result. No negotiation records, only averages, intervals and counts. |
| `release.py`, `DATASET.md` | Copy the records into a folder and a ZIP file that can be published, with a description. |
| `replay.py` | Replays every negotiation from that folder and compares it with the record. |
| `build.py`, `style.css` | Fill in the numbers, draw the figures and print the PDF. With `--charts` they also draw the charts for the pages on GitHub. |

    uv run python paper/calculate.py <folder with the studies> --out paper/numbers.json
    uv run python paper/release.py <folder with the studies> <new folder>
    uv run python paper/replay.py <that folder>
    uv run python paper/build.py --browser <path to Chrome or Edge> --charts docs/figures

The result goes to `paper/out`, which Git ignores. The author's name comes from `paper/local.json`, which Git ignores too.
The page loads the font EB Garamond from Google Fonts.
