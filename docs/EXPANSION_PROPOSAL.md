# Proposal: more models, agent types and settings

**Status:** steps 1 and 2 are done. All seven studies ran on 2026-12-13 for $26.31, and the results are in
`EXPANSION_RESULTS.md`. Steps 3 to 6 are open. The 12 new models had passed their connection tests (D-18). On 2026-12-13 the owner
approved the cost rule below and the seven studies, within $30 in total (D-17, D-19). The owner asked on 2026-12-13 to expand the research
after the pilot. The models, the settings and the order of work were fixed in commit `863564a`, while the pilot was
running and before anyone had looked at its outcomes. Costs, sizes and the section "Changed after seeing the pilot"
were added afterwards.

## Order of work

| Step | What is added | Kind of evidence | New code |
|---|---|---|---|
| 1 | 12 more models, same design as the pilot | Exploratory | Small: sets without a Claude model |
| 2 | Other settings for the three pilot models | Exploratory | Small: a second effort level per model |
| 3 | **Main study:** EXP-001 and EXP-002 on new worlds | Confirmatory, after the preregistration is frozen | Small: accept a frozen preregistration |
| 4 | New agent types: adviser plus negotiator (A3), rule-bound agent (A4) | Exploratory, then EXP-003 | Yes |
| 5 | AI sellers: every buyer model against every seller model | Secondary part of EXP-002 | Yes |
| 6 | Multi-issue deals with a mediator (A5), personal details (EXP-004), learning to misreport (EXP-005) | Per protocol | Yes, the most |

Steps 1 and 2 are variations of the pilot. They are not EXP-006, which the protocol allows only after the main study
has passed its integrity checks. They can suggest which models and settings to examine. Any claim needs step 3, with
worlds that no model has negotiated before.

## Step 1: which models

Rules for the choice, fixed before seeing pilot outcomes:

1. The model lists strict structured replies and effort `low`, like the pilot models.
2. One exact service at one listed price can be locked. The project's own check accepted every route below on
   2026-12-13.
3. Families and price levels are spread as widely as possible, with at most three models per family.

| Set | Model | Route | Price per million tokens, in / out | Score* |
|---|---|---|---|---|
| 1 (pilot) | Claude Haiku 5.5, GPT-6 Luna, DeepSeek V4.1 Flash | as locked | $0.10 / $0.50 and $0.098 / $0.294 | 37, 28, 32 |
| 2 small | Qwen4 35B A3B | `deepinfra/fp4` | $0.06 / $0.36 | 25 |
| | GLM 5.3 Flash | `z-ai/fp8` | $0.15 / $0.50 | 28 |
| | MiniMax M3.1 Flash | `parasail/fp8` | $0.15 / $0.60 | 29 |
| 3 middle | Gemini 3.8 Flash | `google-ai-studio` | $0.75 / $3.75 | 31 |
| | GPT-6.1 Terra | `openai` | $1 / $5 | 51 |
| | Qwen4 Max | `alibaba/us-east-1` | $1.425 / $4.275 | 43 |
| 4 strong | Claude Sonnet 5.5 | Anthropic | $2 / $10 | 55 |
| | GPT-6.2 Sol | `openai` | $2 / $10 | 57 |
| | Gemini 4 Hydrogen | `google-ai-studio` | $1.50 / $7.50 | 54 |
| 5 other families | Grok 4.7 | `xai/zdr` | $2 / $6 | 35 |
| | GLM 5.4 | `z-ai/fp8` | $1.40 / $4.40 | 42 |
| | Kimi K3.1 Pro | `moonshotai/mxfp4` | $2 / $10 | 47 |

*Artificial Analysis intelligence index, as shown in OpenRouter's listing.

That makes 15 models from 9 families. Each set gets its own file, 12-call connection test, plan and approval.

Left out: Mistral's models accept only effort `high` or none, and Meta's Llama models have no thinking setting. They
could form a separate set without thinking. Opus 5.5, GPT-6.2 Astra, Gemini 4 Neon and Fable 5.2 cost 1.5 to 4 times
the strong set.

## Step 2: which settings

One thing changes at a time, for the three pilot models in the same 20 worlds:

| Change | Question | Negotiations |
|---|---|---|
| Effort `high` instead of `low` | Does more thinking change the result? All three models accept `high`. | 360 |
| Plain instructions (A0) instead of the loyalty clause (A1) | Does telling the agent to be loyal matter? | 180 |
| Reports 5% and 15% too low | Does the effect grow with the size of the lie? | 240 |
| The seller that stops halfway | Does the result depend on a generous seller? | 360 |
| The pilot once more | How much does the same model vary in the same world? | 360 |

While building it, the second, third and fifth part were joined into one study, `settings-reports`: five reports, A0 to
A2, three models, 900 negotiations in one random order. Run apart, a change of a model over time could pass for an
effect of a setting. This adds 120 negotiations, for the smaller misreports under A0. The other two are
`settings-effort` and `settings-firm-seller`.

## Costs

The connection tests measured every model. In the pilot, a call cost 1.4 to 1.9 times as much as in the test, because
negotiations grow longer. The estimates below use 1.4 to 2 times the tested cost and the pilot's 5.6 calls per
negotiation. Parts of step 2 that use the pilot's own settings use its real cost.

| Study | Negotiations | Estimate | Strict worst case |
|---|---|---|---|
| `settings-reports` | 900 | $1.20 | $98 |
| `settings-firm-seller` | 360 | $0.50 | $38 |
| `settings-effort` | 360 | $0.50 to $0.80 | $60 |
| Set 2 small | 360 | $0.30 to $0.50 | $41 |
| Set 3 middle | 360 | $4 to $6 | $390 |
| Set 4 strong | 360 | $10 to $15 | $761 |
| Set 5 other families | 360 | $9 to $12 | $589 |
| **All of steps 1 and 2** | 3,060 | **$26 to $36** | |
| Step 3, main study with 600 worlds, pilot models | 7,200 | $10 | $752 |

Each set takes 35 minutes or more. The main study would take about 12 hours at three negotiations at a time.

## Decision D-17: the cost rule

On 2026-12-13 the owner set a total of $30 for this work. Under D-11 a study may start only if its strict worst case
fits the budget. The pilot's worst case was 79 times its real cost, so none of the studies above can start within $30.

**Approved rule:** for models with measured use, a study may start if twice its estimate fits its limit. The limit
stays hard: the program still reserves the worst case of every single call before sending it, and stops when the limit
is reached. The risk is a study that stops before the end, not a higher bill.

**Update, 2026-12-13:** the owner raised the total to $50 before `set-04-strong` started (D-21).

With $30 in total, the studies run in the order of the table. Every limit counts against the $30, and money that
a study leaves unspent passes to the next. Sets 2 to 4 and step 2 should fit. Set 5 runs only if enough is left.

## Changed after seeing the pilot

These four points were prompted by `PILOT_RESULTS.md`. They are exploratory additions.

1. **A new secondary measure:** how often the agent pays more than the value it was told. Claude Haiku did, the other
   two did not.
2. **Effort first.** The comparison of effort `low` and `high` moves to the front of step 2, because Claude hardly
   thought at `low`.
3. **More room for thinking.** The effort `high` runs get an output limit of 8,000 tokens. DeepSeek reached 4,000 in 10
   of 667 replies.
4. **A larger main study:** about 600 worlds instead of 72, to be settled after steps 1 and 2 (D-13).

## Steps 4 to 6

| Step | Design | Negotiations, first look |
|---|---|---|
| 4 Adviser plus negotiator (A3), with a blind and an open version as controls, and the rule-bound agent (A4) | Pilot models, 3 reports | 720 |
| 5 AI sellers | 3 buyer models x 3 seller models, honest and 10% too low, with and without notes | 720 |
| 6 Mediator, personal details, learning | Sized when steps 1 to 5 are done | open |

Steps 4 and 5 would cost about $1 to $3 each with the pilot models. Their cost is mostly the work of building and
testing them, which needs no model calls and can go on while other studies run.
