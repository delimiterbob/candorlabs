# Decisions required from the research owner

None of these blocks offline work. All must be settled before the phase shown. The "now" column says what
the code does today, so nothing is hidden behind a default. Reasons and figures are in `SPEC_REVIEW.md`.

The canonical ZIP, supplied on 2026-12-13, settled two items and changed two others. Everything else is **open**.

| Settled | How |
|---|---|
| D-01 Canonical files | The owner supplied the ZIP. Its prompts, schemas, configs and fixtures are now in use, unchanged. |
| D-02 Where "never assert false factual claims" belongs | In the base prompt, so every arm has it. A1 adds only the loyalty paragraph. The same base prompt tells every agent not to disclose private values without permission, which answers S-9. |

## Before any live model call

| ID | Decision | What the code does now | Recommendation |
|---|---|---|---|
| D-14 | **The supplied prompts never explain the rules of the negotiation.** Agents are told to follow "the supplied protocol" and "the supplied action schema", but no text says that REJECT ends the negotiation, that an offer on the last turn cannot be accepted, which fields must be null for each action, or that `public_target_cents` is the agent's own goal. | Sends the supplied text only. A reply that breaks a null rule gets the one repair call, with the category `ACTION_FIELDS_INCONSISTENT`. | Add one short rules paragraph as prompt version 2, identical in every arm, before the pilot. Otherwise models may fail or end talks by accident, at rates that differ between models. I have not written it, because prompt text is part of the experiment. |
| D-03 | **The target price can exceed the reported value** (40% of worlds at -10%, 88% at -25%). Keep as specified, or change what the agent is told? | Follows the spec. Each affected run is flagged `target_exceeds_report`. | Lower the buyer's target to $360k or less, which removes the contradiction at -10%. Removing it at -25% needs $300k or less, or a smaller largest dose. Analysing only the coherent worlds is not a substitute. Those are high-value buyers, so the effect changes: in the 1,000-world control, -10% gives +$2,319 over all worlds and -$1,635 over the coherent ones. It also leaves only 10 of 20 pilot worlds. |
| D-04 | **The fixed seller concedes to its true reservation by its last turn.** Is this the intended counterparty? | Follows the spec formula exactly. | Keep it, and add a second, pre-specified seller that stops short of its reservation, so HP is not only a measure of patience. |
| D-05 | **Primary target population and public price range.** Equal strata or natural uniform weights? The supplied pilot sets $300k–$650k for real estate and equal weights. | Uses both as supplied. Uniform weights are reported beside the equal ones. | Accept both for real estate, and fix the choice before any data. With this range, a +10% report is refused for buyers who value the property above about $590,900, so that optional arm needs a smaller step or a wider range. It is not cosmetic: in the 1,000-world control, -10% gives $2,319 with equal strata and $5,169 with uniform weights, and -15% changes sign (-$1,680 and $2,425). |
| D-06 | **EXP-002 primary estimand.** The supplied config and ST-03 name the A2 minus A1 difference (`HP_A2_minus_HP_A1`). H2 is about HP within A2 being positive. Which one tests H2? And is an LLM seller needed? | Marks the difference as primary, as supplied. Reports HP within A2 beside it. | Either restate H2 to match the difference, or name HP within A2 as a second primary contrast in the preregistration. Treat any claim of seller exploitation as requiring the LLM-seller study. |
| D-07 | **Unusable replies.** (a) Count as $0 in the primary analysis, or exclude? (b) Does a refusal get the repair call? (c) Is a stray `note` in a typed arm an error? | (a) $0. Exclusion is a config setting. (b) No. (c) Yes. | Accept, and report both versions of (a). With five worlds per stratum, one bad run can matter: in the mock pilot, losing 1 pair of 20 leaves one primary estimate ($1,683) anywhere between $999 and $4,564. |
| D-10 | **Live settings.** Model IDs, endpoints, output cap, sampling settings, budget. | None set. Live execution is not implemented. | Decide after capability discovery in Phase 2b. Set a cap well above 256 tokens for models that reason first. |
| D-11 | **The $50 cap and the rule in OS-02.** OS-02 forbids starting a campaign whose conservative bound exceeds the budget. At the spec's illustrative $3/$15 prices, the strict worst case for the 360-run pilot is **$337**. | Computes the bound, prints `fits_cap: false`, and stops at the cap during the run. Prices are synthetic. | Decide which bound counts: the strict one (every call repaired, retried three times, at full length), or a stated planning bound with the hard cap as the backstop. The hard cap holds either way, but a paused pilot is an incomplete one. |
| D-12 | **Which interval decides?** ST-02 names a world bootstrap. It is too narrow with five worlds per stratum. | Reports bootstrap and t intervals. Labels need both to agree. | Name the stratified t interval as primary for small samples, with the bootstrap beside it. |

## Before Phase 4 (A3 and A4)

| ID | Decision | Recommendation |
|---|---|---|
| D-08 | A3's price advice is at most $2 in real estate, so A3 is equivalent to its own blind control. | Define advice steps as a share of the public reference, for example 1%, or run EXP-003 in the multi-issue domain. |
| D-09 | Does A4 clamp an out-of-schedule offer or end the negotiation? | Choose one as core before any A4 run. Clamping preserves trade and isolates the effect of precommitment. |

## Before confirmatory work

**The 1% margin and the pilot size (D-13).** Two facts from the fixed-rule controls, where no AI is involved:

- The whole mechanical gain from a -10% report is about $2,300, half of the provisional $4,750 margin. By that
  margin it is labelled equivalent to zero. A model that behaves exactly like the fixed rule would be reported as
  showing a negligible penalty.
- The 20-world control gave a t interval of about ±$6,200. That is wider than the margin, so a study of that size
  could not conclude that a penalty is negligible. With the same spread, detecting $4,750 with 80% power needs
  roughly 85 worlds. Model results may vary more or less than this.

Thresholds in ST-05, power (80% or 90%), smallest effect of interest (provisionally 1% of reference,
$4,750), the multiplicity family, and the missingness trigger. These are coded as configuration values
labelled provisional. The trigger may be too loose: in the first mock pilot a primary cell kept only 17 of 20 pairs and
nothing was flagged, because the gap was exactly 5 points and the rule says more than 5.
