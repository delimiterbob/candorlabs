# Proposal: more models, agent types and settings

**Status: proposal. Nothing here is approved, built or run.** The owner asked on 2026-12-13 to expand the research
after the pilot. The choice of models and the order of work below were written while the pilot was running and before
anyone had looked at its outcomes, so no result influenced them. Costs and sizes are added afterwards from measured
use.

## Order of work

| Step | What is added | Kind of evidence | New code |
|---|---|---|---|
| 1 | 12 more models, same design as the pilot | Exploratory | Small: sets without a Claude model |
| 2 | Other settings for the three pilot models | Exploratory | Small: a second effort level per model |
| 3 | **Main study:** EXP-001 and EXP-002 on new worlds | Confirmatory, after the preregistration is frozen | None |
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
