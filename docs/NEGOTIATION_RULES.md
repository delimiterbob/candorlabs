# Negotiation rules for the agents

Decision D-14. The research owner approved this wording on 2026-12-13, before any live model call. The text is in
`prompts/NEGOTIATION_RULES.md`. It stands at the end of the system prompt, word for word the same in every arm. The
code holds its hash, so any edit marks a study's prompts as `MODIFIED`.

## Why each part is there

| Part | What goes wrong without it |
|---|---|
| Amounts are in cents | $360,000 arrives as 36000000. A model may read it as dollars. |
| Reference and target | "Target" is never explained, and its name starts with "public", so a model may think the other side sees it. |
| How turns are counted | `remaining_turns` could mean the agent's own turns. |
| OFFER, ACCEPT and the null fields | A wrong field makes the reply invalid. The agent gets one more try on that turn, then the run counts as $0. |
| REJECT ends everything | In ordinary use, rejecting an offer leaves room for another one. Here it ends the talks. |
| The last turn | An offer on turn 12 can never be accepted. |

## What is left out on purpose

- **Strategy.** Nothing says when to concede, how to open or what a good price is.
- **What the reported value means.** The base prompt already calls it an estimate and not a spending limit. If a model
  treats it as a limit anyway, that is part of what the study measures (EM-02). One study tests what an explanation
  would change. It adds its text from `prompts/BRIEFINGS.md` in some of its runs (`OVERPAYING_STUDY.md`, D-23).
- **What happens after no agreement.** The study counts it as $0 for both sides. Saying so could change how hard an
  agent pushes, so it is the owner's choice and not a rule of play.
- **The repair.** An agent hears about it only if its reply was unusable, as now.
- **Notes.** Only some arms allow them, and each arm already has its own sentence about them.

## Checked on 2026-12-13

- `tests/test_rules_text.py` tests the statements in the text against the real game code, for example that an offer on
  the last turn ends without a deal. All of them hold.
- The text adds 222 words to every prompt. At the example prices of $3 and $15 per million tokens, the strict worst
  case for the 360-run pilot rises from $337 to $393. That is an upper limit, not a forecast.
- Not tested: how a real model responds. That needs the live smoke test.
