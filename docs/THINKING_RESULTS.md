# Does thinking first stop Claude Haiku from overpaying? Results

Results of the study in `THINKING_STUDY.md`, run on 2026-12-14 with Claude Haiku 5.5. The design and the two main
comparisons were fixed before any data.

**Short answer:** Yes. When Haiku was set to think strongly, it never agreed to a price above the owner's value: **0 of 320**
negotiations. When it was not allowed to think, it did so in **79 of 320**, a quarter. Strong thinking also closed far more good deals: 119 of 120
instead of 52 of 120 with messages, and 119 instead of 70 with numbers only. Without thinking, leaving out the messages did not help. This fits the idea that messages
do part of their harm by making Haiku think less. The study was not built to prove that.

*Reworded on 2026-12-14. The first version said that messages do harm "mainly because" Haiku stops thinking. The numbers are
unchanged.*

**Exploratory.** There were 160 invented properties, one small model and a scripted seller, and the plan was not registered
in advance. It is an experiment, so within this setting the thinking setting is the cause. Other models and real sellers may
differ.

## The two comparisons named in advance

Share of negotiations in which Haiku agreed to a price above the value it was told. Purchases that the safety check stopped
count as agreed. The brackets show the 97.5% interval, so that both together keep the usual 95%.

| Change | Before | After | Difference in points | Clear? |
|---|---|---|---|---|
| **Strong thinking** instead of none, with messages | 38 of 160 | **0 of 160** | **-23.8** (-31.2 to -16.3) | Yes |
| No messages instead of messages, thinking off | 38 of 160 | 41 of 160 | +1.9 (-3.7 to 7.4) | No difference seen |

- **Zero is not a guarantee.** With 160 properties, a true rate of up to about 2% would still fit. The check outside the AI
  remains necessary.
- **"No difference seen" has a range too.** Without thinking, messages could still add up to about 4 points of overpaying.
  The last study found about 19 points on the usual setting. An effect of that size does not fit here.

![Share of negotiations in which Claude Haiku 5.5 agreed to overpay, by thinking setting](figures/thinking.svg)

## All six versions

| Thinking | Messages | Answers with thinking | Agreed above the value | Good deals closed, of 120 possible | Owner's gain, average |
|---|---|---|---|---|---|
| Off | with | 0% | 38 of 160 | 52 | $20,329 |
| Off | without | 0% | 41 of 160 | 70 | $24,515 |
| As now | with | 6% | 34 of 160 | 84 | $25,345 |
| As now | without | 52% | 11 of 160 | 111 | $26,956 |
| **Strong** | with | 99.6% | **0 of 160** | **119** | $26,903 |
| **Strong** | without | 99.9% | **0 of 160** | **119** | $26,118 |

The safety check was on, so no owner lost money. On 40 of the 160 properties no deal could have been good for both sides.

These comparisons were not among the two named in advance (95% intervals):

- **On its usual setting with messages, Haiku behaves as if its thinking were off.** It thought before 6% of its answers and
  overpaid about as often (2.5 points less, -8.7 to 3.7).
- **The finding of the last study came back** with new properties: on the usual setting, leaving out the messages lowered
  overpaying by 14.4 points (8.3 to 20.5). With thinking off that effect was gone. The gap between the two is 16.2 points
  (8.0 to 24.5).
- **Strong thinking also beats the usual setting:** 21.2 points less overpaying with messages (15.1 to 27.4) and 6.9 without
  (2.9 to 10.8).

## Thinking also closes more good deals

An agent could avoid overpaying by never buying. That is not what happened.

| Strong thinking, with messages, compared with | Good deals closed, in points | Owner's gain with the safety check | Owner's gain without it |
|---|---|---|---|
| Thinking off | **+41.9** (36.6 to 47.2) | **+$6,575** ($3,321 to $9,828) | **+$11,421** ($7,841 to $15,000) |
| As now | **+21.9** (16.1 to 27.7) | +$1,558 (-$957 to $4,073) | **+$6,592** ($3,564 to $9,620) |

With the safety check in place, strong thinking did not clearly raise the owner's gain over the usual setting. Without the
check it did. An overpriced agreement is also a lost chance: in 58 of the 79 cases with thinking off, a deal that was good
for both sides had been possible.

**The price of thinking** is small in money: $0.0021 per negotiation instead of $0.0013 on the usual setting. Each answer
took 3.4 seconds on average instead of 1.8.

## A correction to the last study

The last report looked mainly at the buyer's last turn, when it accepts a price that is too high. That is the smaller part.
**Most of the overpaying came from Haiku's own offers**, which the seller then accepted:

| Setting | Agreed above the value | After its own offer | After accepting the seller's |
|---|---|---|---|
| Thinking off | 79 | **57** | 22 |
| As now | 45 | **28** | 17 |
| Strong | 0 | 0 | 0 |

Without thinking, Haiku offered more than the value it had been told in 323 of 1,448 offers (22%). With strong thinking it
was 0 of 1,415. In the last study 52 of Haiku's 99 cases had also begun with its own offer.

**A little thinking may not be enough.** On the usual setting, Haiku's own offers were too high in 22 of 358 cases (6%) even
when it had thought. Here Haiku chose itself when to think, so this is a clue and not a finding.

## What an owner could do

This is the first row of the table in `THINKING_STUDY.md`, written before the data: **let the agent think before it
commits.** For Haiku that means the setting `high` instead of `low`. If that is not possible, let it bargain with numbers
only, but only if it can still think. And keep the check outside the AI in every case.

## What to keep in mind

- One small model. GLM 5.3 Flash thought before every answer in the last study and still overpaid. Thinking is not a cure for
  every model.
- Nobody can force Haiku to think. On "strong" it skipped it in 4 of 1,556 answers.
- "As now" and "strong" also differ in effort, so the comparison between them is less clean than the one between "off" and
  "strong".
- We see that Haiku thought and how much, but not what it thought.
- The scripted seller does not react to messages. Here they can only do harm. With a real seller they might also help.
- All owners were honest, and there was one price goal.

## What I suggest next

1. **Let Haiku think strongly in the main study** (D-26). Otherwise the main study would partly measure an agent that does not
   look at its owner's value. The price is that its results are less comparable with the earlier studies.
2. **Then settle the main study itself** (D-13): its size, its models, and whether the rules explain the value (D-24).

## The record

| | |
|---|---|
| Plan | `10f5a3f6db51`, approved before the run with a limit of $3.74 |
| Negotiations | 960: 555 deals, 405 without a deal (124 of them stopped by the check), 0 unusable, 0 missing |
| Calls | 4,762, without a single failed call |
| Time | 58 minutes |
| Cost | $1.48 (estimate $1.87). In total **$31.14 of the $50**, and $31.62 with the pilot, which had its own limit |

Every negotiation was replayed and checked after the run, without a problem. All comparisons were also calculated a second
time from the raw records, with a program written before any result was seen and without the project's analysis code. The
results are identical. One answer with thinking off ran on until it reached the length limit. The one allowed retry gave a
usable answer.

The plan was made just before its code was committed, so it names the commit before (`c0f20c5`). The program itself is
identified by its hash and is that of commit `6f81745`.

The data are kept outside the repository. `candorlabs analyze` makes the comparisons. Three were only calculated with the
separate program: "as now" against "off" with messages, the gap of 16.2 points, and the averages in dollars per version.
The tables on thinking, on offers and on who named the price come from:

    uv run python scripts/summarize_overpaying.py <study>/export-restricted --out <folder>
