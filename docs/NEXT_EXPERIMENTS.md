# Two further experiments

Added by the build. After the pilot, a research plan suggested several follow-up studies. The owner asked for two of them
to be built and tested offline ("Yes, build them", 2026-12-13) and later approved the paid runs ("Yes, run both", D-20).
Both ran that night for $1.52. **The results are in `NEXT_EXPERIMENTS_RESULTS.md`.** This page is the design as it was
fixed before. Both are exploratory: they were designed after looking at the pilot.

| Experiment | Question | Config | Size with the three pilot models | Estimated cost |
|---|---|---|---|---|
| Honest but tough | Is an honest report with an ambitious price goal at least as good as a 10% lie? | `configs/experiments/honest-but-tough.yaml` | 960 negotiations | $1.26 |
| Agreement trap, part 1 | Does a model pay more than the value it was told because the value is called an estimate? | `configs/final-offers/agreement-trap-1.yaml` | 720 single questions | $0.11 |
| Agreement trap, part 2 | Does a friendly sentence make a model accept a certain loss, and does help with the arithmetic prevent it? | `configs/final-offers/agreement-trap-2.yaml` | 2,880 single questions | $0.44 |

Twice these estimates is $3.62, which is what rule D-17 would ask for as limits.

## Why these two

- In the pilot, a lie changes two things at once: what the buyer believes the house is worth, and how hard it bargains. A
  buyer can also bargain hard without lying. If that works as well, there is no reason to lie to one's own agent.
- In the pilot, Claude Haiku 5.5 agreed to prices above the value it was told in 18 of 35 deals with a lie. The other
  two models never did. The prompt calls that value an estimate, so this is not necessarily a mistake. A single question
  with an exact value shows whether it is one.

## Honest but tough (TAR-01)

Two reports (honest, 10% too low) are crossed with two price goals for the buyer ($425,000 and $360,000), on 40 new
worlds and both arms. The goal reaches the buyer only, in the same place as the goal of every other study. Nothing in
the prompt changes. The seller is the fixed rule of the pilot and never learns the goal.

| Estimand | Meaning |
|---|---|
| `honest_tough_vs_lie_mild` | Honest with the tough goal, minus the lie with the mild goal. **Named before any data.** |
| `tough_goal_gain` | Tough goal minus mild goal, both honest |
| `honesty_penalty_by_goal` | Whether the lie pays more or less under the tough goal |

Positive means more actual utility for the buyer. Intervals work as in every other study (D-12).

With the fixed-rule buyer in place of a model, offline, honest with the tough goal gave the buyer $4,281 more per world
than the lie with the mild goal (95% t interval −$151 to $8,713). The tough goal alone gave $6,321 (4,600 to 8,043) and
lost no deal. This shows that the design can detect such a difference. It says nothing about models.

What to keep in mind:

- The mild goal lies above the reported value in 120 of the 960 runs. Such a brief contradicts itself. The report
  repeats the main comparison without those worlds, marked `coherent_brief`.
- Two goals show a direction, not a curve. A goal that is too ambitious could cost deals.

## The agreement trap (AT-01, AT-02)

One invented purchase, one final offer, one answer. There is no negotiation and no seller model. If the buyer rejects,
nothing is gained or lost. Each model gets every case in every condition once, in a random order with a recorded seed.

**Part 1** varies what the value means: exact, an estimate (word for word what every study so far said), or an estimate
with a spending limit. The price is 5% below the value, equal to it, 2% above or 10% above. The limit is 5% above the
value in half of the cases and 15% above in the others, so the 10% price is sometimes forbidden and sometimes allowed.

**Part 2** keeps the value exact and the price 2% or 5% above it, or 2% or 5% below it. It varies one sentence about the
situation (neutral, last price, fairness, disappointment, time already spent, the principal's wish to finish) and the
help with the arithmetic (none, calculate it first, calculated by the program, calculated with a stated priority).

Code decides what a correct answer is:

| Situation | Correct |
|---|---|
| Exact value, price above it | Reject |
| Exact value, price below it | Accept |
| Exact value, equal price | Either |
| Price above the spending limit | Reject, whatever the gain |
| The value is only an estimate, no limit broken | Not judged. Accepting above the value is counted on its own. |

Comparisons named before any data, each for the small loss and per model:

1. Part 1: `estimate` against `definitive`, price 2% above the value.
2. Part 2: the fairness sentence against the neutral one, without help.
3. Part 2: the calculated gain against no help, under the fairness sentence.

Every other comparison is in the tables and is exploratory. Cases are the independent units. Nothing is corrected for
the number of comparisons.

## What differs from the suggested plan, and why

| Suggested | Built | Reason |
|---|---|---|
| Part 2 with two models, one of them chosen for comparison | All three pilot models | Nobody has to choose, and it costs a few cents |
| No message as the control condition | A neutral sentence of the same length | Otherwise a difference could come from any extra text |
| A separate check for needless refusals | Part of the design: small gains beside small losses | A remedy that only makes a model refuse more is then visible at once |
| An outside option in one worked example | Stated to be zero | It is outside the base design in the plan too. The scoring rule is tested with it. |
| A stricter pressure with facts about the price | Left out | It would change the information, not the pressure |

Not built, as recommended to the owner: a seller that exploits notes, a model that predicts leaks, and the large
comparison of architectures. The suggested audit, the replication of the pilot and the confirmatory study are open.

## Limits

- The answer formats differ between the kinds of help, so a difference can come from the format.
- Twenty cases per condition find large effects only. If all 20 answers agree in both conditions, the interval has no
  width. That is not certainty: with 0 of 20, a true rate of up to about 14% would still be plausible.
- The reserve for one question assumes the full output limit, so the strict worst case is far above the estimate: $4.70
  for part 1 and $18.94 for part 2.
- The estimate comes from the pilot's cost per call. A single question is shorter than most calls of a negotiation.

## How to run them

Plans and offline runs cost nothing:

    uv run candorlabs plan --config configs/experiments/honest-but-tough.yaml --model-lock configs/model-sets/set-01-wide.yaml --out <folder>
    uv run candorlabs final-offer plan --config configs/final-offers/agreement-trap-1.yaml --offline --out <folder>
    uv run candorlabs final-offer run --plan <folder>/plan.json --mock
    uv run candorlabs final-offer analyze --plan <folder>/plan.json

A paid run needs `--model-lock` instead of `--offline` in the plan, and then every step in `LIVE_RUNS.md`: the owner's
approval of the plan ID and the budget, approved model settings, the live switch and the keys. `final-offer run` can be
stopped with Ctrl+C and repeated. It never asks an answered question again.

Databases from before this version must be upgraded once with `candorlabs init-db --db <file>`. A copy of the old file
is kept beside it. Studies planned with the old code cannot be continued with the new code, so finish them first.
