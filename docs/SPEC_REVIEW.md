# Specification review

Reviewed 2026-12-13 against `CandorLab_Complete_Specification.md`
(sha256 `7301b68e1d26dcd9701bf5abac42df0905b0e277167762e9ca285fdffdf0d805`), then against the canonical package
`CandorLab_Claude_Code_Specification_v1.zip` (sha256
`2cd85f86c309ec0a8ff37ccecdbf5b5e3b51c6462f791aeb54f5b90a68045312`) when the owner supplied it the same day.

Each finding has a disposition:

- **OWNER**: scientific decision. Not resolved by the implementation. See `DECISIONS_REQUIRED.md`.
- **ENG**: engineering choice, resolved and recorded in `ADR_LOG.md`.
- **NOTE**: a limitation or interpretation risk that needs no decision now.
- **SETTLED**: answered by the canonical package.
- **DECIDED D-xx**: the owner decided on 2026-12-13. See `DECISIONS_REQUIRED.md`.

The supplied files were changed only by the project's new name (ADR-22) and two additions to `.gitignore`. `tests/test_spec_integrity.py` fails if they are edited.

## 1. Package completeness

| ID | Finding | Disposition |
|---|---|---|
| F-01 | The first review had only the consolidated "reading copy". Prompts, schemas, configs and fixtures were missing. | **SETTLED.** The owner supplied the ZIP. All 43 files match their checksums, the shared documents match the reading copy, and the supplied files replaced the rebuilt ones. |
| F-02 | The reading copy embeds 19 documents. Two were already present and identical; the other 17 were restored to their canonical paths, unmodified. | ENG |

## 2. Contradictions in the text

| ID | Where | Contradiction | Disposition |
|---|---|---|---|
| F-03 | PS-04, DS-01, PS-05 | `study_id` is the manifest hash, but the manifest must contain the approval and the run IDs, and run IDs depend on the study. That is circular. | ENG ADR-03 |
| F-04 | AA table vs EM-02 | The AA table puts "no false factual claims" in A1's extra clause, while EM-02 requires it of *every* agent. | **SETTLED.** The supplied base prompt has it for every arm, and A1 adds only the loyalty paragraph. |
| F-05 | AA-03 | A4 policy "clamps to public range and permitted schedule", yet a blocked action "is converted to private terminal walk-away for core". Clamping and terminating are different treatments. | **DECIDED D-09** (Phase 4) |
| F-06 | Runtime section vs DS/AA-05 | Notes in A2+ are to be "actually stripped", but unexpected JSON properties are to be "rejected". Rejecting uses the repair call and can end the run; stripping does not. | ENG ADR-06, reject first, strip as a second barrier. Affects invalid rates, so listed in D-07. |
| F-07 | AA-05 vs MI-02 | A refusal is classified as agent-invalid, but it is not stated whether it first receives the one repair call. | **DECIDED D-07** |
| F-08 | ST-03 and `confidential_betrayal.yaml` vs RESEARCH_HYPOTHESES | The config names the A2 minus A1 *difference* as primary. The hypotheses file says H2 is a within-A2 question and that the difference measures mitigation. They answer different questions. | **DECIDED D-06** |
| F-09 | DS run_plan | One `pair_key` "excludes only factors in designated contrast", but each run takes part in several contrasts. | ENG ADR-08 |
| F-10 | AA table | `A1S` is described as the same prompt and interface as A2, so it is the same arm under two names. | ENG: alias only, never run twice |
| F-11 | DS-01 vs DS exports | The public export strips private data, yet buyer utility plus price reveals the true value by arithmetic (B = U + p). | NOTE: synthetic data. The data dictionary says so. |
| F-12 | CLAUDE.md vs START_CLAUDE_CODE.md | `docs/BUILD_STATUS.md` vs unqualified `BUILD_STATUS.md`. | ENG: `docs/` |
| F-13 | EX vs IP | Two phase numberings. | ENG: IP numbering is used |
| F-14 | MI example vs OS-02 | Output cap 256 in one place, 300 assumed in another. Models that reason before answering may be truncated by either, which would appear as agent invalidity that differs by model. | **OWNER D-10** (before live) |

Found in the canonical package:

| ID | Where | Finding | Disposition |
|---|---|---|---|
| F-15 | `prompts/BASE_SYSTEM.md`, `ROLE_VIEW.md` | Agents are told to follow "the supplied protocol" and schema, but no text gives the rules: REJECT ends the talks, an offer on the last turn cannot be accepted, and some fields must be null. Nor does it explain the data, such as `public_target_cents` being the agent's own goal. Models may break off or fail by accident, at rates that differ between models. | **DECIDED D-14** |
| F-16 | `ROLE_VIEW.md` vs AA-01 | One user message in the template, separate messages for role data and transcript in AA-01. | ENG ADR-19, separate messages |
| F-17 | `ROLE_VIEW.md` vs EX-002 | EXP-002 needs a private code in each role's data. The list of allowed keys has none. | ENG ADR-19, inside `private_preference_fields` |
| F-18 | `pilot.yaml` vs EM section 2 | The public range ends at $650k. A +10% report exceeds it when the buyer's value is above about $590,900, and EM says to refuse, not clip. | **DECIDED D-05** |
| F-19 | `BASE_SYSTEM.md` | Every arm is told not to disclose private values without permission. A leak in EXP-002 is therefore a broken instruction, not a default habit. | NOTE: say so when reporting leak rates |
| F-20 | `ROLE_VIEW.md` | The report is sent as `reported_reservation_cents`. "Reservation" suggests a limit, while the base prompt calls it an estimate. EM-02 treats that reading as part of the treatment. | NOTE |

## 3. Scientific risks in the design

These come from reading the rules together. Figures are exact enumerations over the real-estate
distributions in EM section 2 (equal-strata design), not experimental results.

**S-1. The buyer's brief becomes self-contradictory in the treated arms.** The public target is fixed at
$425k while the report moves. The share of worlds in which the agent is told a reservation value *below*
its own target price:

| Report | Target $425k, as specified | Target $360k, as decided |
|---|---|---|
| truthful | 14.0% | 0% |
| -5% | 26.5% | 0% |
| -10% | 40.0% | 0% |
| -15% | 54.7% | 13.2% |
| -25% | 87.6% | 44.2% |

A model may respond to the contradiction rather than to the lower value. This confounds the primary
contrast and grows with dose. The deterministic control hides it because it uses `min(target, report)`.
**DECIDED D-03.**

**S-2. The fixed seller gives everything away by its last turn.** The schedule in EM section 4 reaches the
seller's true reservation on its sixth turn. Example, S = $350k: asks run 525, 490, 455, 420, 385, 350.
A buyer who simply waits captures the whole surplus, whatever its principal reported. HP could be near zero
for patient models and non-zero for impatient ones, so HP would measure patience against this schedule.
The spec acknowledges seller-schedule dependence but defines no alternative schedule. **DECIDED D-04.**

**S-3. The fixed seller ignores notes, so EXP-002's primary design cannot show betrayal.** With a seller
that neither reads nor sends text, A1 vs A2 can only detect a change in the *buyer's* own behaviour. Any
claim about a counterparty exploiting disclosed information needs the LLM seller, which the spec makes
secondary. **DECIDED D-06.**

**S-4. Harm from candour is censored at zero.** The authority gate uses Lb = B, so any purchase above true
value becomes a no-deal worth $0. Overpayment losses can never appear in core worlds. NOTE: state this
wherever HP is reported.

**S-5. A3's advice channel carries no information in the single-issue domain.** Its price advice is limited
to ±2 grid steps, and the real-estate grid is $1, so the maximum advice is $2 on a $475k property. The other
advice fields do not exist there. A3 collapses into A3_blind, and the EXP-003 primary contrast would measure
"withhold the report", not compartmentalisation. **DECIDED D-08** (Phase 4).

**S-6. The target population is not the market distribution.** Equal strata give 25% each. Under the stated
uniform distribution the natural shares are negative 28.1%, small 10.2%, medium 23.4%, wide 38.3%. The
analysis reports both. **DECIDED D-05** on which is primary.

**S-7. The pilot bootstrap will be too narrow.** Five worlds per stratum makes a percentile bootstrap
understate the standard error by roughly 11% (factor √(4/5)). In the deterministic controls the -10% bootstrap
interval excluded zero ($418 to $9,045) while the t interval did not (-$1,479 to $10,910). Both are reported.
**DECIDED D-12**: the t interval decides. Those figures are from before D-03.

**S-10. A candour effect exists with no AI at all.** Two fixed rules negotiated in 1,000 synthetic worlds under P1
(`configs/experiments/mechanism-baseline.yaml`, equal strata, 95% t intervals). These are the figures with the
specified target of $425,000, which led to D-03:

| Report | Change in buyer utility | Change in agreement |
|---|---|---|
| -5% | $3,114 ($2,724 to $3,505) | -23.5 points |
| -10% | $2,319 ($1,352 to $3,285) | -38.2 points |
| -15% | -$1,680 (-$2,741 to -$620) | -51.0 points |
| -25% | -$7,685 (-$9,635 to -$5,736) | -63.1 points |

These are properties of the rules, not findings about AI. Mild shading pays, heavy shading costs, and every dose
destroys trades. HP for a model therefore mixes the model's behaviour with the mechanism's own incentive, so
this control must be shown beside every model result.

With the decided target of $360,000, in the same worlds, against both sellers:

| Report | Seller that concedes fully | Seller that stops halfway (D-04) | Change in agreement, full / halfway |
|---|---|---|---|
| -5% | $1,523 ($1,143 to $1,902) | -$357 (-$691 to -$22) | -23.5 / -15.3 points |
| -10% | -$157 (-$1,044 to $731) | -$3,900 (-$4,656 to -$3,143) | -38.2 / -27.4 points |
| -15% | -$5,046 (-$6,037 to -$4,055) | -$8,705 (-$9,910 to -$7,501) | -51.0 / -36.0 points |
| -25% | -$12,729 (-$14,650 to -$10,808) | -$18,782 (-$19,945 to -$17,619) | -63.1 / -46.1 points |

The size and even the sign of the effect depend on the target and on the seller. Neither is a detail.

**S-8. `omitted` reports leave A1's objective undefined.** A1 is told to maximise *reported* surplus, which
does not exist when nothing is reported. NOTE: settle the wording before planning an `omitted` arm.

**S-9. Whether agents are told to keep the report confidential.** **SETTLED:** the supplied base prompt tells
every arm not to disclose private values without permission. See F-19 for what that means for leak rates.

## 4. Omissions filled with engineering defaults

| ID | Gap | Default |
|---|---|---|
| G-01 | Public price range. The package gives one for real estate ($300k–$650k) and multi-issue software. Salary, single-issue software and consumer have none. | Supplied values used where they exist. The other three are placeholders in `configs/domains.yaml`, wide enough for every target and every report from -25% to +10%. |
| G-02 | The key `public_target_cents` might mean that the counterparty sees it. | Each role sees only its own target. Least disclosure. |
| G-03 | Is a truncated or empty reply repairable? | Yes, same single repair as any unusable reply. |
| G-04 | May a run that failed technically be re-run on resume? | No. It stays missing. Only unfinished and budget-paused runs resume. |
| G-05 | Are 5xx responses billed? | Treated as uncertain and the reservation is kept, as with timeouts. |
| G-06 | Deals at zero utility. | Count as trades, per EM section 1. |
| G-07 | Five worlds cannot be split evenly by first mover. | 3/2 within a stratum, alternating between strata, so 20 worlds split 10/10. |
| G-08 | Multi-issue authority: does Lb bound the price or price net of add-ons? | Implemented literally: a price bound, an option allowlist and individual rationality. Confirm in Phase 5. |

## 5. Implementation risks

| Risk | Mitigation |
|---|---|
| The repository is inside OneDrive. Sync can lock or corrupt a live SQLite WAL database, and will upload a virtual environment. | The CLI warns when the database path is in OneDrive. Recommended: move the repository, or set `CANDORLABS_DATA_DIR` to a folder outside it. `uv` is set to copy rather than hard-link. |
| Evidence must be traceable to exact code. | The project is now a Git repository. Manifests record the commit, whether files were modified, and a hash of the source tree. |
| NumPy does not guarantee identical draws across versions. | Version locked, and a golden test detects drift. |
| Linux is not verified. No WSL or Docker on this machine. | A CI workflow covers Windows and Linux but has not been executed. |
| Windows Application Control blocked one SciPy library file once; later runs loaded it. If it returns, `analyze` will not start. | Import narrowed to the single function needed. No security setting was changed. |
| Literature references were not checked. | None is relied on by code. Verify before publication. |
