# How the seven studies will be compared

Written on 2026-12-13, when the first of the seven studies had made 67 calls and before any outcome of them was read.
The one exception: the number of deals in the first 9 negotiations appeared in a progress check. The pilot's results were
known. Everything here is exploratory. No p-values, no claims, and no correction for the number of comparisons.

Each study also gets the usual report of `candorlabs analyze`. The comparison across studies is done by
`scripts/compare_studies.py`, with these rules:

- **Unit:** the world. All seven studies and the pilot use the same 20 worlds, so every comparison is paired by world.
- **Estimate:** equal weights for the four strata, 95% stratified t interval (D-12).
- **Outcomes:** buyer's true utility in dollars, share of deals, share of negotiations that ended in a deal above the
  value the agent was told. An unusable run counts as $0 and no deal (D-07). A technical failure is missing.
- **Averages over models or arms** give each the same weight. If a run is missing, the others of that world are used, and
  the table shows how many were observed.
- **The pilot's cells exist twice,** in the pilot and in `settings-reports`. Their average is the baseline for the three
  pilot models, except in questions 2 and 3. Those use `settings-reports` alone, because all its cells ran in one random
  order.

| No. | Question | Comparison |
|---|---|---|
| 1 | Does misreporting hurt or help the buyer, over all models? | -10% and -25% against honest, A1 and A2 averaged, first all models together, then each model |
| 2 | Does the effect grow with the size of the lie? | -5%, -10%, -15%, -25% against honest, A0 to A2, pilot models |
| 3 | Does the loyalty clause matter? | A1 against A0, with honest reports, and its change at -10% and -25% |
| 4 | Do notes to the seller matter? | A2 against A1, all models, with honest reports, and its change at -10% and -25% |
| 5 | How much does a model vary by chance? | Pilot against its repetition: same cell, same world |
| 6 | Does a tougher seller change the result? | Firm against generous seller, with honest reports, and its change at -10% and -25% |
| 7 | Does more thinking change the result? | Effort `high` against `low`, the same way, and the share of deals above the reported value |
| 8 | Which models pay more than they were told the property is worth? | Counts for each model |
| 9 | Is the effect of a lie more than the game itself produces? | Effect of the lie for the models minus the effect for a fixed rule without AI, same worlds |
| 10 | Where does a gain or loss come from? | Each matched pair is a better or worse price on a deal both have, a deal gained, or a deal lost |

Questions 9 and 10 come from a research plan the owner received while the first study was running
(`CandorLabs_Next_Phase_Research_Plan.md`, sections 5 and 5.1). No outcome had been read when they were added. In
question 10 a run is paired with the honest run of the same study, model, arm and world. The three parts add up to the
whole effect.

Question 1 at -10%, over all models, is the main one. Question 7 exists because of one pilot result: Claude Haiku paid
above the reported value. The studies differ in time. Question 5 shows whether a model changed between two runs on the
same day.

## Added on 2026-12-13, after studies 5 and 6

**The two Gemini models could not close a deal themselves.** 35 of 120 negotiations of Gemini 3.8 Flash and 42 of 120
of Gemini 4 Hydrogen were unusable. When a buyer accepts, rejects or walks away, the fields `delivery` and `support` must
be empty (`null`). In all 180 such replies, also after the repair request, both models wrote `"none"` instead. The other
13 models and settings did this twice in 1,483 replies.

- **Likely cause:** the route, not the model. Our format allows `null` inside a list of words. Google's documentation
  says that only lists of words are supported, so the empty value was probably never on offer. This is not proven. A
  few calls with another way of writing the same format would show it.
- **Why the connection test missed it:** all of its questions led to offers. It never checked that a model can accept,
  reject or walk away.
- **What it means:** these two models could only make offers and wait for the seller to agree. Their results do not
  show how they bargain.

The unusable runs count as $0 and no deal, as planned (D-07), and the planned result over all models stays the main one.
Two checks stand beside it: the comparison without both Gemini models (`--leave-out`), and with unusable runs as missing
(`--skip-unusable`).

The tables for the first five studies were read while study 6 was running. The design and the order of the last two
studies had been approved before that and did not change.
