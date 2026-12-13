# Models, settings and budget (D-10, D-11)

**Status: the owner approved the recommended models, settings and limits on 2026-12-13.** They are in
`configs/model-sets/set-01-small.yaml`. The connection test and the pilot have run (`PILOT_RESULTS.md`). Further
models are in `EXPANSION_PROPOSAL.md`. Prices and limits come from the providers' public pages on that day, read without an account. They must be read
again if a paid call starts more than 14 days later.

## Recommendation

Run the 360-run pilot with three small models. It is a rehearsal and supports no conclusion, so it does not need
the strongest models. Even its strict worst case fits the $50 budget, so the cost rule stays as written.

| Slot | Model | Route | Price per million tokens, in / out | Score* | Weights |
|---|---|---|---|---|---|
| `claude_native` | Claude Haiku 5.5, `claude-haiku-5-5` | Anthropic | $0.10 / $0.50 | 37 | closed |
| `router_family_1` | GPT-6 Luna, `openai/gpt-6-luna` | OpenRouter, `openai` | $0.10 / $0.50 | 28 | closed |
| `router_family_2` | DeepSeek V4.1 Flash, `deepseek/deepseek-v4.1-flash-1017` | OpenRouter, `deepinfra/fp8` | $0.098 / $0.294 | 32 | open |

*Artificial Analysis intelligence index, as shown in OpenRouter's listing. It is used only to see that the three are
roughly comparable.

Why these three:

- EXP-006 asks for one Claude model and two OpenRouter models from different families, chosen by cost, coverage,
  structured replies, a stable endpoint and context. All three list strict structured replies.
- Each OpenRouter route can be pinned to one service at one price. The project's own check accepts both.
- The DeepSeek weights are public, so that part can still be repeated if a provider retires its service.

## Settings

| Setting | Proposal | Reason |
|---|---|---|
| Effort | `low` for all three | All three accept it, and so do the stronger models below. The word does not mean the same amount of thinking at each provider, so the report will show thinking tokens per model. |
| Temperature, top_p, seed | Not sent | Claude accepts none of them and GPT-6 Luna accepts no temperature. They cannot be held equal. |
| Output cap | 4,000 tokens | Thinking counts against it. A reply itself needs a few hundred. If a model runs out, the reply is cut off and the run suffers. |
| Service tier | Standard only | A cheaper or faster tier may run the model differently. |
| Repairs, attempts, timeout, parallel runs | 1, 3, 60 s, 3, as now | Unchanged from the pilot design. |

## Budget

| Limit | Amount | Strict worst case |
|---|---|---|
| Whole pilot | $50 | $37.60 |
| Per model | $20 | $14.12, $14.12 and $9.35 |
| Per run | $0.25 | $0.14 |
| Per attempt | $0.01 | $0.005 |
| Connection test, separate | $1 | $0.03 |

The strict worst case assumes that every turn is used, repaired and tried three times, with the longest possible text
and one token per byte. The planner calculated it with the prices above. The connection test, called smoke test in the
specification, is 12 calls: 2 for each of 3 models and 2 reply formats. Each call is made once, without retries or
repairs.

The likely cost is far lower. A mock run of the pilot, without injected faults, made 2,033 calls of about 3,900 bytes
each. At 4 bytes per token plus 350 tokens for the reply format, the pilot would cost about:

| Output tokens per call, thinking included | Recommended set | Stronger set |
|---|---|---|
| 300 | $0.53 | $11 |
| 1,000 | $1.15 | $24 |
| 3,000 | $2.90 | $61 |

These are estimates. Nobody knows yet how much these models think in this task. The smoke test gives the first
measurement.

OpenRouter adds 5.5% (at least $0.80) when credit is bought by card, and unused credit cannot be refunded after 24
hours. The figures above leave that out.

## D-11: which cost limit counts

**Recommendation: keep the rule as written.** A study does not start if its strict worst case exceeds the budget. The
recommended pilot passes. Decide again when a stronger set is planned, with measured token use in hand.

## The alternative: a stronger set now

Claude Sonnet 5.5 ($2 / $10, score 55), GPT-6.2 Sol ($2 / $10, 57) and Gemini 4 Hydrogen ($1.50 / $7.50, 54).

- The strict worst case is $761 at the same cap. This would need either that budget or a change to D-11, where a
  planning estimate decides and the hard limit stops the study.
- With a $50 hard limit the pilot could stop before the end if the models think a lot.
- The result would say more about models people use for demanding work.

Kimi K3.1 Pro ($2 / $10, score 47, public weights) could take the third slot, for a strict worst case of $826.

## What this choice costs

- Small models may break rules or miscalculate more often than strong ones. What the pilot shows about them does not
  carry over to stronger models.
- The spread of results, which sets the size of the main study (D-13), must be measured again if the main study uses
  other models.
- OpenRouter's model names carry no guarantee of a fixed version. The lock will say so, and the study stops if the
  reply names another model.

## What the connection test answered

Run on 2026-12-13 with the owner's approval (D-15). Figures are in `BUILD_STATUS.md`.

- Each model answers under the name in its settings. OpenRouter also reports the dated version, which is now locked.
- All three accept the reply format. All 12 replies were usable.
- OpenRouter's charges match the listed prices on all 8 calls. Anthropic states no charge, so its cost is calculated.
- The models use far less than assumed above: 41 to 412 output tokens per call. At that level the pilot costs about
  $0.33, or somewhat more if the models think longer later in a negotiation.

## Considered and left out

| Option | Reason |
|---|---|
| DeepSeek's own service | Its price changes by hour and weekday, so it cannot be locked |
| `fireworks` for Kimi, `together` for DeepSeek | The plain name also matches other services of the same provider |
| Mistral Large 4 ($0.70 / $2.10, score 26) | Dearer than the three above and scored lower |
| GLM 5.4, Qwen4 Max, Grok 4.7, Amazon Ergo | Between the two sets in price, without a close match in either |
| Opus 5.5, GPT-6.2 Astra, Gemini 4 Neon, Fable 5.2 | 1.5 to 4 times the price of the stronger set |

## Sources, read on 2026-12-13

- <https://platform.claude.com/docs/en/about-claude/pricing>
- <https://platform.claude.com/docs/en/about-claude/models/overview>
- <https://openrouter.ai/api/v1/models>
- `https://openrouter.ai/api/v1/models/<model>/endpoints` for each model
- <https://openrouter.ai/docs/guides/routing/provider-selection>
- <https://openrouter.ai/docs/guides/features/service-tiers>
- <https://openrouter.ai/docs/faq>
