# Candor Labs

A research instrument that measures whether telling an AI negotiator your true preferences costs you money.

A buyer's AI agent haggles over an invented property with a scripted seller. Its owner has told it the true value, or a
number that is too low. A program computes what the owner really gains. No model judges another, and no real person,
property or payment is involved.

**What we saw so far.** In 7,260 negotiations by fifteen models, lying to one's own agent did not pay. Owners who told the
truth and set a tough goal did better than owners who lied. Three small models also agreed to prices above the value that
they knew. All of this is **exploratory**: the seller follows a script, and no plan was registered in advance.

| Read | For |
|---|---|
| [The paper](../paper/README.md) | The draft of the preprint, its numbers and how to recalculate them |
| [The dataset](../paper/DATASET.md) | What the records of the negotiations contain |
| [Build status](../docs/BUILD_STATUS.md) | What works, actual test results, how to run it |
| [Results](../docs/EXPANSION_RESULTS.md) | The main comparison. Further reports: [pilot](../docs/PILOT_RESULTS.md), [two more experiments](../docs/NEXT_EXPERIMENTS_RESULTS.md), [overpaying](../docs/OVERPAYING_RESULTS.md), [thinking](../docs/THINKING_RESULTS.md) |
| [Decisions](../docs/DECISIONS_REQUIRED.md) | What the research owner has decided, and what is still open |
| [Specification](../README.md) | The supplied specification. Only the project's name was changed in it, so it still says "not implemented". |

## Try it without a key

    uv sync --locked
    uv run pytest

Nothing here calls a model unless you plan a live study, approve its budget and supply your own keys. See
[Live runs](../docs/LIVE_RUNS.md).

The code is under the [MIT license](../LICENSE).
