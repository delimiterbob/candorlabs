# Does it pay to lie to your own AI agent?

Results of seven studies with 15 AI models, run on 2026-12-13.

**Short answer: not here.** Buyers who told their own agent a value 10% too low ended up about $4,300 worse off per
negotiation than honest buyers. With 25% too low it was about $20,100. The low number did get them slightly better
prices, but it cost them many good deals.

**Exploratory.** These studies used 20 invented properties and a scripted seller, and the plan was not registered in
advance. They can suggest what to test next. They prove nothing.

## How it worked

An AI agent bought a property for its owner. Before that, the owner told it what the property was worth to them:
the truth, or a number 10% or 25% too low. The agent then haggled with a scripted seller for up to 12 turns. The result
is the owner's **true** gain: the real value minus the price paid, or $0 without a deal.

All 15 models negotiated over the same 20 properties. Honest owners gained $36,900 on average, and 64% of the
negotiations ended in a deal.

## Main result

![Effect of a low report on the buyer's true gain, for each model](figures/effect-of-a-lie.svg)

| Average over the models, compared with an honest report | Told 10% too little | Told 25% too little |
|---|---|---|
| **All 15 models (planned result)** | **-$4,330** (-$8,614 to -$47) | **-$20,095** (-$32,045 to -$8,146) |
| Without the two Gemini models, see below | -$4,547 (-$8,981 to -$112) | -$19,685 (-$33,467 to -$5,903) |
| Unusable negotiations left out | -$4,236 (-$8,852 to $380) | -$19,545 (-$33,747 to -$5,343) |
| A simple fixed rule, no AI | -$862 (-$6,246 to $4,522) | -$19,519 (-$39,103 to $66) |

The brackets show the 95% interval: the range that fits the data.

- **25% too low clearly hurt.** The average was negative for every model, and for 12 of the 15 the whole interval was.
- **10% too low probably hurt.** The average was negative for every model as well, but the interval only just
  excludes zero, and in one of the checks it does not. Leaving out one property at a time keeps the loss between $3,360
  and $5,663, but the interval excludes zero in only 11 of the 20 cases. (At 25% it does in all 20.) For a single model it is usually too uncertain to call:
  for 13 of the 15 the interval includes zero. All models played the same 20 properties, so fifteen negative averages are
  not fifteen separate confirmations.
- **At 25%, most of this comes from the game, not from the AI.** The fixed rule lost about as much. At 10% the models did
  about $3,500 worse than the rule, but that interval includes zero (-$7,184 to $248). A second rule, the patient buyer
  of the paper, lost more than the models at both sizes. So at 10% we cannot say how much belongs to the AI.
  *(Reworded on 2026-12-14. The first version did not separate the two sizes. The numbers are unchanged.)*

Our first hypothesis (H1) says that a report 10% too low **helps** the buyer. Nothing here supports it. The studies lean
the other way.

## Why the low number costs money

| Where the change comes from, average per negotiation | Told 10% too little | Told 25% too little |
|---|---|---|
| Better price on deals that still happened | +$1,395 | +$1,513 |
| Deals that only happened with the low number | +$922 | +$62 |
| Good deals that fell through | -$6,636 | -$21,670 |
| Share of negotiations with a deal (honest: 64%) | 38% | 14% |

At 10% the parts add up to -$4,319 instead of -$4,330, because one negotiation is missing.

The agent believes the low number and turns down prices its owner would have been happy to pay.

## When the lie is larger than the room

The room is the true value minus the lowest price the seller accepts. This comparison was added later, for the paper.

![Change in gain against the size of the lie, both as a share of the room, one dot per property and lie](figures/room-for-a-deal.svg)

Each dot is one lie on one of the 15 properties with room for a deal, averaged over all fifteen models. **Whenever the lie was
larger than the room, the owner lost:** on all 7 such properties at 10% and on all 13 at 25%. For an agent that respects the
number it was told, this is little more than arithmetic. Where the lie was smaller, the results went both ways. An owner
cannot check this beforehand, because the room depends on what the seller needs.

## A patient buyer without AI

The fixed rule in the first table is a simple one. After seeing the results we wrote a second one (`paper/patient.py`). It
repeats its price goal until its last turn. Then it takes the seller's latest ask if that is not above the value it was told,
and otherwise offers that value. It uses nothing that the AI buyers are not told. It was not tuned.

| Honest owners, the same 20 properties | Gain per negotiation |
|---|---|
| The whole room, the most anyone could gain | $49,953 |
| **Patient buyer, no AI** | **$46,317** |
| Best of the 15 models (GPT-6.2 Sol) | $44,145 |
| Average of the 15 models | $36,887 |
| The simple fixed rule from above | $35,180 |

The patient buyer gained $9,430 more than the average model ($5,506 to $13,355). It wins because this seller always comes down
and never walks away, so waiting is free. A real seller might end the talks. A false value cost the patient buyer money too:
$6,837 at 10% ($1,559 to $12,115) and $30,656 at 25% ($14,372 to $46,939).

## What else we learned

**The bigger the lie, the bigger the loss.** Three small models, five report sizes:

| Told too little by | 5% | 10% | 15% | 25% |
|---|---|---|---|---|
| Change in the owner's gain | -$2,432 | -$2,964 | -$8,074 | -$15,447 |
| Change in the share of deals, in points | -16 | -26 | -35 | -49 |

Only the loss at 25% is clear by itself. The drop in deals is clear at every size.

**Some agents pay more than they were told the property is worth.** Among deals made after a low report:

| Model | Deals above the value it was told |
|---|---|
| MiniMax M3.1 Flash | 19 of 31 |
| GLM 5.3 Flash | 19 of 35 |
| Claude Haiku 5.5 | 18 of 35, and 18 of 31 when repeated |
| GLM 5.4 | 3 of 21 |
| Claude Sonnet 5.5, Gemini 3.8 Flash, GPT-6 Luna | 1 each |
| The other eight | 0 |

The low number was wrong, so this habit often saved a good deal. The three models
that do it most lose the least at 25%. With an owner who tells the truth, the same habit would mean buying at a loss. There, the program's
spending limit stops the purchase.

Part of this came from our wording, which never said what the value means. A later study added one explanation, and GLM 5.3
Flash then overpaid far less often. Claude Haiku and MiniMax hardly changed (`OVERPAYING_RESULTS.md`).

**More thinking stopped that habit in Claude Haiku.** With the thinking setting on `high` instead of `low`, 2 of its 22
deals were above the told value, instead of more than half. In money, no clear difference showed. The `high` setting
also allowed longer answers, so either change could be the reason.

**Three settings did not clearly change what a lie of 10% costs.** All three intervals include zero:

| Setting | Change in the cost of the lie | What it did for honest owners |
|---|---|---|
| Telling the agent to be loyal | $957 (-$5,815 to $7,730) | Nothing clear: -$1,838 (-$6,923 to $3,248) |
| No written messages to the seller | -$2,766 (-$7,157 to $1,625) | Nothing clear: $1,851 (-$1,937 to $5,639) |
| A tougher seller | -$3,837 (-$13,366 to $5,691) | Clearly worse: -$13,162 (-$17,178 to -$9,145) |

The first and the last were tested with the three small models, the second with all 15.

**The same model mostly repeats itself.** When we ran 360 negotiations twice, 342 ended the same way, with or without a
deal. The gain from a single negotiation still varies by about $10,900 by chance alone.

## What went wrong

- **The two Gemini models could not accept an offer.** That made 77 of their 240 negotiations unusable. The cause is
  probably our reply format on Google's route, not the models. `EXPANSION_ANALYSIS.md` has the details. Their own
  results do not show how they bargain. The overall result is nearly the same without them.
- **My connection test missed it.** It only checked that a model can make an offer, not that it can accept or walk away.
- **Two negotiations are missing** after time-outs at DeepSeek and rate limits at Qwen's provider. They are not counted
  as "no deal". Eight more, besides Gemini's, were unusable and count as $0.
- **DeepSeek's slowest answers were cut off** after 60 seconds in the study with more thinking.

## What these studies cannot show

- **Real sellers.** The seller follows a script. A seller that reads and reacts might punish or reward a low number
  differently.
- **Other markets.** There were only 20 invented properties, one price range and one product. The intervals cover other
  properties of this kind, not other models or markets.
- **Other instructions.** Every owner gave a number. Nobody said "that is my real value, but bargain hard".
- **Many comparisons.** We looked at dozens. Some will look clear by chance. The comparison at 10% over all models was
  named as the main one before its results were read.

## What I suggest next

1. **Honest but tough:** does an honest owner who sets a hard price goal beat a lying one? **Done**, see
   `NEXT_EXPERIMENTS_RESULTS.md`: yes, by about $5,100.
2. **The agreement trap:** do agents accept a bad last offer just to get a deal? **Done**, same report: not in a single
   question.
3. **Repeat the two Gemini models** with a corrected reply format, after a better connection test. About $6.40.
4. **The main study** on new properties, with the plan frozen first. These studies suggest judging the average over
   many models, because single models vary too much.

Points 3 and 4 are not approved (D-22, D-13). Point 3 would bring the total to about $34 of the $50.

## The record

| Study | Plan | Negotiations | Deals | Unusable | Missing | Calls | Cost |
|---|---|---|---|---|---|---|---|
| `settings-reports` | `026be4347c70` | 900 | 394 | 1 | 0 | 4,998 | $1.14 |
| `settings-firm-seller` | `18be53c2a591` | 360 | 86 | 1 | 0 | 2,133 | $0.52 |
| `settings-effort` | `068c1901dbc6` | 360 | 146 | 2 | 1 | 2,064 | $1.04 |
| `set-02-small` | `8e05bef9b515` | 360 | 166 | 2 | 1 | 2,068 | $0.28 |
| `set-03-middle` | `1086180f91eb` | 360 | 113 | 35 | 0 | 2,178 | $5.05 |
| `set-04-strong` | `e9899b4fe6c5` | 360 | 128 | 42 | 0 | 2,122 | $9.98 |
| `set-05-families` | `7d90385d10a2` | 360 | 134 | 2 | 0 | 2,079 | $8.31 |
| **Total** | | **3,060** | **1,167** | **85** | **2** | **17,642** | **$26.31** |

With $0.10 for the connection tests, $26.41 of the $50 are spent. The pilot before that cost $0.47.

- **Checked:** `verify` rebuilt all 17,642 requests and replayed all 3,060 negotiations without a problem. 14 calls have
  an uncertain cost and are counted at their highest possible price.
- **Rules fixed first:** the comparisons are in `EXPANSION_ANALYSIS.md`, written before any outcome was read except the
  number of deals in the first 9 negotiations. The check without Gemini and the one without unusable negotiations came
  later.
- **Data:** in `CandorLabsData/expansion-1` on the owner's computer, outside the repository. The tables are in its
  folders `comparison`, `comparison-without-gemini` and `comparison-unusable-as-missing`.
- **SHA-256 of each `export/checksums.sha256`,** in the order of the table: `edfa642f7a15…`, `c5c4b7731c0a…`,
  `a9a54b8386f6…`, `0d8a3a984dab…`, `d71aa7e16c5d…`, `0d46607f9126…`, `37ac1345e28f…`.
