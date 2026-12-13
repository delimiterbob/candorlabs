# Running real models

This page says what has to be true before a command can cost money, and which command does what. The reasons are in
ADR-33 to ADR-36. The connection test and the pilot for set 01 ran on 2026-12-13 (`PILOT_RESULTS.md`).

## The order

1. **Connection test.** 12 single calls that show how each model really answers. Own plan, own budget, own approval.
2. **Final model settings.** The names and dated versions seen in the test go into the model set. The owner checks the
   file and approves it. Its hashes go into `configs/approved-locks.yaml`.
3. **Pilot.** 360 negotiations, with a frozen plan and a second approval.

## What a paid command checks

Every item can stop it alone. None has a default that lets a call through.

| Check | Study | Connection test |
|---|---|---|
| `--live` is given | yes | yes |
| `--approve-hash` is the full ID of this exact plan | yes | yes |
| `--max-cost-usd` stays within the frozen cap. It covers the strict worst case, or twice the estimate if every model of a study was measured (D-17) | yes | yes |
| The exact model settings are listed in `configs/approved-locks.yaml` | yes | no, it exists to complete them |
| Prices were read in the last 14 days | at the first start | yes |
| `CANDORLABS_LIVE_ENABLED` is exactly `true` | yes | yes |
| A key is set for every provider the plan uses | yes | yes |
| OpenRouter's public price list still matches | at every start | yes |
| The results are stored outside a synced folder such as OneDrive | yes | yes |

The study database also keeps the approval. Without it the budget for real models is zero, so no request can be sent
even if a check above were skipped.

Anthropic publishes no price list that a program can read. Its prices are covered by the 14-day limit only, and are
not checked again when a study is resumed.

## Keys

The program reads `ANTHROPIC_API_KEY` and `OPENROUTER_API_KEY` from the environment and nowhere else. If a key is kept
under another name, give the program that name instead of copying the key:

    $env:CANDORLABS_ANTHROPIC_KEY_NAME = "NAME_OF_THE_VARIABLE"

`CANDORLABS_OPENROUTER_KEY_NAME` does the same for OpenRouter. Keys are never stored, printed or sent anywhere but to their own provider. Separate keys with a low spending limit at
the provider are the best protection against a fault in this program.

## Commands

    # Free: look up a model, and plan. Planning calls nothing.
    uv run candorlabs models discover --model openai/gpt-6-luna --endpoint openai
    uv run candorlabs models plan-probe --config configs/experiments/pilot.yaml --model-lock configs/model-sets/set-01-small.yaml --out <folder>
    uv run candorlabs plan --config configs/experiments/pilot.yaml --model-lock configs/model-sets/set-01-small.yaml --out <folder>

    # Costs money. Each needs the owner's approval of that exact plan.
    uv run candorlabs models probe --probe <folder>/probe.json --live --approve-hash <ID> --max-cost-usd 1.00
    uv run candorlabs run --manifest <folder>/manifest.json --live --approve-hash <ID> --max-cost-usd 50.00
    uv run candorlabs resume --manifest <folder>/manifest.json --live --approve-hash <ID> --max-cost-usd 50.00

Any change to the code changes the ID of a plan, so an approval never carries over to other code.

## Another combination of models

Copy a file in `configs/model-sets`, give it a new `id`, and change the models. No code changes. The worlds and
treatments come from the study template, so every combination negotiates over the same 20 worlds. Each combination
needs its own connection test, plan, budget and approval. Comparisons between combinations are exploratory.
