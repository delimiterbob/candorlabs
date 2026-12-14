# Negotiations between AI buyers and a scripted seller

The records behind the paper *Should You Lie to Your AI Agent?* Code: https://github.com/delimiterbob/candorlabs

- 7,480 negotiations over invented properties: 7,260 by fifteen language models and 220 by fixed rules.
- 3,600 answers to a single final offer, by three of these models.
- Collected from 13 to 14 December 2026.

**Synthetic.** No real person, property or payment was involved. **Exploratory.** No study was registered in advance.

**Written by AI.** The buyers' offers, messages and answers are the output of language models. `requested_model` in
`attempts.parquet` names the model, and `endpoint` names the company that ran it, if the call went through OpenRouter.
The sellers' offers come from fixed rules.

## Files

Each study has its own folder.

| File | What it holds |
|---|---|
| `export/runs.parquet` | One row per planned negotiation, with its version, its ending and both results. Failed ones are included. |
| `export/turns.parquet` | Every offer, message and acceptance, in order. |
| `export/transcripts_public.jsonl` | The same negotiations as readable events. |
| `export/attempts.parquet`, `ledger.parquet` | Every call to a model, with its tokens and cost. |
| `export/manifest.json` | The fixed plan: prompts, settings, models, prices and versions. |
| `export/data_dictionary.md` | The files and every column of `runs.parquet` explained. |
| `worlds.restricted.jsonl` | The true values. "Restricted" means that no negotiator ever saw this file. |
| `summary/*.csv` | Small tables from the program, for two studies. |
| `next-1/agreement-trap-*` | The single final offers: `plan.json` and the tables with the answers. |

`checksums.sha256` covers every other file.

Money is in whole US cents. Costs are in millionths of a dollar. A property is the independent unit, not a negotiation:
the same properties return in many versions, and some studies share their properties.

## Check the paper

With the code from the repository, and without calling a model:

    uv run python paper/replay.py <this folder>
    uv run python paper/calculate.py <this folder> --out numbers.json

The first command replays every negotiation and compares it with the record. The second calculates the numbers in the
paper. The result must equal `paper/numbers.json`.

## Left out

- The raw text of replies that broke the required format. The tables still count them.
- Response times and the providers' request numbers.
- The connection tests, which measured nothing.

## License

CC BY 4.0, as far as the author holds rights in the data. The answers of the models also fall under the terms of their
providers. Several of them forbid using the output to build competing models. Product names belong to their owners. No
provider took part in this work or endorses it.
