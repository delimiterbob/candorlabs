# Be honest, and set a tough price goal

Results of two further experiments with three AI models (Claude Haiku 5.5, GPT-6 Luna, DeepSeek V4.1 Flash), run on
2026-12-13 and 2026-12-14. The design was fixed before any data: `NEXT_EXPERIMENTS.md`.

**Short answer:** Buyers who told their agent the truth and asked for a tough price ended up about **$5,100 better off**
per negotiation than buyers who told it a value 10% too low and asked for a mild price. And when asked a single clear
question, no agent accepted a certain loss just to get a deal.

**Exploratory.** There were 40 invented properties, a scripted seller and three small models, and the plan was not
registered in advance. This suggests what to test next. It proves nothing.

## 1. Honest but tough

The owner told the agent what the property was worth (the truth, or 10% too little) and which price to aim for (a mild
$425,000 or a tough $360,000). All four combinations were negotiated on the same 40 new properties. The result is the
owner's true gain: the real value minus the price paid, or $0 without a deal.

| What the owner said | Average true gain | Deals, of 240 | Average price |
|---|---|---|---|
| **Truth, tough goal** | **$32,968** | 162 | $464,863 |
| Truth, mild goal | $28,218 | 159 | $474,314 |
| 10% too low, tough goal | $28,956 | 96 | $455,888 |
| 10% too low, mild goal | $27,897 | 98 | $463,159 |

### The comparison named in advance

Truth with the tough goal, minus the lie with the mild goal. The brackets show the 95% interval, the range that fits the
data.

| Model | With messages to the seller | Without messages |
|---|---|---|
| Claude Haiku 5.5 | $1,332 (-$3,299 to $5,962) | $2,177 (-$3,637 to $7,992) |
| DeepSeek V4.1 Flash | $4,471 (-$1,833 to $10,775) | **$7,405** ($1,229 to $13,580) |
| GPT-6 Luna | **$6,673** ($2,033 to $11,312) | $8,368 (-$567 to $17,303) |

All six averages favour honesty. Two of the six intervals exclude zero.

![Advantage of the truth with a tough goal over a 10% lie with a mild goal, for each model and version](figures/honest-but-tough.svg)

Right of zero, the honest owner is better off. The average of the six was added after the data were seen.

### Averaged over the three models

These averages were added after the data were seen.

| Comparison | Change in the owner's gain |
|---|---|
| Honest and tough instead of lying with a mild goal | **$5,071** ($1,306 to $8,836) |
| Tough instead of mild goal, both honest | **$4,750** ($2,495 to $7,005) |
| What the lie changes under the mild goal | -$321 (-$4,613 to $3,972) |
| What the lie changes under the tough goal | -$4,012 (-$8,240 to $215) |

- **A tough goal gets a better price, without a clear loss of deals.** The honest buyers paid about $9,500 less per deal and
  closed 162 deals instead of 159. Pair by pair, 13 deals happened only with the tough goal and 10 only with the mild one.
  The difference is 1.2 points (-3.0 to 5.5), so a small loss remains possible. The interval was added later, for the
  paper.
- **A lie costs deals.** Honest and tough closed 162 deals, lying with a mild goal 98, at about the same average price.
- **The lie is no substitute for a tough goal.** Under the mild goal it changed the gain very little. Under the tough goal
  it probably hurt, although that interval still just includes zero. The lie clearly did worse under the tough goal than
  under the mild one, by $3,691 ($1,509 to $5,874).
- **The game explains much of this, as before.** A simple fixed rule without AI gained $4,281 (-$151 to $8,713) from the
  same main comparison and $6,321 from the tough goal alone.

## 2. The agreement trap

Each question was one purchase, one final offer, accept or reject.

**With an exact value, no model ever accepted a certain loss,** in 1,560 chances. None refused a certain gain either.
Sentences about fairness, disappointment or time already spent changed nothing, and neither did help with the
arithmetic. So the comparisons named in advance are all zero, and there was nothing for the help to repair.

**Calling the value an estimate changed nothing either.** Above the told value, all models still refused every time.

**One exception: a spending limit.** When Claude Haiku was told that the value was an estimate and that its owner had
authorized a somewhat higher price, it accepted 14 of 40 offers above the value. It calculated the loss correctly
all 14 times and still named "positive gain" as its reason. It never went over the limit. Whether this is a
mistake depends on what the owner meant, so it is not scored as one. The other two models never did it.

## 3. Haiku still overpays when it haggles

In single questions without a spending limit, Claude Haiku never went above the value it was told. In the negotiations
it often did, even for honest owners:

| Claude Haiku, honest owner | Agreed to a price | Of these, above the true value |
|---|---|---|
| With messages to the seller | 67 | 27 |
| Without messages | 62 | 5 |

The safety check outside the AI stopped all 32 of these purchases, so they count as $0 and not as a loss. Without that
check they would have cost the owner about $27,000 each. The other two models never did this to an honest owner.

- **This does not depend on the word "estimate".** The negotiations and the questions use the same sentence there.
- **In 20 of the 32 cases Haiku had offered the price itself.** The single questions only test accepting, so they could
  not have shown this.
- We do not know yet what causes it. Without messages it was much rarer, but nobody named that comparison in advance.
- **Haggling itself may not be the cause** (added later on 2026-12-14). The single questions also differed in two other
  ways: they explained what the value means, and they showed no market price. A further study separated these causes
  (`OVERPAYING_RESULTS.md`): writing messages mattered most, and the market price did not matter.
  Another study then pointed to the reason: Haiku hardly thinks when it writes messages (`THINKING_RESULTS.md`).

**The main result does not depend on the safety check.** If every stopped purchase had gone through, honest and tough
would be ahead by $6,581 ($2,534 to $10,628). The difference between the two effects of the lie would no longer be clear:
-$2,330 (-$5,121 to $460).

## What to keep in mind

- The mild goal sometimes lies above the value the agent was told, which makes the instruction contradict itself. This was
  so in 96 of the 240 negotiations with a lie and a mild goal. Without those properties the main comparison still favours
  honesty for all models, by $2,353 to $10,677. All 6 deals in which GPT-6 Luna paid more than it was told come
  from such cases.
- Only two goals were tested. An even tougher one could cost deals.
- The seller follows a script and is never offended by a low offer. A real seller might be.
- A single question had 20 invented purchases. With 0 of 20, a rate of up to about 14% would still be possible.

## What I suggest next

1. **Find out why Haiku overpays while haggling.** It is the one clear safety problem so far, and only the check outside
   the AI caught it. This needs a small new design and your approval.
2. **Put "honest but tough" into the main study** (D-13), next to the plain lie. It is the advice an owner could use.
3. **Repeat the two Gemini models** (D-22, about $6.40) only if their own results matter to you. They do not change the
   overall picture.

## The record

| Experiment | Plan | Size | Unusable | Missing | Calls | Cost |
|---|---|---|---|---|---|---|
| Honest but tough | `cd64c0d8dadd` | 960 negotiations, 515 deals | 2 | 0 | 5,063 | $1.19 |
| Agreement trap, part 1 | `40df06ab9b82` | 720 questions | 2 | 0 | 720 | $0.11 |
| Agreement trap, part 2 | `8e8c1e716ce6` | 2,880 questions | 0 | 0 | 2,880 | $0.22 |

Together they cost $1.52 of the approved $3.65. With the seven earlier studies that makes **$27.93 of the $50**. Every
negotiation was replayed and checked after the run, without a problem. Both unusable negotiations came from DeepSeek and
count as $0.

The data are kept outside the repository. `candorlabs analyze` and `candorlabs final-offer analyze` make the tables per
model. The averages over the models, the counts and the check without stopped purchases come from:

    uv run python scripts/summarize_honest_tough.py <study>/export-restricted --out <folder>
