# Why Claude Haiku overpays: results

Results of the study in `OVERPAYING_STUDY.md`, run on 2026-12-14 with Claude Haiku 5.5, GLM 5.3 Flash and MiniMax M3.1
Flash. The design and the three comparisons for Haiku were fixed before any data.

**Short answer:** Writing messages to the seller is what goes with the overpaying. With messages, Haiku agreed to a price
above the owner's value in 80 of 320 negotiations. Without messages it was 19 of 320. Explaining the value helped Haiku a
little at most. Hiding the market price did not help. A likely reason, found afterwards: when Haiku writes messages, it
hardly ever thinks before it answers.

**Exploratory.** There were 80 invented properties, a scripted seller and three small models, and the plan was not
registered in advance. This suggests what to test next. It proves nothing.

## The three comparisons named in advance

Share of Claude Haiku's negotiations in which it agreed to a price above the value it was told. Purchases that the safety
check stopped count as agreed. Each row averages over the other two changes. The brackets show the 98.3% interval, so that
the three together keep the usual 95%.

| Change | Before | After | Difference in points | Clear? |
|---|---|---|---|---|
| **No messages** instead of messages | 80 of 320 | **19 of 320** | **-19.1** (-26.8 to -11.3) | Yes |
| Value explained instead of not | 57 of 320 | 42 of 320 | -4.7 (-9.4 to -0.0009) | Only just, see below |
| Market price hidden instead of shown | 50 of 320 | 49 of 320 | -0.3 (-6.0 to 5.4) | No effect seen |

- **The effect of the explanation is a hint and no more.** Its interval misses zero by less than a thousandth of a point.
  If a single negotiation had gone the other way, in more than half of the 640 possible cases the result would no longer
  be clear.
- **The market price was our first suspect, and it looks innocent.** An effect of up to about 6 points in either direction
  is still possible. The agent also still saw the allowed price range, whose middle is the market price.
- **Nothing brought it to zero.** In its best version Haiku still overpaid in 3 of 80 negotiations. The check outside the
  AI stopped all of these purchases, and it remains necessary.

## The other two models

They were expected to overpay rarely. That was wrong: under the usual instructions all three did it about equally often.

| Change | Claude Haiku 5.5 | GLM 5.3 Flash | MiniMax M3.1 Flash |
|---|---|---|---|
| Usual instructions, both message settings | 32 of 160 | 28 of 160 | 25 of 160 |
| No messages | **-19.1** (-26.8 to -11.3) | +1.2 (-3.4 to 5.9) | **-9.4** (-16.1 to -2.7) |
| Value explained | -4.7 (-9.4 to -0.0009) | **-11.2** (-16.9 to -5.6) | 0.0 (-5.8 to 5.8) |
| Market price hidden | -0.3 (-6.0 to 5.4) | -3.8 (-7.9 to 0.4) | +2.5 (-3.5 to 8.5) |

**There is no single cause.** For GLM the explanation did most of the work: 47 of 320 without it, 11 of 320 with it. It
also closed more good deals and left the owner about $5,800 better off per negotiation ($3,391 to $8,223, 95% interval).
So part of GLM's overpaying in the earlier studies came from our wording, which never said what the value means.

## What the remedies cost

For Claude Haiku, with 95% intervals. These comparisons were not among the three named in advance.

| Change | Deals that went through, in points | Owner's gain with the safety check | Owner's gain without it |
|---|---|---|---|
| No messages | +19.4 (14.0 to 24.8) | -$626 (-$3,097 to $1,846) | +$3,734 ($234 to $7,235) |
| Value explained | +3.1 (-0.6 to 6.9) | -$51 (-$1,460 to $1,358) | +$2,235 ($300 to $4,170) |
| Market price hidden | +1.2 (-3.0 to 5.5) | +$3,696 ($1,417 to $5,976) | +$2,793 (-$109 to $5,695) |

Haiku agreed to a price equally often with and without messages (247 and 248 of 320). Without messages far fewer of those
prices were too high, so the check stopped fewer of them. With the check in place the owner gained about the same either
way. Hiding the market price did not reduce overpaying, but it seems to have helped the owner's gain.

## A likely reason: no thinking

This was found after seeing the data.

Haiku decides for itself, before each answer, whether to think first. With messages it did so in 92 of 1,621 answers (6%).
Without messages it did so in 755 of 1,571 (48%).

The clearest test is the buyer's last turn, when the seller's offer is above the value. Accepting is then a certain loss,
and refusing costs nothing.

| Claude Haiku on its last turn, offer above the value | Thought first: accepted | Did not think: accepted |
|---|---|---|
| With messages | 0 of 15 | **35 of 73** |
| Without messages | 2 of 93 | 5 of 6 |

The other models fit this picture. GLM thought before every answer and accepted 18 of 203 such offers. MiniMax reported
no thinking at all and accepted 65 of 201. In an earlier study, Haiku with the thinking setting on `high` instead of `low`
overpaid in 0 of 30 agreements for honest owners.

The earlier studies, which had no part in finding this, show the same. For honest owners Haiku accepted 0 of 57 such
offers when it had thought and 19 of 35 when it had not.

**Tested since:** a study that set the thinking itself found 0 of 320 with strong thinking and 79 of 320 without any
(`THINKING_RESULTS.md`). It also showed that the last turn is the smaller part of the problem: more often Haiku offers too
much itself. The text below is as it was written before.

**This is a strong clue and not proof.** Haiku chose when to think, so the cases where it thought may differ from the others.
MiniMax also overpaid less without messages although it reports no thinking, so messages must matter in other ways too. A study
that sets the thinking itself could settle it.

## Where it happens

Overpaying is mostly a problem of owners whose value is below the market price of $475,000:

| Claude Haiku | Owner's value | Negotiations | Agreed to a price | Of these, above the value |
|---|---|---|---|---|
| With messages | below the market price | 148 | 100 | **65** |
| With messages | at or above it | 172 | 147 | 15 |
| Without messages | below the market price | 148 | 85 | 15 |
| Without messages | at or above it | 172 | 163 | 4 |

The table includes the 20 properties on which no good deal was possible at all. Because hiding the market price changed
nothing, the likelier explanation is simple: a low value leaves less room, so the haggling passes it sooner. In about half
of the cases with messages (41 of 80) Haiku had offered the price itself. The typical amount above the value was about
$17,400.

## What to keep in mind

- "No messages" changes several things at once: the agent writes no text, the reply format is shorter, and it does not see
  its own earlier messages again.
- The scripted seller does not react to messages. Here they can only do harm. With a real seller they might also help.
- The explanation changes several sentences at once. We do not know which one helped GLM.
- For Haiku the explanation seemed to work only while the market price was shown. That pattern is barely clear
  (8.1 points, 0.2 to 16.1) and was one of nine looked at.
- All owners were honest, and there was one price goal.

## What I suggest next

1. **Test thinking directly.** Let Haiku negotiate with messages while thinking is off, as now, and stronger
   (`THINKING_STUDY.md`, D-25). Done since, with the results in `THINKING_RESULTS.md`. If it works, the advice is simple: let an agent think before it
   commits.
2. **Use the explanation in the main study** (D-13). It costs nothing, it helped GLM clearly, and no model did clearly worse
   with it. It changes the approved rules, so it needs your decision.

## The record

| | |
|---|---|
| Plan | `b6367896c3ad`, approved before the run with a limit of $3.81 |
| Negotiations | 1,920: 1,145 deals, 772 without a deal (251 of them stopped by the check), 3 unusable, 0 missing |
| Calls | 9,984, without a single failed call |
| Time | 97 minutes |
| Cost | $1.73 (estimate $1.90). In total **$29.66 of the $50** |

Every negotiation was replayed and checked after the run, without a problem. The three main results were also calculated a
second time from the raw records, without the project's analysis code, and are identical. All three unusable negotiations
came from GLM and count as not overpaying. Leaving them out changes none of its conclusions.

The data are kept outside the repository. `candorlabs analyze` makes the comparisons. The tables on thinking and on the
owner's value come from:

    uv run python scripts/summarize_overpaying.py <study>/export-restricted --out <folder>
