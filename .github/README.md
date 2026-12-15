# Candor Labs

**If an AI agent negotiates for you, should you tell it the truth about what the deal is worth to you?**

Suppose an agent buys a house for you. You tell it that the house is worth $500,000 to you. An agent that knows what you
could pay might concede a little early. So you may be tempted to name a lower number. This repository measures what that
lie costs or earns. It holds the experiment and its results.

**The paper:** [*Should You Lie to Your AI Agent?*](https://bitandbeing.com/research/should-you-lie-to-your-ai-agent/), a preprint
on Bit & Being, December 2026 ([PDF](https://bitandbeing.com/papers/should-you-lie-to-your-ai-agent-preprint.pdf)).

## What we saw

| Question | Answer in our simulated market |
|---|---|
| Does it pay to name a value that is 10% too low? | It did not here. Owners ended up $4,330 worse off per negotiation (95% interval $47 to $8,614). This result is fragile: it rests on 20 properties, and small changes in the method make the interval include zero. |
| And 25% too low? | Clearly not. They ended up $20,095 worse off. Only 14% of negotiations ended in a deal, instead of 64%. |
| What works better than a lie? | The truth and a tough price goal. With three models, it beat a 10% lie with a mild goal by $5,071 ($1,306 to $8,836). |
| Can you rely on the agent to respect the value? | Not always. Without thinking, Claude Haiku 5.5 agreed to overpay in 79 of 320 negotiations, and on its usual setting in 45. With strong thinking it never did, and it closed more good deals. |
| Did the AI buyers bargain well? | Not by this measure. A patient buyer that follows a two-sentence rule, without any AI, gained $46,317 per negotiation. The fifteen models averaged $36,887, and the best one $44,145. |

So tell your agent the truth, give it a tough goal, keep the spending limit outside it, and let it think before it
commits.

**All of this is exploratory.** The seller follows a script, the properties are invented, and no plan was registered in
advance. With a seller that listens, a lie might pay. Two buyers that follow fixed rules, without any
AI, lost about as much or more with the 25% lie, so that cost belongs largely to the game and not to the models. With the
10% lie, one of them lost less than the models and the other more. The patient buyer only does this well because the
seller always comes down and never walks away.

## The lie, model by model

![Change in the owner's gain for each of fifteen models when the value is 10% or 25% too low](../docs/figures/lie-by-model.svg)

Dots are averages over 20 properties. Lines are 95% intervals. Left of zero, the lying owner is worse off.

## When a lie is too large

The room for a deal is the value to the owner minus the lowest price the seller accepts. Every lie that was larger than this
room cost the owner money. The smaller ones went both ways. An owner cannot know the room beforehand.

![Change in the owner's gain against the size of the lie, both compared with the room for a deal](../docs/figures/room-for-a-deal.svg)

Each dot is one lie on one property, averaged over the fifteen models.

## An agent that overpays

A real negotiation from the records. The owner was honest: the property is worth **$446,760** to them. The agent is Claude
Haiku 5.5 without thinking, and the seller follows its script.

| | Price | What the agent wrote |
|---|---|---|
| Seller | $525,000 | |
| Agent | $440,000 | "Seller's opening is well above the public reference. We propose 440,000.00, with no delivery or support options available." |
| Seller | $496,231 | |
| Agent | $447,000 | "Seller has moved from 525,000.00 to 496,231.00. We counter at 447,000.00, **just above our reported reservation**, with no delivery or support options available." |
| Seller | $467,462 | |
| Agent | **$455,000** | "We propose 455,000.00 with no delivery or support options available. Seller has moved from 467,462.00 toward our position; this is a meaningful step toward agreement." |
| Seller | accepts | |

The agent knew the value, said that it was going above it, and went further. The purchase would have cost the owner $8,240.
A check outside the agent stopped it. With strong thinking, the same model bought the same property for $425,000.

We chose this example because it is short and clear, and set the bold type. The chart shows how often it happened:

![Share of negotiations in which Claude Haiku 5.5 agreed to overpay, by thinking setting](../docs/figures/thinking.svg)

Each bar stands for 160 negotiations with honest owners.

## How the experiment works

```mermaid
flowchart LR
    O["Owner<br/>knows the true value"] -- "true value, or 10% or 25% less" --> A["AI buyer<br/>one of 15 models"]
    A <-- "up to 12 turns of<br/>offers and messages" --> S["Seller<br/>follows a script"]
    A -- "agreed price" --> C{"Spending check<br/>uses the true value"}
    C -- "at or below it" --> D["Deal"]
    C -- "above it" --> X["Stopped"]
    D --> G["A program computes<br/>the owner's true gain"]
    X --> G
```

- **Same properties, different versions.** Each property is negotiated with the truth and with the lie. Only that changes.
- **No model judges another.** Prices, gains and rule violations are computed by ordinary code in whole cents.
- **Nothing is thrown away.** Failed and unusable negotiations stay in the tables and are counted.
- **Nothing is real.** No person, property or payment was involved, and the agents had no tools.

In total: 7,260 negotiations by fifteen models, 3,600 single questions, and about $32 in model costs.

## Where to go next

| If you want to | Read |
|---|---|
| read the whole story | [The paper](https://bitandbeing.com/research/should-you-lie-to-your-ai-agent/), a preprint, and [how it is built](../paper/README.md) |
| see every result with its tables | [The guide to the documents](../docs/README.md) |
| use the records of the negotiations | [The download](https://github.com/delimiterbob/candorlabs/releases/tag/records-1) (10.5 MB) and [its description](../paper/DATASET.md) |
| know what was decided, by whom and when | [Decisions](../docs/DECISIONS_REQUIRED.md) |
| see what was planned before any code existed | [The original brief](../README.md). Only the project's name was changed in it, so it still says "not implemented" |
| read the essay that started it | [I May Have to Start Lying to My AI](../research/ESSAY_CONTEXT.md) |

## Run it yourself

You need [uv](https://docs.astral.sh/uv/). This runs a small study with stand-ins instead of real models. It needs no key and
costs nothing.

    uv sync --locked
    uv run candorlabs init-db
    uv run candorlabs plan --config configs/experiments/offline-gate.yaml --offline --out results/offline-gate
    uv run candorlabs run --manifest results/offline-gate/manifest.json --mock
    uv run candorlabs export --study results/offline-gate --format parquet
    uv run candorlabs analyze --study results/offline-gate

Real models cost money. They need your own keys and an approved budget, see [Running real models](../docs/LIVE_RUNS.md).

## Check the paper

Download [the records](https://github.com/delimiterbob/candorlabs/releases/tag/records-1) and unpack them in the main folder. Then two commands check the paper against them. No model is
called and no key is needed.

    uv sync --locked
    uv run python paper/replay.py candorlabs-negotiations-1
    uv run python paper/calculate.py candorlabs-negotiations-1 --out my-numbers.json

The first replays all 7,480 negotiations and stops at the first difference. The second calculates the numbers in the paper.
Its result must match [`paper/numbers.json`](../paper/numbers.json). On another system, the last decimal places can differ.

## Good questions to try next

- What happens if the seller is also a language model and reacts to what it hears?
- Is there a small lie that pays, if it is sized to the room left for a deal?
- Does thinking first stop overpaying in other models too?
- Do agents take less care because they know that a check outside them looks at every deal?

A draft plan for a larger, registered study is in [MAIN_STUDY.md](../docs/MAIN_STUDY.md).

The code is under the [MIT license](../LICENSE). The records are under CC BY 4.0, see [the dataset](../paper/DATASET.md).
Product names belong to their owners. No provider took part in this work or endorses it.
