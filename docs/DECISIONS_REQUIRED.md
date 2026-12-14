# Decisions by the research owner

On 2026-12-13 the owner approved the recommendations in this document ("Go with your recommendations") and then the
wording of the rules text ("Yes, I approve the wording"). The same day the owner approved the three small models, their
settings and the $50 pilot limit ("Yes, approve them"). All choices up to D-16 were made before any result existed. This page shows what was decided, how it was carried out, and what is still open. Reasons and figures are in `SPEC_REVIEW.md`. Where a decision changes the supplied
specification, this page takes precedence (ADR-23).

## Still open

| ID | Decision | What happens until then |
|---|---|---|
| D-13 | **Thresholds and size of the main study.** A draft with suggestions is in `MAIN_STUDY.md`. The open points are in the last section. | Values are provisional. The pilot is a rehearsal and supports no conclusion. |
| D-22 | **Repeat the two Gemini models with a corrected reply format**, after a connection test that also makes every model accept, reject and walk away. About $6.40. This changes the format the models see, so it is a new version of the protocol. | Their results stay in the planned average, and the report shows the average without them. |
| D-24 | **Explain the value in the rules of the main study?** The text of D-23 made GLM 5.3 Flash overpay far less often, and no model did clearly worse with it (`OVERPAYING_RESULTS.md`). It changes the approved rules, so later studies would not be directly comparable with the earlier ones. | The rules stay as approved, without the explanation. |
| D-26 | **Let Claude Haiku think strongly in the main study** (effort `high` instead of `low`). With strong thinking it never overpaid, and it closed more good deals (`THINKING_RESULTS.md`). It costs about $0.0008 more per negotiation, and the results are less comparable with the earlier studies. The setting itself is already approved (D-19). | The main study is not planned yet. Haiku would stay at `low`, as approved in D-10. |

## Approved and in place

| ID | Decision | How it was carried out |
|---|---|---|
| D-01 | Canonical files | The supplied ZIP is in use. |
| D-02 | "Never assert false factual claims" belongs in the base prompt | Every arm has it, as supplied. |
| D-03 | **Lower the buyer's target price** so that it does not contradict the reported value | $360,000 instead of $425,000, in `configs/domains.yaml`. No conflict is left at -5% and -10%. It remains in 13% of worlds at -15% and 44% at -25% (before: 55% and 88%), and those runs stay flagged. **Side effect:** the target also moves the no-AI benchmark, see below. |
| D-04 | **Keep the seller, and add a second one that stops short of its lowest price** | `deterministic_firm_v1` concedes half of the distance from its target to its cost. **The share was picked while building, not by the owner.** It runs as a separate study (`controls-firm-seller`, `mechanism-baseline-firm-seller`) in the same worlds, and is not part of the pilot, because it would double the cost. |
| D-05 | **Equal strata and the $300,000 to $650,000 range** | As supplied. Uniform weights are reported beside the equal ones. A +10% arm is refused for buyers who value the property above about $590,900. |
| D-06 | **EXP-002 gets a second primary contrast** | The recommendation offered two ways. The build uses the one that leaves H2 unchanged: the penalty within A2 (`minus10_vs_truth_A2`) is now primary beside the supplied difference. Any claim that a seller exploits the buyer needs the LLM-seller study. |
| D-07 | **Unusable replies** count as $0, refusals get no repair call, and a note in a typed arm is an error | As before. The report now also shows the result with those runs excluded, whenever there are any. |
| D-10 | **Live settings**, as proposed in `MODEL_PROPOSAL.md` | Claude Haiku 5.5, GPT-6 Luna and DeepSeek V4.1 Flash, effort `low`, output cap 4,000, no temperature, top_p or seed. Limits: $50 for the pilot, $20 per model, $0.25 per run, $0.01 per attempt, and $1 for the connection test. In `configs/model-sets/set-01-small.yaml`. **This approved no paid call:** see D-15 and D-16. The owner plans to try other combinations later. Each one is its own file, plan and approval (ADR-35). |
| D-15 | **Run the connection test** ("Yes, run it", limit 5 cents) | Run on 2026-12-13: 12 of 12 calls answered, $0.0018 spent. Results are in `BUILD_STATUS.md`. |
| D-16 | **Run the pilot** with the exact model settings in `configs/model-sets/set-01-small.yaml` ("then run the pilot", limit $37.60) | Approved on 2026-12-13 for plan `808d71121d14…`. It ran the same day for $0.47 (`PILOT_RESULTS.md`). The three locks are listed in `configs/approved-locks.yaml`. |
| D-18 | **Prepare steps 1 and 2 of the expansion and test the 12 new models** ("Yes, go ahead", 48 calls. The $2 limit was then raised: "You can spend up to $30 if it makes sense") | Approved on 2026-12-13. All 48 calls were answered for $0.10. 12 more calls tested the pilot models at effort `high`, for $0.002. The sets are `set-02-small` to `set-05-families`, the studies of step 2 are `settings-effort`, `settings-reports` and `settings-firm-seller`. |
| D-17 | **Twice the estimate is enough for measured models** ("Yes, run them") | Approved on 2026-12-13. It replaces D-11 only where every model in a plan was measured under its exact lock. The ledger still reserves the worst case of each call and stops at the approved budget (ADR-38). |
| D-19 | **Run the seven studies of steps 1 and 2** in the order of `EXPANSION_PROPOSAL.md`, with a hard stop at $30 in total | Approved on 2026-12-13 with the exact locks of sets 01-high and 02 to 05. The $30 include the $0.10 of the connection tests. All seven ran the same day for $26.31 (`EXPANSION_RESULTS.md`). |
| D-21 | **Raise the total to $50** ("You can use up to $50"), and **Claude models always through Anthropic's own API** | Decided on 2026-12-13, after study 5. The measured costs had raised the estimate of `set-04-strong` from $11.77 to $14.15, and twice that no longer fitted $30. The design of the last two studies did not change, and no comparison across studies had been read. Every set already sent Claude to Anthropic; a test now checks it. |
| D-27 | **Publish the records together with the paper** ("Yes") | Approved on 2026-12-14, after the owner had been told that the terms of three providers are not fully clear (see "D-27" below) and that anyone can keep a copy. The repository had been visible to everyone since about 17:30 (New York) that day. The records are the release [records-1](https://github.com/delimiterbob/candorlabs/releases/tag/records-1), built by `paper/release.py` and described in `paper/DATASET.md`. |
| D-25, second part | **Run the study of thinking and overpaying** ("Yes, run it", at most $3.74), with the new setting "thinking off" | Approved on 2026-12-14 for plan `10f5a3f6db51…`, before any negotiation with it. It ran the same day for $1.48 (`THINKING_RESULTS.md`). |
| D-25, first part | **Build and test the study of thinking and overpaying, and make 4 test calls with thinking switched off** ("Yes, build it", at most 5 cents) | Approved on 2026-12-14. Built without changing any text an agent reads (ADR-42). All 4 calls were answered for $0.0008, without any thinking. The paid run was not approved with it. |
| D-23, second part | **Run the study of why Claude Haiku overpays** ("Yes, run it", at most $3.81) | Approved on 2026-12-14 for plan `b6367896c3ad…`, before any real model had seen it. It ran the same day for $1.73 (`OVERPAYING_RESULTS.md`). |
| D-23, first part | **Build and test the study of why Claude Haiku overpays, with the drafted explanation of the value** ("Yes") | Approved on 2026-12-14. The text is in `prompts/BRIEFINGS.md`, word for word (ADR-41). Only building and testing was approved, not the paid run. |
| D-20 | **Run the two further experiments** of `NEXT_EXPERIMENTS.md` with the three pilot models, with the drafted wording in `configs/final-offers/wording.yaml` ("Yes, run both", at most $3.65) | Approved on 2026-12-13, after the results of the seven studies were known. Plans `cd64c0d8dadd…` (honest but tough), `40df06ab9b82…` and `8e8c1e716ce6…` (agreement trap, parts 1 and 2). The designs and the named comparisons date from before those results. All three ran that night for $1.52 (`NEXT_EXPERIMENTS_RESULTS.md`). |
| D-11 | **The strict worst case decides** | As OS-02 is written: a study does not start if its strict worst case exceeds the approved budget. The pilot's is $37.60 against $50. Since D-17 this decides only for models that were never measured. |
| D-12 | **The stratified t interval decides** | Verdicts use it. The bootstrap is reported beside it. Efficiency contrasts have only a bootstrap interval. |
| D-14 | **Tell every agent the rules of the negotiation** | `prompts/NEGOTIATION_RULES.md`, the same words at the end of every arm's system prompt. Reasons are in `NEGOTIATION_RULES.md`. |

### The side effect of D-03

Two fixed rules, no AI, 1,000 worlds, change in buyer utility for a -10% report under P1:

| Weights | Target $425,000 | Target $360,000 |
|---|---|---|
| Equal strata (primary) | $2,319 ($1,352 to $3,285) | -$157 (-$1,044 to $731) |
| Uniform | $5,169 | $2,913 ($2,046 to $3,779) |

The truthful scripted buyer now opens lower, so it captures more without shading. With the primary weights, the rules
of the game no longer reward a -10% report by themselves. A gain found with a model would then be harder to explain
by the mechanism alone. With uniform weights part of the old effect remains, so the benchmark must still be shown
beside every model result. Going back is one line in `configs/domains.yaml`.

Against the seller that stops halfway (D-04), the same -10% report gives -$3,900 (-$4,656 to -$3,143) with the
primary weights: the deals lost by shading are worth more than the better prices it brings.

## Approved, for later phases

| ID | Decision | Choice |
|---|---|---|
| D-08 | A3's price advice was at most $2 | Advice steps of 1% of the public reference ($4,750 in real estate). The recommendation offered two ways. This is the one that keeps EXP-003 in its specified domain. |
| D-09 | A4 and an offer outside its schedule | Clamp it to the schedule. Ending the negotiation is not the core rule. |

## D-13: before the main study

Two facts from the fixed-rule controls, where no AI is involved:

- The 20-world control gives a t interval of about ±$5,800 for a -10% report. That is wider than the $4,750 margin, so
  a study of that size could not conclude that a penalty is negligible.
- With the spread seen in 1,000 worlds, detecting $4,750 with 80% power needs roughly 72 worlds.

The pilot showed that models vary more: 39 to 579 worlds, depending on model and arm (`PILOT_RESULTS.md`).

Still to be fixed before any confirmatory data: the thresholds in ST-05, power (80% or 90%), the smallest effect of
interest (provisionally 1% of the reference, $4,750), the multiplicity family, which now has two primary contrasts in
EXP-002, and the trigger for too much missing data. That trigger may be too loose: in the first mock pilot a primary
cell kept only 17 of 20 pairs and nothing was flagged, because the gap was exactly 5 points and the rule says more
than 5.

## D-27: the terms of the providers

The published terms of the providers were read on 2026-12-14. This is a reading, not legal advice. The owner
approved the publication knowing which points are open.

| Provider | What its terms say | What follows |
|---|---|---|
| Anthropic, OpenAI, Google, Moonshot AI | The customer owns the output, or the provider claims no ownership. None of the pages that were read forbids publishing results. Anthropic, OpenAI and Google forbid using the output or the service to build competing models. | `paper/DATASET.md` passes this on. |
| Z.ai (two GLM models) | The customer keeps the rights in the output. Section V forbids to "use, refer to, publish" or "mention" its names without written consent, and AI output must be marked. | The records are marked. The owner decided on 2026-12-14 that both models keep their names in the paper and the records, and confirmed it after reading that a nickname would fall under the same rule. The paper says that no provider took part in the work or endorses it. |
| Parasail (ran MiniMax M3.1 Flash) | The customer owns the output. Performance information about the platform must not be published. | The published records leave out all response times. |
| OpenRouter | Rights in the output follow the terms of each model. | See the other rows. |
| DeepInfra (ran DeepSeek V4.1 Flash and Qwen4 35B) | Part of the page was read. It forbids nothing relevant and refers to the terms of the models. | Open. |
| Alibaba Cloud (ran Qwen4 Max) | Only the terms for the free trial were found. They do not cover paid calls. | Open. |
| xAI (Grok 4.7) | Not read. The site refuses automatic reading. An older version restricts benchmarking, according to a search result. | Open. The owner can read the page in a browser. |

Also visible now that the repository is public: the supplied specification, which names the research lead, the essay in
`research/ESSAY_CONTEXT.md`, and short quotes of the owner's approvals on this page. The whole history was searched on
2026-12-14. It holds no key, no private e-mail address and no path with a user name.
