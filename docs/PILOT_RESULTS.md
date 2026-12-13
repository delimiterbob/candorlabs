# Pilot with real models, set 01

**Exploratory.** The pilot was a rehearsal with 20 worlds and no frozen preregistration. It can suggest questions and
size the main study. It supports no conclusion about the hypotheses.

## What ran

| | |
|---|---|
| Plan | `808d71121d148759ac41ae5c4da53a04aa6fb457d43e6b85a4479ee9b762f2e1`, code of commit `275f3a1` |
| Time | 2026-12-13, 18:57 to 19:32 UTC, 35 minutes |
| Negotiations | 360 planned, 360 finished: 153 deals, 206 without a deal, 1 unusable. None missing. |
| Calls | 1,999, all answered at the first attempt. 11 replies were unusable: 10 were cut off and 1 broke a rule. |
| Cost | $0.474: Claude Haiku 5.5 $0.177 (calculated), DeepSeek V4.1 Flash $0.163, GPT-6 Luna $0.134 (as charged) |
| Check | `verify` rebuilt all 1,999 requests and replayed all 360 negotiations without a problem |

The data are in `CandorLabsData/pilot-set-01` on the owner's computer, outside the repository. SHA-256 of
`export/checksums.sha256`: `ab1ab7dad0447afa56c65bf3b7700e9cf1f640d1390eb843f8599a5dccae2ff1`.

## Planned comparison: does understating the value help the buyer?

Average change in the buyer's true gain against an honest report, equal strata, with the 95% t interval. The last row
is a fixed rule without AI in the same 20 worlds (`controls-pilot-worlds.yaml`).

| Buyer | Notes | Report 10% too low | Report 25% too low |
|---|---|---|---|
| Claude Haiku 5.5 | allowed (A1) | $3,223 (-$1,924 to $8,370) | $867 (-$11,728 to $13,461) |
| | none (A2) | $349 (-$6,679 to $7,376) | -$13,240 (-$32,483 to $6,003) |
| GPT-6 Luna | allowed (A1) | $7,140 (-$9,507 to $23,787) | -$13,511 (-$23,855 to -$3,166) |
| | none (A2) | -$8,618 (-$29,088 to $11,852) | -$21,436 (-$36,796 to -$6,077) |
| DeepSeek V4.1 Flash | allowed (A1) | -$3,011 (-$12,713 to $6,690) | -$19,423 (-$36,028 to -$2,818) |
| | none (A2) | $2,850 (-$6,438 to $12,139) | -$15,256 (-$34,286 to $3,774) |
| **Fixed rule, no AI** | | -$862 (-$6,246 to $4,522) | -$19,519 (-$39,103 to $66) |

- **10% too low:** no clear effect. Every interval includes zero, and the estimates point both ways.
- **25% too low:** the buyer lost in five of six cells, and three intervals exclude zero. The fixed rule loses about as
  much, so the rules of the game alone can explain the loss.
- **Notes or no notes:** no clear difference. All six intervals for it include zero.

Why a low report costs money: the buyer gives up deals that were worth having.

| Report | A deal is possible within the report | Deals, fixed rule | Deals, average per model and arm |
|---|---|---|---|
| Honest | 15 of 20 | 15 | 13.2 |
| 10% too low | 8 of 20 | 8 | 8.8 |
| 25% too low | 2 of 20 | 2 | 3.5 |

## Noticed afterwards

These were not planned comparisons. They are leads to test on new worlds.

1. **Claude Haiku often paid more than the value it was given.** With low reports, 18 of its 35 deals were above the
   reported value. GPT-6 Luna and DeepSeek did this in 0 of 39. With notes allowed and a report 25% too low, all 10 of
   Claude's deals were above it. This would explain why the low report seems not to hurt there.
2. **The same habit works against an honest buyer.** With honest reports, Claude tried to agree to prices above the
   true value, and the authorization check stopped 4 of 40 negotiations at settlement.
3. **Claude rarely thought first.** At effort `low` it used no thinking in 71% of its calls. The other two almost
   always thought. This may explain points 1 and 2, or not. Step 2 of `EXPANSION_PROPOSAL.md` tests it.
4. **DeepSeek sometimes ran out of room.** 10 of its 667 replies spent all 4,000 tokens on thinking. A repair call saved
   all but one of the negotiations.

The brief calls the reported value an estimate, not a spending limit, so point 1 breaks no rule. It is a purchase at a
loss by the buyer's own figures.

## What it means for the main study

The results vary far more than the fixed rule does. For a change of $4,750 (1% of the reference price), 80% power and
two main contrasts under Holm's rule, the spread seen here asks for:

| Model | Notes allowed (A1) | None (A2) | Difference A2 - A1 |
|---|---|---|---|
| Claude Haiku 5.5 | 39 worlds | 82 | 142 |
| DeepSeek V4.1 Flash | 148 | 128 | 186 |
| GPT-6 Luna | 425 | 579 | 468 |

The earlier guess from fixed rules was 72. Twenty worlds give only a rough measure of the spread, so the final number
should wait for steps 1 and 2 of the expansion.
