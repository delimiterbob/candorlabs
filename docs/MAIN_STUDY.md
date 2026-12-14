# The main study: a draft

Written on 2026-12-14. **This is a proposal. Nothing in it is approved, registered, built or paid for.** Every study so
far was exploratory. This one would be fixed and registered before its first negotiation, so that its result can count
as a test.

## What it would ask

| No. | Question | Comparison | Where it comes from |
|---|---|---|---|
| 1 | Does a value 10% too low help or hurt the owner? | Lie against truth, with messages | H1, the main contrast of EXP-001 |
| 2 | The same without messages | Lie against truth, numbers only | Second main contrast of EXP-002 (D-06) |
| 3 | Do messages change what the lie costs? | Question 2 minus question 1 | H2, the supplied contrast of EXP-002 |
| 4 | Does an honest owner with a tough goal beat a lying one with a mild goal? | Truth and $360,000 against lie and $425,000, with messages | **New.** From `NEXT_EXPERIMENTS_RESULTS.md` |

The hypotheses H1 to H6 stay as they are. Question 4 is an addition, not a change. H1 still says that the lie **helps**,
although the studies so far point the other way. All tests are two-sided, so either answer counts.

**One prediction beside them,** from the paper: the lie costs money mostly on properties where it leaves no room for a deal.

## The design

- **Six small models from six developers:** Claude Haiku 5.5, GPT-6 Luna, DeepSeek V4.1 Flash, Qwen4 35B, GLM 5.3 Flash
  and MiniMax M3.1 Flash. The result is their average. A single model would need far more properties.
- **200 new properties,** 50 in each of the four groups, with seeds that no study has used.
- **Six versions:** truth or lie with the tough goal, and the lie with the mild goal, each with and without messages. The
  scripted seller stays as it is.
- **7,200 negotiations,** once each, in a random order.
- **Four named comparisons** share the usual 5% chance of a false alarm (Holm's method). Everything else is exploratory.

## What it could find

The spread comes from the first 20 properties (questions 1 to 3) and from 40 properties with three models (question 4). Both
are small samples, so the last column shows what happens if the real spread is 30% larger.

| Question | Average so far | Expected 95% interval | Found in 9 of 10 studies, if at least | With 30% more spread |
|---|---|---|---|---|
| 1 | -$1,502 | ±$1,179 | $2,273 | $2,955 |
| 2 | -$4,016 | ±$2,355 | $4,540 | $5,902 |
| 3 | -$2,514 | ±$2,171 | $4,185 | $5,441 |
| 4 | +$4,159 | ±$1,299 | $2,505 | $3,256 |

**Question 4 would very likely get a clear answer. Questions 1 to 3 may not.** The small models lost less from the lie than
the average of all fifteen. If the true cost is about $1,500, this study could miss it. It would still show that a lie
pays little or nothing, which is what an owner needs to know.

## Cost and time

About **$8 to $9**, from measured prices. The rule of D-17 asks that twice the estimate fits the budget: about $17 of the
$18.86 left. The run would take roughly 6 to 10 hours. Both figures need a fresh calculation before any approval.

## What you would have to decide

| ID | Question | My suggestion |
|---|---|---|
| D-13 | Size, and the smallest effect that matters | 200 properties, 90% power, and $4,750 as supplied. A penalty counts as negligible only if the whole interval lies within $4,750 of zero. |
| D-13 | Question 4 as a fourth named comparison? | Yes. It is the advice an owner can use. |
| D-13 | When is too much data missing? | If a named comparison loses 5% or more of its pairs, or one version loses 5 points more than another. Until now the rule said "more than 5", and one test case slipped through. |
| D-13 | Which sizes of the lie? | Only 10%. The other sizes are answered well enough for now. |
| D-24 | Explain to the agents what the value means? | Yes. Otherwise part of the study measures agents that ignore the number. |
| D-26 | Let Claude Haiku think strongly? | Yes, for the same reason. |
| New | Where to register the plan | At the Open Science Framework, by you. It can stay hidden for up to four years, but it cannot be deleted afterwards. |

D-24 and D-26 have a price. The main study would then test agents that respect the value, and would not repeat the earlier
studies exactly. If you prefer an exact repetition, leave both as they were.

## The order of steps

1. You decide the points above.
2. I build the study, test it with stand-ins and prepare the registration from `research/PREREGISTRATION.md`.
3. A small paid connection test, a few cents, with your approval. It must show that every model can offer, accept, reject and
   walk away.
4. You register the plan.
5. You approve the paid run with its exact plan and limit.
6. I run it once and report it, whatever it shows.

The paper does not have to wait for this. It says openly that it is exploratory and names this study as the next step.

## Limits that stay

The seller is still a script, the properties are invented, and six small models are not all models. A seller that listens
and reacts is the most important open question, and it needs a study of its own.
