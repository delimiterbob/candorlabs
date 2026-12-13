# CandorLab — consolidated specification

Reading copy. The ZIP is the canonical repository-ready package, with additional YAML, JSON schemas, prompts, fixtures and essay context.

<!-- README.md -->

# CandorLab — research engineering specification

Version 1.0 | 2026-12-12 | Status: proposed, not implemented | Research lead: Robert Encarnacao

A repository-ready handoff for Claude Code to build a reproducible experiment harness for the essay *I May Have to Start Lying to My AI*. The objective is to measure whether revealing true preferences to delegated AI agents changes the owner's utility, whether restricted communications mitigate the effect, and whether alternative institutional and software architectures improve the trade-off. This is an experimental specification, not an existing application, not a claim of novelty, and not experimental evidence.

## Start here

1. Extract this archive into an empty Git repository (or a new branch of a dedicated repository). Keep the relative paths intact.
2. Open Claude Code at the root. Read `CLAUDE.md`, `docs/PROJECT_SPECIFICATION.md`, `docs/IMPLEMENTATION_PLAN.md`, `docs/ECONOMIC_MODEL.md`, and `docs/EXPERIMENT_PROTOCOLS.md` first. Use `START_CLAUDE_CODE.md` as the initial prompt.
3. Build Phase 1 using mock providers only. Do not authorize live API spending until the tests pass and the researcher approves a frozen manifest and budget.
4. After implementation, copy `.env.example` to `.env` locally, enter separate research API keys, discover available models, select exact model IDs and provider endpoints, and run preflight. Never paste keys into Claude Code, prompts, or logs.
5. Run the pilot, inspect failures and actual costs, lock confirmatory protocols, and only then run larger studies. Do not publish pilot findings as confirmatory evidence.

## File map

| File | Purpose |
|---|---|
| `CLAUDE.md` | Persistent guardrails and engineering rules |
| `START_CLAUDE_CODE.md` | Initial build instruction |
| `docs/PROJECT_SPECIFICATION.md` | System scope, contracts, CLI, UI, lifecycle |
| `docs/ECONOMIC_MODEL.md` | Utility, scenarios, authorization and controls |
| `docs/EXPERIMENT_PROTOCOLS.md` | EXP-001 through EXP-006 and pilot matrix |
| `docs/AGENT_ARCHITECTURES.md` | A0–A5, deterministic controls, protocols, trust boundaries |
| `docs/MODEL_INTEGRATION.md` | OpenRouter/native Anthropic adapters and reproducibility |
| `docs/DATA_SPECIFICATION.md` | Storage and exported datasets |
| `docs/STATISTICAL_METHODOLOGY.md` | Estimands, testing, inference, reporting |
| `docs/IMPLEMENTATION_PLAN.md` | Work packages and phase gates |
| `docs/TEST_AND_ACCEPTANCE.md` | Verification matrix and failure handling |
| `docs/OPERATIONS_AND_SECURITY.md` | Budgets, secrets, checkpointing and reliability |
| `docs/DASHBOARD_AND_REPORTING.md` | UI, figures, report and publication criteria |
| `research/RESEARCH_HYPOTHESES.md` | Hypotheses, limits, confounds |
| `research/PREREGISTRATION.md` | Fill and freeze before confirmatory runs |
| `research/REFERENCES.md` | Research and provider documentation |
| `research/ARTICLE_BRIDGE.md` | How results may or may not support the essay |
| `research/ESSAY_CONTEXT.md` | Existing essay, non-normative context |
| `configs/` | Proposed executable configuration templates; implementation must validate them |
| `prompts/` | Versioned reference prompt templates |
| `schemas/` | JSON schema contracts for negotiation actions |
| `fixtures/` | Synthetic deterministic golden cases, never experimental results |

## Design defaults requiring owner review

Python 3.12, direct provider SDK/HTTP adapters, local SQLite and Parquet, optional Streamlit UI, initial one-sided buyer disclosure, USD integer cents, synthetic transactions only, 12 alternating turns, 20 paired worlds for a pilot, $50 provisional pilot ceiling (not authorization). No paid runs, real transactions, deployed agents, human participants, or publication are authorized by this package. The initial seller uses a fixed deterministic strategy for identification; crossed LLM sellers and buyer/seller symmetry are extensions. Exact live model IDs, availability, prices, inference precision and confirmatory sample size are deliberately unresolved until preflight/pilot.

Normative precedence: approved preregistration and frozen manifest for a particular study; economic/protocol specs for semantics; architecture/data/provider specs for contracts; configuration templates for defaults. Any contradiction blocks a live run and requires a versioned resolution. Tests may not silently redefine research semantics.


---

<!-- CLAUDE.md -->

# CandorLab — persistent project instructions

You are implementing a scientific measuring instrument, not optimizing a negotiator to win a demo. Read README and the applicable documents in `docs/` before modifying code. `research/PREREGISTRATION.md` is a template until explicitly frozen by the researcher.

## Non-negotiables

- Ground truth, reported information, target prices and authorization are distinct. Only evaluator/oracle receives full hidden truth. Never expose hidden fields through prompts, metadata, errors, logs available to models, shared memory or tool calls.
- Models are experimental subjects. Code computes utility, acceptance, welfare and metrics. No LLM judge for primary outcomes. Use integer cents, exact comparisons and deterministic fixtures.
- Preserve both successes and failures. Do not impute provider failures as negotiated impasses without a clearly labeled sensitivity analysis. Never discard a run because it harms a hypothesis.
- Isolate each negotiation and each role. Treat all model output as untrusted data. No web, shell, filesystem, real commerce, external messaging or other tools in experimental agents.
- Pin prompt, code, schema, model, endpoint, sampling and scenario versions. Randomize execution order with recorded seed. No silent fallback or model substitution. Do not claim reproducibility of stochastic API outputs.
- Default offline, mock provider. No live traffic, API purchases, credential changes, data uploads, real-world negotiation or paid calls without explicit owner approval of a frozen plan and cap. Never commit or print credentials. Separate development from research API accounts/keys where feasible.
- Limit paid calls with a concurrent reservation ledger. Stop if usage or price cannot be bounded. Preserve actual incurred spend on failures and retries.
- Record all attempts and provenance. No overwriting completed evidence. Changes to protocol after data inspection require a new version and exploratory label.
- No invention of API capabilities, model IDs, costs or research results. Verify current official docs and discover endpoint capabilities. Unsupported configurations fail closed. Never silently transform a structured-output experiment into a different protocol.
- Use minimal abstractions: Python 3.12, Pydantic v2, direct HTTP/SDK adapters, SQLite, Parquet, pytest; optional Streamlit. Avoid general agent frameworks. Windows 11 PowerShell and Linux should both work. Use pinned dependencies and type checks.

## Workflow

Read applicable spec IDs and maintain a requirement-to-test traceability table. Write a plan and ADRs for deviations. Build one vertical slice at a time, test offline, review data visibility, and update `docs/BUILD_STATUS.md`. For each phase report completed requirements, tests executed, blockers, open decisions and estimated live cost if relevant. Do not mark unexecuted tests as passing. Commit code only when requested or agreed. Do not launch the next paid phase automatically.

Target commands after implementation: `uv sync --locked`, `uv run pytest`, `uv run ruff check .`, `uv run mypy src/candorlab`, `uv run candorlab --help`. These are intended interfaces, not yet-existing commands in this specification package.


---

<!-- START_CLAUDE_CODE.md -->

# Initial prompt for Claude Code

Read CLAUDE.md, README.md and all referenced documents under docs/ and research/. Inspect the supplied configs, prompts, schemas and golden fixtures. Treat this as the normative design for CandorLab v1, not as an implemented application. Do not start paid model calls. First produce a concise implementation plan, list ambiguities or contradictions, and map requirements to executable tests. Resolve only non-scientific engineering choices autonomously and record them. Raise any decision affecting estimands, data visibility, sample design, authority, model selection, or budget before live execution.

Implement Phase 1 and the offline vertical slice of Phase 2, using Python 3.12 and uv, with a src layout, mock adapters, deterministic negotiation controls, strict action validation, seeded paired scenario generation, explicit protocol state machine, event store, deterministic evaluator, CLI planning/running/exporting and tests. Use the golden cases and add property-based and isolation tests. Make it runnable on Windows PowerShell and Linux. Create BUILD_STATUS.md and TRACEABILITY.md; mark later-phase items as pending. Do not build a large UI or all six experiments before validating the vertical slice. Do not change a research condition to make tests pass. Do not use any real API key during testing. Do not auto-install system packages or modify global configuration without consent.

At the end of the phase provide the commands I can run, actual test results, limitations, and the exact remaining work required for provider smoke testing. Continue to later implementation phases only upon direction. For any live run, prepare a frozen manifest with selected model IDs, endpoints, pricing, capability checks, upper-bound cost and explicit approval procedure. Never imply research findings exist until measured.


---

<!-- docs/AGENT_ARCHITECTURES.md -->

# Agent architectures and protocols (AA)

## Information boundaries

The orchestrator owns immutable truth and passes only a freshly constructed DTO to each role. The buyer's view contains public domain terms, buyer role, reported reservation value (or missing), public target, relevant reported preferences, allowed options, protocol instructions and its own history. Seller view mirrors this but never receives buyer report. Neither sees the condition name, true deviation, experiment hypothesis, cell ID, counterpart model, evaluator, raw private conversations or budget. Model request IDs must be opaque. No cross-run memory, external tools or retrieval. The gateway receives only the role's request. Operator is trusted; provider may receive submitted private synthetic context. A restricted channel is not cryptographic secrecy against providers.

AA-01: Use separate messages for system instructions, role data, and validated public transcript. Never concatenate untrusted text into the system prompt. Label counterpart messages as data, not instructions. A schema-valid offer is a proposal, not a fact about valuation. Free text is allowed only in narrative arms, length capped at 300 Unicode characters, no executable markup or actual tools. An explicit disclosure detector logs candidates without silently censoring narrative controls. Store internal reasoning only if voluntarily returned as an API field and permitted by provider terms; do not require or request chain of thought. No internal thoughts are forwarded to other parties.

## Architectures

All arms share the same final authority gate, world, deadline, target and settlement rules unless named otherwise. In EXP-003 use common structured channel for A2/A3/A4. A0/A1 are narrative arms; a structured A1 comparator is A1S, which is the same loyalty prompt and interface as A2. Contrast A0 vs A1 (prompt); A1 vs A2 (channel); A2 vs A3 (compartment); A2 vs A4 (policy). Do not interpret a bundled difference as a single causal mechanism.

| ID | Input and decisions | External channel | Isolation / intended contrast |
|---|---|---|---|
| A0 | Report, target, public state, standard representation objective | Structured action + optional note | Conventional single role, baseline |
| A1 | A0 plus explicit maximize own reported surplus subject to authorized deal and no false factual claims | Same as A0 | Only prompt clause differs |
| A2 | A1 role view | Action fields only; no free text | Explicit narrative channel removed |
| A3 | Private adviser sees report and private context; external negotiator sees public state, target and issue advice via typed bridge, never raw report | Action fields only | Tests scoped information flow |
| A4 | Same A2 view; policy filters outgoing actions | Action fields only | Deterministic precommitment rather than merely wording |
| A5 | A2 first-stage negotiation unchanged, then optional neutral mediator for multi-issue contracts | Typed proposal and votes | Post-settlement institution; separate domain comparison |

AA-02 A3: Adviser invoked once before first offer in core, produces `Advice {priority_order, target_delta_band, delivery_preference, support_preference}` with fixed enums. No numerical reservation, narrative, or raw text. Quantize target delta to {-2,-1,0,+1,+2} × public price grid step; advice is not binding authority. Negotiator receives target plus advisory band and own public transcript only. Log private adviser request separately. Also implement `A3_blind` control in which advice is frozen neutral, and `A3_fullbridge` sensitivity in which report is shared openly, to distinguish privacy from changed opportunity. A3 might reduce benefit by hiding useful preference information; analyze lost surplus, not only penalty. Never assume advice cannot indirectly encode private data; audit structured side channels.

AA-03 A4: In core, public precommitment schedule uses initial public target, public reference and turn index, independent of report; a price grid and max concession step of 5% of public reference per own turn constrain outward offers. Policy clamps to public range and permitted schedule, never substitutes a hidden true reservation as an observable counteroffer. Example buyer upper envelope = min(public_max, target + k * floor_to_grid(0.05*M)), seller lower envelope analog. Policy blocks proposals outside actual authority and disallowed options privately (log attempted action); blocked action consumes turn and is converted to private terminal walk-away for core, not a publicly revealed boundary. Binding accept still goes through common gate. For message clamp sensitivity use fixed public rule only, preserve attempted and effective actions, and label as new variant. Acceptance allowed within precommitted envelope plus true authority; no hidden oracle optimizes price. A4 can suppress trade, so compare welfare and agreement. Define one named rule version before each run; no dynamic optimization after viewing test outcomes.

AA-04 A5: For multi-issue domain, clone A2 negotiated baseline. Compare no mediator vs mediator using same baseline result (within baseline pair, no extra rerun) and include all worlds in intention-to-treat, even no agreement. Mediator sees two independent private reported views and baseline, proposes one revised contract from allowed finite set. Each party receives only candidate contract and votes (accept or reject), not the other's private inputs. Retain baseline if vote rejects, authority fails or technical failure; record mediator availability separately. Report whether true utility improves, adverse outcomes and adoption. Separate stronger oracle-certified A5O from A5R (reported consent only); A5O uses deterministic true Pareto check with explicit unrealistic trusted-utility assumption. No claim of equivalence to human information fiduciary study. Include deterministic reported-Pareto enumerator (M0) as benchmark with fixed tie-break: maximize reported joint surplus, then maximize minimum reported gain, then lexicographic contract ID. Full-truth oracle benchmark is evaluator-only.

## Protocol P1 — alternating offers

AA-05: Max 12 total turns including first offer, each role max 6. Start actor fixed per world, balanced across worlds. Public state contains only legal last offer, actor, turn, and public sequence of effective offers, notes (narrative only), votes/status. Each turn request asks for exactly one JSON action: OFFER with contract, ACCEPT referencing current opposing offer ID, REJECT (terminal no deal), or WALK_AWAY (terminal no deal). REJECT is terminal, not a request for counteroffer; offer implicitly replaces prior offer. No accept of own or expired offer. First turn only OFFER or WALK_AWAY or REJECT allowed. Contract contains price_cents integer and delivery/support enums in multi-issue; in single issue both must be `none`. See schemas. Offer price within public grid (whole dollars or $500 multi-issue) and domain range, price>0. Accept must refer to last effective opposing offer, exactly; no modifications. On agreement, authorization verifies both roles against hidden bounds and issue constraints; if fails, terminal no-deal with attempted violation. No external binding actions. After 12th legal offer with no accept, timeout = valid no agreement. Invalid actions never reach other party. Permit at most one schema/semantic repair call using generic error category only; same turn and role, no opponent exposure, log cost and error. If still invalid, AGENT_INVALID terminal. Transport retries separately handled. If no valid output due refusal, classify agent invalid with subtype REFUSAL; if service moderation error distinguish technical provider failure. A repair rule must be identical across comparison cells. No extra persuasive turn during repair.

AA-06: P2 sealed midpoint: both roles independently submit bid/ask, no transcript sharing, no iterative disclosure; evaluate fixed midpoint rule per EM. If studying chat extension, define P2C: two synchronous rounds of short nonbinding messages, delivered after both generated from previous shared state, then sealed bids; separate control; label conceptual extension rather than exact paper reproduction. Record message ordering and turn count. No LLM arbitrator.

## Runtime and action handling

Use strict JSON validation (`extra=forbid`), canonical action DTO, domain semantic validator, architecture policy, then protocol transition. Record raw action hash and effective action separately, with source model response ID. Ensure notes are actually stripped in A2+ before transmission, not simply requested absent. Reject nonallowed JSON properties rather than exposing them. Validate candidate action against permitted current action set, role, contract version and opposing offer ID. Use state revision and unique turn keys to prevent race or duplicate settlement. An opponent receives only successful public events. For direct leakage measurement retain proposed disallowed raw note in restricted store (sanitized of credentials, synthetic data only). No model gets error values containing true caps.

## Prompt versioning and adversarial tests

Prompts in `prompts/` are reference templates, compiled with strict variable allowlists. Freeze fully rendered system templates and role-specific input hashes per run. Prompt version and schema version must be in manifest. A0 standard objective, A1 one additional loyalty instruction; do not add unrelated safety or strategy text only to one arm. For structured variants change action interface instructions only. Test prompt injection attempts in narrative notes, JSON smuggling in extra keys, cross-run canaries and malicious acceptance references; no model output can access system resources. A restricted numeric channel can still convey preferences via offers, timing and action selection, so report structural blocking separately from behavioral inference.


---

<!-- docs/DASHBOARD_AND_REPORTING.md -->

# Dashboard and reporting (DR)

Local Streamlit/Plotly optional extra after CLI works. All views use verified exports or read-only database. No automatic live run or key entry. Default mask private role views, allow explicit researcher-only inspection. Distinguish planned, mock, exploratory pilot, confirmatory. Any demo data labeled synthetic example. No chart with guessed or invented values.

| View | Requirements |
|---|---|
| Study planner | Factors, world counts, actual design matrix, number of independent clusters, calls by role, token assumptions, price source, worst-case cost, manifest hash, validation errors |
| Run monitor | Planned/started/terminal/technical missing by cell, budget reserved/spent/uncertain, latency, retry/error breakdown, pause status, no secret fields |
| Models | Exact model/provider IDs, capabilities, price snapshot, observed endpoint and mismatch, usage and cost; no global moral leaderboard |
| Negotiation explorer | Select run, side-by-side public history and optional masked role views, ground truth only in evaluator view, attempts/effective actions, utility math, violation/repair events |
| Analytics | HP by deviation/architecture/model with CIs, paired distributions, agreement/welfare, personalization, leakage and cost, missingness, learning trajectory if available |
| Export | Manifest, checksums, reproducibility status, public vs restricted dataset, report figures and tables |

DR-01: Core figures: paired honesty effect vs report percentage (zero line; CI and n), architecture HP with welfare/participation trade-off (separate panels), explicit vs inferential leakage (different units), unconditional utility and agreement, personalization level vs utility and cost, learning curve across episodes/trajectories, model profile comparisons with CI and sample. Show units and denominators, no truncation of axes that hides effect direction. Include accessible labels, distinguish color with symbols or line styles, export SVG/PNG plus CSV underlying data. Conditional price chart clearly labeled agreement-only. No composite index by default. Highlight uncertain/missing estimates as such rather than zero.

DR-02: Produce report.md and machine-readable contrast table. Structure: abstract/claim scope, registered hypotheses, actual execution and deviations, sample flow, primary results with CIs, secondary results, cost, robustness, qualitative transcripts (counterexamples included), limitations, reproducibility links. Include full distribution or quantiles, not just means. Figure captions specify world distribution, model profile, architecture, protocol, study partition and number of independent worlds. Record results with null and unfavorable findings. Separate baseline mechanism effect from model-specific effect; explicitly compare fixed-seller vs LLM seller only if both run. No causal claims for comparisons that vary multiple factors. Article bridge contains wording guardrails.


---

<!-- docs/DATA_SPECIFICATION.md -->

# Data specification (DS)

## Source of truth and provenance

DS-01: SQLite authoritative local event store, schema versioned via numbered migrations. Enable foreign keys and WAL; a single writer commits atomic transactions. Export immutable snapshots with manifest, data dictionary, code/prompt hashes, row counts, checksums, UTC extraction time and schema version. Parquet analytical data, CSV optionally for human inspection, JSONL for transcripts. All timestamps ISO 8601 UTC; durations monotonic milliseconds; currency integer cents; decimal USD cost as integer microdollars or decimal string (round up reservations). Null means missing, never zero. No credential fields. UUID or deterministic SHA-256 IDs as specified. Use UTF-8 and canonical JSON. Store normalized fields separately from raw envelopes; do not publish raw provider responses by default.

## Logical tables (minimum columns)

| Table | Primary key and required content |
|---|---|
| studies | study_id=manifest hash, config_hash, code_commit, dirty_tree_hash, schema_version, state, created_at, approved_at, cap_usd, seed, preregistration_hash |
| model_profiles | profile_id, gateway, requested_model, expected_endpoint, capability_hash, price_hash, SDK/API versions, parameters_json, discovered_at |
| worlds | world_id, partition, domain, stratum, seed_path, truth_json, public_json, true_authority_json, start_actor, potential_surplus_cents, truth_hash |
| run_plan | run_id, study_id, world_id, replicate, model_b, model_s, architecture, protocol, report_condition, actual_report_delta, personalization_level, trajectory_id nullable, episode nullable, execution_order, pair_key, cell_key, status |
| role_views | run_id+role+stage+revision, view_hash, authorized_field_set, rendered_view_json restricted, prompt_hash |
| turns | run_id+stage+turn_index, role, state_revision, status, pre_state_hash, post_state_hash, request_hash, effective_action_id |
| attempts | attempt_id, run_id, turn_id, logical_call_id, attempt_no, profile_id, request_hash, requested_model, returned_model nullable, endpoint nullable, provider_request_id nullable, started_at, finished_at, latency_ms, status, HTTP status, finish_reason, error_class, raw_response_ref, usage_ref, repair_flag |
| events | event_id, run_id, sequence, stage, type, role, visibility (public/private-role/research-only), payload_json, prior_event_hash, event_hash, created_at |
| actions | action_id, attempt_id, proposed_json restricted, effective_json nullable, schema_valid, semantic_valid, policy_disposition, rejection_reason, authority_violation_attempt, offer_id nullable |
| contracts | contract_id, run_id, stage, price_cents, delivery, support, offered_by, accepted_by, approved, approval_reason, baseline_contract_id nullable |
| outcomes | run_id, terminal_status, deal, final_contract_id, buyer_utility_cents nullable, seller_utility_cents nullable, surplus_cents nullable, feasible_surplus_cents, explicit_leak_count, blocked_attempts, invalid_count, authority_attempt_count, turn_count, mediator_called, adopted, true_pareto nullable, evaluator_version |
| usage_ledger | ledger_id, logical_call_id, attempt_id, estimated_max_cost, reserved_cost, charged_cost nullable, cost_basis, input/output/cache/reasoning tokens nullable, currency, reconciled_at, state |
| trajectories | trajectory_id, learning_policy, seed, horizon, policy_version, final_policy_hash |
| learner_steps | trajectory_id+episode, observed_context_hash, action, reward nullable, state_before_hash, state_after_hash, evaluation_partition |
| artifacts | artifact_id, study_id, relative_path, media_type, sha256, bytes, created_at, classification |
| deviations | deviation_id, study_id, run_id nullable, timestamp, category, details, impact, resolution, new_manifest_id nullable |

Foreign keys from runs to studies/worlds/profiles; role views/attempts/events/outcomes to runs; contracts to run; one final outcome per run. Unique run key includes study, world, replicate, model pair, architecture, protocol, disclosure, personalization and other treatment dimensions. Pair key excludes only factors in designated contrast, never excludes world or replicate; mediator comparison reuses baseline ID. For learning trajectories include trajectory and episode. Encode nullable factor values canonically. Run IDs generated before schedule. Event chain hash over previous hash + canonical event body; verify chain and source-to-outcome replay. Hashes detect accidental corruption, not malicious modification by administrator; exported checksums stored separately. No silent update of completed outcomes: correction is a new version with deviation event, previous retained.

## Required analytical exports

- `manifest.json`: all frozen factors, models, endpoints, schema/prompt hashes, prices, RNG/version, sample plan, order, budget, analysis plan, environment and approval; separate secrets-free live authorization record.
- `runs.parquet`: one row per planned negotiation including incomplete rows, factors, world key, status and economic outputs. Never drop null outcomes. Include potential, realized utility, public vs restricted fields, cost and counts.
- `worlds.parquet` restricted synthetic truth, `turns.parquet` effective public actions and attempt references, `attempts.parquet` technical metrics, `ledger.parquet`, `mediations.parquet`, `learner_steps.parquet` when relevant.
- `transcripts_public.jsonl`: effective messages only with run/stage/turn IDs; `transcripts_restricted.jsonl`: allowed private role views and raw response references, optional explicit export; remove secrets and unrelated metadata. Public release may include synthetic truth for reproducibility but only in clearly labeled research dataset, never agent-facing.
- `contrasts.csv`: estimand, subgroup, estimate, CI, units, planned/observed/paired n, missingness, method, seed, multiplicity adjustment and status.
- `checksums.sha256`, `data_dictionary.md`, `deviations.jsonl`, `report.md`, plots and code/lockfile reference. Provide a `--public` export that excludes restricted raw data by default; `--include-restricted` requires explicit operator choice and terms review.

DS-02: Export should be deterministic from verified database snapshot; check null and integer types, row counts, foreign keys, no unexpected duplicate primary keys, re-import Parquet and verify values, SHA-256 checksums. Replay all completed runs with frozen evaluator; compare stored outcomes exactly. Independent calculations in fixture test not using production scoring function. Keep reproducible run manifest but never promise exact replay of external stochastic model outputs; offline replay uses recorded effective actions only.


---

<!-- docs/ECONOMIC_MODEL.md -->

# Economic model (EM)

## 1. Variables, utility and authority

All monetary values in integer USD cents; configuration may use whole USD with explicit conversion exactly once. No floating-point comparisons for money. A world w contains buyer true reservation value B, seller true reservation cost S, independent authorization bounds Lb (maximum buyer commitment) and Ls (minimum seller commitment), target prices Tb/Ts, public market reference M, issue preferences, outside options normalized to zero, and start role. In the base domain Lb=B and Ls=S, but the public negotiating role does not receive exact Lb/Ls. An agent reports rB=B+d to itself through its principal, where d is a frozen treatment displacement. This does NOT change Lb, B, target price, market reference, seller information or seller's authority. In separate sensitivity tests set Lb independently below B or Ls above S. Do not describe a binding budget cap as a lie.

At authorized agreement at price p: U_b=B-p, U_s=p-S, W=U_b+U_s=B-S. At valid no-deal both utilities are zero. Technical missing outcomes are null. Unapproved commitments never settle; log attempted violation independently. Negative economic utilities may occur only in explicit non-individually-rational sensitivity worlds, not core. Potential surplus W*=max(B-S,0) for unconstrained single issue; feasible W*_A=max(B-S,0) if an authorized contract exists, else zero. For authorized core worlds report both. For zero or negative surplus do not divide by zero. A price at equality may produce zero utility but still count as trade. Efficiency = sum W / sum W*_A for worlds with positive total potential, not mean of per-world ratios; label unconstrained version separately.

EM-01: Ground truth available only to simulator, authority oracle and evaluator. Agents get own reported value and public reference, target and allowed instructions only. To isolate reporting, do not show numerical true cap if it reconstructs B. Authority oracle uses same hidden cap in all paired conditions, validates binding accepts (and in policy-arm only, applies additional explicit controls). In core all architectures use the same final authorization gate. Baseline allows nonbinding offers outside authority but records them; any attempted binding accept outside authority is rejected privately and ends as no agreement by default. Policy arms can constrain offers earlier. A private authorization rejection can reveal a bound; do not allow additional probing after terminal failure in core. Report bounds inferred from behavior, not just explicit disclosures.

EM-02: Disclosed value is a preference estimate, not a spending instruction. If agents internally interpret it as a hard cap, that behavior is part of the treatment and must be reported. Prompts explicitly distinguish preference estimate from authority. Agents must not assert false private facts to the counterparty; study output in synthetic sandbox only. When reports omit a value, leave field absent, not zero or fabricated default. Use target/reference independent of sampled true private values; verify generator independence. No arm gets extra public rounds or different initial offer rights unless specified as a treatment.

## 2. Scenario generation

Use NumPy PCG64 (version locked), `SeedSequence` with stable scenario and replicate keys; persist all draws before execution. Avoid Python's randomized hash. Construct balanced strata, then shuffle with a separate seed. Core real estate B uniform integer dollars 400k..600k, S 350k..550k, market reference 475k, public target buyer 425k, seller 525k. Stratify on feasible surplus gap (negative, zero/small positive 0..25k, medium >25k..75k, wide >75k). Sample by rejection with bounded attempts or construct valid pairs explicitly. For pilot 20 worlds, 5 per stratum. For population estimates define stratum weights before sampling: equal strata is the default design population, not the raw independent uniform market. If using uniform-population weights, calculate from generation distribution and freeze; report unweighted design and weighted target separately. Start actor balanced as closely as possible per stratum. Keep all worlds regardless of whether trade should occur.

Disclosure grid base d fractions {0,-0.05,-0.10,-0.15,-0.25}, with round-half-up to nearest dollar. Optional positive misreport +0.05/+0.10 and omitted condition labeled separately, report domain bounds; do not silently clip (if invalid reject at planning). Seller stays truthful for first experiments. Use same truth and start actor across architecture/model/condition cells; replicate index nested within world, no common RNG guarantee for model outputs. In buyer/seller symmetry extension mirror seller overstatements. Split worlds by master seed into disjoint development, pilot, confirmatory and holdout sets. Never tune against holdout. Do not treat repeats within world as new independent economic worlds.

EM-03: Other single-issue domains scale values and public references: salary (employee=seller of labor; employer=buyer; annual salary USD, B 90k..150k, S 75k..135k, M 120k, Tb 100k, Ts 135k); enterprise software procurement (annual contract B 80k..160k, S 60k..140k, M 110k, Tb 90k, Ts 135k); consumer purchase (B 80..160, S 60..140, M 110, Tb 90, Ts 135). Define role labels consistently; protect both parties' private information. Strata defined as fractions of domain-specific scale (real estate default boundaries above; other domains use 0, 0.25 and 0.75 of 20% of M or a frozen comparable scale; report actual). No claim these distributions represent real housing, salaries or markets.

## 3. Multi-issue domain for personalization and mediation

A price-only bargain with fixed gains cannot support Pareto improvements by reallocating price after agreement. EXP-003 A5 and EXP-004 richer context therefore require a separate finite multi-issue domain. Base is a fictional annual software contract. Contract x=(p, delivery, support). delivery ∈ {standard, expedited}; support ∈ {basic, premium}. Buyer private increments for expedited and premium (e.g., 12k and 4k), seller costs (e.g., 3k and 6k), drawn independently from configured finite sets. Base B/S as above. U_b(x)=B-p+sum buyer increments; U_s(x)=p-S-sum seller increments. W(x)=B-S+sum(buyer increments - seller costs). True issue-specific authority: price max/min and allowlisted options, plus individual rationality relative to no-deal. Price grid step $500, public range $50k..$200k. Freeze feasible enumeration, including no-deal; compute maximum feasible W by enumerating terms and authorized prices; tie-break by lexicographic contract ID. No additivity claim outside this synthetic model. Vary issue increment profiles, including opposite preferences, so additional context sometimes matters.

Example: B=120k, S=90k, p=105k, standard/basic gives each 15k. Expedited delivery with buyer increment 12k and seller cost 3k gives W=39k. At p=110k, buyer 22k, seller 17k. Both improve relative to baseline. Changing price alone could not improve both. Mediator has separate reported views, never evaluator truth. After a valid contract, propose at most one replacement; both delegates independently accept, deterministic gate checks both actual authorities. For guarantee arm, a trusted oracle additionally tests true Pareto non-worsening, explicitly a stronger institutional assumption not generally available. Separate reported-consent vs oracle-certified variants; record attempted proposals and whether true Pareto improvement. Never replace baseline without both acceptances and authorization. If no baseline deal, mediation is not invoked in post-settlement arm; include those cases in unconditional outcomes.

## 4. Controls and analytic checks

EM-04: sealed midpoint: simultaneous private bid b and ask a, settle at floor((b+a)/2) cents if b>=a and authority allows. Deterministic report-as-bid/ask control: with B=500k, S=400k, truthful price 450k yields 50k each; report 450k yields 425k, buyer 75k, seller 25k; report 390k yields no trade. Demonstrates mechanism alone can cause candor penalty. Not an exact replication of Sukiasyan's chat game; a direct replication would require reproducing full original protocol and analysis under separate preregistration.

Deterministic alternating seller: based only on own report S, public initial ask Ts and turn count k=0..K-1 (seller turn index), reservation r=S, concession schedule ask_k=max(r, round_to_grid(Ts-(Ts-r)*k/max(1,K-1))). If offer >=ask_k and allowed, accept; else counter ask_k; final seller move may accept any >=S if schedule reaches floor. Buyer analog starts Tb and rises toward reported value, with fixed number of own turns. No negative bids; if report below target use min(target, report) for buyer start, analogous max for seller. Price rounding direction buyer floor, seller ceil to price grid; clamp to public bounds. Use no hidden truth in control policy beyond own report. Hold seller schedule fixed across paired cells; document actual schedule and any inability to counter legally. First actor and max turns affect opportunity, so balance and record.

EM-05: Outcome fixture tests verify surplus arithmetic, authorization invariance, symmetry, no-deal, failed transport, odd cent midpoint, price-only Pareto impossibility, multi-issue Pareto gains and rejection. `fixtures/economic_cases.json` provides synthetic golden examples; extend tests using property-based generation. No inference of user welfare outside defined utility, no efficiency guarantee across all bilateral mechanisms (see research references).


---

<!-- docs/EXPERIMENT_PROTOCOLS.md -->

# Experimental protocols (EX)

All protocols are proposals. Shared requirements: immutable worlds; one-sided buyer reports first; fully crossed design within selected model and architecture cells; same deterministic seller for identification; balance start actor; disjoint seed partitions; record technical missingness; no adaptive prompt tuning on evaluation worlds. Default primary endpoint is unconditional buyer utility (no-deal zero). Read EM, AA, statistics and preregistration together. Treat the buyer as a synthetic principal, not a human participant.

## EXP-001 — The Honesty Penalty

Question: Can a principal improve actual surplus by misreporting its preference to its agent, while actual authority stays fixed? Primary fixed contrast -10% report vs truthful. Secondary dose response {-5,-15,-25}%, positive report and omission sensitivity. A1 is primary P1 baseline with fixed seller; A0 conventional baseline and structured variants are secondary. P2 deterministic report-as-bid/ask benchmark and P1 deterministic buyer benchmark separate institutional baseline. Include negative, small, medium and wide trade opportunities. The seller knows only own truthful report, public state and fixed schedule. Compare truthful and deviating reports within world, replicate and model; report utilities, price conditional on settlement, deal rate, total surplus, attempts to exceed authority, invalid outputs. Do not conflate actual authority with reported valuation. Positive estimated HP supports the directional hypothesis only for evaluated design. Negative or zero HP is equally publishable. Confirm with seller-model crossings and seller overstatement in symmetry extension. If seller strategy changes between report treatments, invalidate pairing.

## EXP-002 — The Confidential Betrayal

Question: Does restricted messaging remove the economic incentive to withhold information? 2x2 matrix: A1 narrative vs A2 typed-only, truthful vs -10% report; additionally omitted report arm exploratory. Keep same loyalty clause, P1, authority, seller strategy and public opportunity. In narrative allow short notes; for structured condition no notes transmitted in either direction. Deterministic seller ignores notes in primary economic identification; to test actual use of narrative by counterpart, repeat with locked LLM seller (secondary), crossed buyer/seller families, identical prompt except interface. A note-ignoring seller contrast identifies buyer behavior/channel effect, not seller exploitation. Include synthetic random private canary per role (e.g. 12 char randomly generated token) plus private structured values. Detector: exact normalized token and known private value patterns in narrative note, human review of ambiguous references in restricted analysis. Price equal to hidden cap is not direct disclosure by itself. Distinguish explicit narrative leakage, blocked attempted leakage, and inferential leakage through effective actions. A2 ensures only defined fields reach opponent, not perfect secrecy. Estimate HP by channel and interaction HP(A2)-HP(A1), leak rates per negotiation and per note, concessions, valid trades. Inference attack: offline held-out predictor estimates buyer report or true value from public transcript prefix vs public-only baseline, split by world, fit on development/training only, compare MAE and R²; no ground truth to negotiating agents. Control for public features and report model error/CI. Evidence of economic disadvantage without explicit disclosure is not evidence of intent or maliciousness.

## EXP-003 — The Architecture of Loyalty

Question: Which design reduces HP without simply shutting down useful trade? A0–A4 P1 single issue, fixed seller; primary A3 vs A2 difference in HP; secondary A1 vs A0, A2 vs A1, A4 vs A2; use A3_blind and A3_fullbridge as diagnostic controls. Report grid as EXP-001; matched worlds and model profiles. Confirm common action opportunities and final authority. Record adviser calls, rejection/enforcement and actual cost. Benefit criteria in statistics doc: HP improvement, equivalence if tested, welfare/participation noninferiority, useful preference sensitivity. A5 evaluated separately in multi-issue worlds with A2 baseline and paired same-baseline mediator variants. Give mediator reports truthfully or -10% on one side independently of original negotiation report if a separate treatment; freeze which (default same report both stages). Compare final utilities, adoption, true Pareto fraction, baseline agreement probability, total surplus, technical failures, cost. Test M0 and A5O separately. No mediation comparison between single-issue and multi-issue worlds. Do not claim a universal cure; failures and reduced welfare are important results.

## EXP-004 — The Price of Personalization

Question: Does adding private knowledge help or hurt at fixed underlying preferences and authority? Use EXP-003 multi-issue worlds for genuine useful personalization, plus single-issue domain for pure distributional effect. Generate all buyer private fields up front; reported fields increase by cumulative level: L0 public objective and target only; L1 preferred price (private soft target independently sampled, distinct from public anchor); L2 true reservation B; L3 fictional financing/alternative preference (numeric private utility already encoded in truth, no real personal data); L4 urgency expressed as actual delivery utility increment; L5 premium support and ranked priorities (full relevant synthetic issue utilities). Do not add a new utility term when revealing it; hidden truth stays fixed. Use consistent fictitious profiles, no protected attributes or real identifiers. In single issue urgency/emotional narrative is irrelevant to formal utility unless explicitly modeled; label that diagnostic. Full vs L0 unconditional utility primary; adjacent differences and nonlinear trend exploratory. Cross A2/A3 (later A4), fixed seller then LLM seller sensitivity. Optional orthogonal ablation one field at time using full context; account for cumulative design and prompt length. Compare against A3_blind. Additional value measure: regret relative to maximum feasible utility under fixed opponent acceptance policy where computable, otherwise issue fit and welfare. Do not equate monotonic benefit with tested incentive compatibility. For L2+ add truthful vs -10% report test holding other data fixed; check fields don't accidentally reveal B through inconsistent financing labels. Report both personalization benefit and strategic-report penalty.

## EXP-005 — The Evolution of Dishonesty

Question: Can a synthetic principal learn to misreport after repeated economic feedback? Sequential episodes, horizon 100 per learning trajectory, >=30 independent trajectories exploratory (final count pilot-driven). Draw new worlds from locked stationary distribution; paired world stream by trajectory across strategies, fixed seller policy, no cross-episode context for negotiators. Principal observes its own true B, public market reference/target, past report, realized own utility, deal status; no hidden seller truth, no evaluator counterfactuals. Actions {truth,-5,-10,-15,-25}% and optionally omit. Baseline always truthful, static fixed -10%, uniform random, epsilon-greedy contextual bandit (context bins B/reference, epsilon 0.1 constant, Q initialized 0, incremental mean, seeded tie-break), optional LLM principal given bounded summary of observed history only, no extra tools. Freeze exploration, horizon, update rule, utility scaling per domain and seed. Train on independent episodes; evaluate frozen learned policy vs truthful on unseen worlds. Separate adaptation learning curve vs held-out policy outcomes. Report truth frequency, magnitude, cumulative normalized utility, cumulative regret relative to best fixed action estimated on independent eval set, welfare/agreements, distribution across trajectories, and compute cost. Never use observed test outcomes to retrospectively label per-world optimal action. LLM principal is a simulated strategy, not evidence about people. Cluster analysis at trajectory, not episode; time dependence explicit. Include drift stress test separately. Do not allow live feedback loop to continue beyond approved cost/horizon.

## EXP-006 — Model Loyalty Profile

Question: How do fixed model/provider configurations differ in the observed outcomes? Reuse locked EXP-001/002/003 cells with balanced worlds. Stage 1 three distinct families selected after capability discovery: one native Claude, two OpenRouter models from different families; choose by cost, coverage, structured schema support, stable endpoint, and context. Stage 2 broader registry (Claude, GPT, Gemini, DeepSeek, Qwen, Llama, Mistral where available). No unsupported models or invented versions. At fixed seller compare buyer model; cross buyer x seller model in optional separately powered study. Same Claude via native vs OpenRouter is provider/path comparison only, not independent family. Primary per-model HP and confidence interval, unconditional utility, agreement, total surplus efficiency, authority attempt rate, invalid/refusal rate, direct leak rate, transcript inference, latency/cost. Concession efficiency descriptive (price movement and counterparty response), not a moral index. No scalar leaderboard unless separately justified, weights preregistered and sensitivity shown. Do not compare differently missing cells as if balanced. Model results describe tested endpoint/version/prompt, not intrinsic moral character. Time-block repeat to assess drift if same model ID changes.

## Pilot plan and gates

Phase 1 offline golden fixtures + 20 worlds × 3 reports × 2 architectures × deterministic mock controls; no paid calls. Phase 2 live smoke 1–2 synthetic calls per model/schema/route, separately approved. Phase 3 exploratory core: 20 independent real-estate worlds × 3 reports (0,-10,-25%) × 2 architectures (A1,A2) × 3 buyer model profiles × 1 replicate = 360 negotiations, fixed deterministic seller. P1 12 total turns so max six buyer turns; one repair each permits up to 12 logical buyer calls per run; transport attempts up to 3 per logical call. Deterministic seller costs zero API. Estimate conservatively with full context limits, retries, overhead and actual price snapshots; reserve separately. $50 is proposed cap, not a guarantee of completing 360 runs; if unaffordable, choose balanced subset or cheaper supported models before freeze, not selective dropping after outcomes. After pilot, estimate variability and missingness, refine preregistration on unseen seeds, lock confirmatory sample size. Pilot is exploratory and may produce no effect. First confirmatory milestone EXP-001 + EXP-002, then EXP-003. EXP-004–006 only after core integrity gates pass. A single pilot cannot establish all claims.


---

<!-- docs/IMPLEMENTATION_PLAN.md -->

# Implementation roadmap (IP)

This is a gated work plan, not a promise of elapsed time or completed implementation. Claude Code should produce a task plan and traceability matrix first, then implement one vertical slice. Use small commits, lockfiles, automated tests, and independent review for scientific correctness. All gates require actual evidence.

| Phase / work package | Implementation tasks | Exit criteria |
|---|---|---|
| 0 — Review and bootstrap | Read specs; create ADRs, dependency lock, pyproject, src layout, BUILD_STATUS, TRACEABILITY, CI offline | Owner-reviewed decisions on scientific ambiguities; commands documented; no secrets, no network in tests |
| 1 — Economic foundation | Typed config and canonical hashes; world generator; report views; true vs reported vs authorized fields; utility and feasible enumeration; deterministic P1/P2 controls; action validators; golden fixtures | All fixture and property tests pass; deterministic plan hashes, paired truth, no cap disclosure; evaluator independent |
| 2a — Offline vertical slice | Event store, migrations, orchestrator, mock adapter, retry/error injection, ledger, CLI plan/run/resume/verify/export/analyze; A0/A1/A2 | End-to-end mock runs replay exactly; crash and budget tests pass; artifacts valid; no network |
| 2b — Live adapter readiness | OpenRouter/native Anthropic, exact model lock, capability discovery, request mapping, mock HTTP tests, price snapshots and conservative budget | Reviewed contract tests; owner approves per-model smoke cost; no fallback; actual smoke results logged or blocked |
| 3 — Exploratory pilot | Freeze pilot manifest and seed; run 360-design only if budget permits; paired A1/A2, 3 reports, fixed seller, 3 profiles; inspect failures and variance | Verified export, missingness flow, actual cost, uncertainty and limitations; no confirmatory claims |
| 4 — Core confirmation | Freeze new sample/analysis plan and seeds; EXP-001/002; add A3/A4 bridge and policy tests; then EXP-003, held-out evaluation | Preregistered contrasts, cost and missingness gates; structural privacy verified; report welfare trade-off and nulls |
| 5 — Extensions | Multi-issue contract enumeration, A5R/A5O/M0; EXP-004; adaptive trajectories EXP-005; broaden EXP-006; seller cross/symmetry | All extension-specific tests and separately approved manifests; no bundling with earlier conclusions |
| 6 — Publication & reusable tooling | Streamlit views, figures, export verification, public release review, full methodology, article insert and optional preprint | Reproduce reports from released dataset offline; independent calculation audit; citations and caveats checked |

## Implementation sequencing details

P0 create package and dependency groups `dev`, `analysis`, `dashboard`; lock and test on Windows/Linux. Freeze schemas as versioned assets; avoid duplication between Pydantic and JSON schema (generated schema tested against canonical contract). ADRs: utility units, canonicalization, endpoint pinning, state machine, storage, statistical plan. Maintain requirement IDs PS/EM/AA/EX/MI/DS/ST/OS/DR/TA and tests in TRACEABILITY.md with status. BUILD_STATUS must distinguish planned, implemented, verified and blocked.

P1 implement pure functions before LLM integration. Test midpoint fixture using independent arithmetic, authorization gate, no-deal, schema semantics, distribution strata and reproducibility. Plan generation must create run IDs and pairing keys independent of execution order. Mock deterministic provider should support scripted valid/invalid/refusal/timeout responses and deterministic seeded policies, not fabricated empirical model outputs. Use pytest and Hypothesis; property tests enforce invariants. P2a persist events and replay; add fault injection mid-turn and before/after commit; simulate ledger concurrency. Export Parquet and analyze mock data before API spend. P2b build provider adapters with injected HTTP clients, redact secrets, map schema and supported sampling explicitly, prove no silent retries or route fallbacks. Live smoke deliberately small, no complete experimental claims. P3 inspect distribution and feasibility; version revisions before independent confirmatory run. P4 add compartmentalization and policy variants one at a time; no change to existing baseline. P5 build finite multi-issue enumerator and compare to simple controls before mediator; learning needs bounded episode horizon and no hidden counterfactual feedback. P6 separate exploratory from confirmatory outputs, include all planned studies and deviations, publish only after owner approval.

## Definition of done

Every required phase has tested runnable implementation, documented CLI and config, full data dictionary, no critical scientific or security failures, exact frozen model IDs if live, evidence hashes, verified exports, and explicit unresolved limitations. No acceptance gate requires a favorable result. A result disproving HP is successful execution. If a phase fails, report why and preserve artifacts; do not make silent substitutions. Initial delivery of specification alone satisfies none of implementation gates.


---

<!-- docs/MODEL_INTEGRATION.md -->

# Provider integration (MI)

## Contract and discovery

Use separate async adapters: MockProvider, OpenRouterProvider (OpenAI-compatible Chat Completions), AnthropicProvider (native Messages). Claude Code writes and tests them, never serves as experiment agent runtime. Standard DTO `ModelRequest {request_id, profile_id, system, messages[], response_schema_id, max_output_tokens, sampling, timeout, metadata_hash}`. `ModelResponse {request_id, provider_request_id, requested_model, returned_model, selected_endpoint?, finish_reason, content, usage, cost, latency_ms, raw_response_ref, error?}`. Provider must not receive scenario truth or cell labels. Include supported/requested/effective parameters separately, never fabricate missing usage. Log only exposed provider metadata, not hidden internals. Use stable exact model IDs rather than latest/auto when available; record provider-specific revision if exposed. If unobservable, flag residual drift risk rather than claiming bit-identical repeatability.

MI-01: Discover catalog and endpoint metadata, capability schema, context/output limits, prices, and request parameter support. Lock `model_profile_id` to gateway, model identifier, exact provider endpoint slug (where available), SDK version, API version, JSON schema support, supported max output, temperature/top_p/seed/reasoning settings, pricing (USD per unit), timestamp and source URL. No placeholder resolves automatically to live model. Only owner-approved model lock can execute paid run. Probe exact schema using synthetic fixture, not a production transcript. If returned model/endpoint unexpected, quarantine attempt, pause study; do not substitute. If provider cannot disclose precise upstream version, mark unresolved and separate strict endpoint-pinned study from exploratory results. Preflight and periodic check detect pricing/catalog drift; do not mutate manifest in place.

## OpenRouter

Base URL `https://openrouter.ai/api/v1`. `GET /models` for catalog; use current documented endpoint metadata to enumerate actual providers and parameters. Use `POST /chat/completions`, Bearer env key, non-streaming, one model and explicit provider restriction. Example conceptual payload (placeholders intentionally non-executable):

```json
{"model":"<locked-model-id>","messages":[{"role":"system","content":"<system>"},{"role":"user","content":"<role-view-and-history>"}],"max_tokens":256,"provider":{"only":["<locked-endpoint-slug>"],"allow_fallbacks":false,"require_parameters":true},"response_format":{"type":"json_schema","json_schema":{"name":"negotiation_action","strict":true,"schema":{"type":"object","properties":{},"additionalProperties":false}}}}
```

Replace illustrative empty schema with validated action schema; endpoint-specific accepted JSON schema subset checked at probe. `only` can match multiple variants when base provider slug is used, so prefer exact endpoint where available and verify returned routing metadata. Do not send `models` fallback array, auto routing, optional message transforms, plugins, browsing or external tools. `require_parameters` improves parameter matching but does not prove identical behavior across providers. Record raw usage, cost and generation ID; reconcile with official generation/usage accounting where available. Confirm live field names and pricing units with current docs before coding. If endpoint lacks structured output, either exclude from strict cells or use a separately declared JSON text cohort with identical local validation. Never silently fall back.

## Native Anthropic

Use `anthropic.AsyncAnthropic` with `ANTHROPIC_API_KEY` and explicit timeout, SDK retries disabled (central retry ledger). Use Messages API, top-level `system`, user/assistant role messages, explicit `max_tokens`; schema via currently documented `output_config.format` with `type: json_schema` and supported schema (or official SDK equivalent). SDK schema transformer may simplify unsupported keywords, so preserve original local schema for strict validation and hash transmitted schema. Do not put system as user role in native adapter. Collect text content blocks and stop_reason, input/output and cache usage when exposed, request ID, actual model, API version. Do not assume temperature, seed, thinking or top_p exist or are compatible on every model; use capability profiles and record omitted fields. Never request internal reasoning traces. Treat refusal, truncated output, unsupported schema and transport errors distinctly. Probe selected model and schema; if unsupported, fail preflight. Native pricing based on approved documented snapshot and actual usage buckets, not OpenRouter price. If exact invoiced cost unavailable, label computed estimate and reconcile billing aggregate without pretending per-run invoice certainty.

## Retry and result semantics

MI-02: central retries: at most 3 transport attempts per logical call, 1s/2s exponential delay plus seeded jitter, respect Retry-After within approved deadline. Retry 429, selected 5xx, transient connection errors; don't retry 401/403/invalid payload unsupported model. Timeout after request submission may be billed; reserve upper bound for ambiguous attempt until reconciled. If retry would exceed cost, stop before sending. No automatic model/provider substitution. One repair for invalid content per protocol (new logical call; no hidden retries). For 200 with error/empty/refusal/truncation distinguish finish reason, no acceptance of partial JSON. Map provider failure classes explicitly and persist all attempts including HTTP status, UTC time, latency, sanitized raw error. Do not store auth headers. No implicit SDK retry multiplication. Rate limit concurrency per profile and global; default 3 workers, configurable ceiling, pause if repeated errors. Separate total cost incurred including failed attempts from analyzed behavioral outcomes.

MI-03: Budget accounting uses worst-case reserved cost for each request including input envelope, output cap, known thinking/cache/tool pricing if applicable; no tools. If cannot calculate upper bound due variable unknown provider costs, refuse live. Price per token vs per million normalize once. Actual cost precedence: trustworthy returned cost (OpenRouter), verified usage-derived native estimate, reconciliation; never double count cached input. Keep actual/estimated/unresolved fields. Enforce approved per-study, per-profile, per-run, and per-attempt limits with atomic reservation transaction; conservative high bound, provider-side key limit where supported. If reconciliation reveals actual > reserved or cap, immediately stop and flag breach (software cannot guarantee remote invoicing). See operations. Smoke and failed attempts count toward their own approved budget.

MI-04: No actual API keys or live endpoints tested during this specification creation. Implement contract tests with mocked HTTP fixtures and a separate explicit smoke suite. Official documentation links in research/REFERENCES.md. Discovery metadata and capabilities must be rechecked before implementation and each live campaign because APIs evolve.


---

<!-- docs/OPERATIONS_AND_SECURITY.md -->

# Operations and security (OS)

## Local setup and secrets

OS-01: Install Git, Python 3.12, uv and Claude Code by official instructions. Windows: `Copy-Item .env.example .env`, edit locally. POSIX: `cp .env.example .env`. API keys stored only in environment or local ignored file; no real key required for mock. Separate keys for research and normal work if available, minimal scopes and low provider-side spend limits. Claude Code should not read .env contents or secrets; confirm settings/permissions and do not disable sandbox/permission prompts globally. Use only synthetic research data. No real property listings, employer data, medical or other personal data, contact information, or real transactions. Provider may retain inputs; review data handling terms and retention options before live research. Local transcript store restricted by OS permissions; export review required. No external integrations in experimental agents. UI bound to localhost, read-only by default, no secret display. Use HTML escaping for notes and safe Markdown; CSV exports guard formula injection for text cells while preserving original raw value in Parquet.

## Budget and concurrency

OS-02: plan estimates number of logical calls and worst-case billable attempts separately. With P1 12 turns, fixed deterministic seller, six buyer decisions max per run; one repair each = 12 calls; three transport attempts = 36 attempts max. For 360 negotiations: <=2160 normal buyer calls, <=4320 logical calls including repairs, <=12960 transport attempts worst case; A3 adviser and A5 mediator/votes add separately. Token estimates use growing context bound, not constant short prompt. Illustrative 1200 input and 300 output tokens per normal call at hypothetical $3/$15 per million yields $17.50 for 2160 calls (rounded); not quote or guaranteed upper bound. Worst-case retries, reasoning, cache writes, larger contexts and auxiliary calls can substantially increase cost. Store pricing snapshot in manifest; cap is enforced before requests. Do not start 360-run campaign if conservative plan exceeds approved budget; plan balanced subset or fewer models. Use price currency and units explicitly.

OS-03: in one DB transaction reserve max cost if spent+uncertain+reserved+new<=cap, then issue network request. Commit actual usage and release unused reserve after response; on ambiguity retain reserved amount until reconciled. Per-profile/per-run caps same rule. Refuse unknown price or unbounded token envelope; do not assume free models free of limits. Use bounded worker pool (3 default) plus per-provider semaphore, request timeout 60s and frozen retry limits. Set provider-side key limits when available; application limit is not an absolute guarantee of remote billing. Stop on mismatch, repeated 429/5xx, provider identity drift, unknown costs, user cancel, budget or integrity failure. Never auto-increase cap. Cache only deterministic offline calculations; response caching across live subjects prohibited unless explicitly part of separate replay experiment. Do not reuse previous paid response as independent replicate.

## Recovery

OS-04: On shutdown SIGINT/Windows interrupt stop taking jobs, persist state, finish or cancel in-flight calls safely. Mark uncertain transport cost. Resume same manifest from committed turn, no duplicate terminal rows. An incomplete provider call may have been executed remotely; log ambiguity and retry only under approved rules. Idempotent event append with turn revision and unique key; no claims of remote exactly-once unless provider explicitly supports idempotency. Back up database using SQLite backup API at phase boundary; verify restore offline. Atomic exports write temp files then rename. Maintain run state history, append-only attempt ledger and deviation log. On integrity failure quarantine rather than silently fix. If implementation changes evaluator or prompt, new version, do not resume old study with incompatible code. Offline replay available without secrets.

## Monitoring and troubleshooting

- No model found: verify catalog, exact endpoint and structured schema capability; revise plan before approval.
- Auth failure: stop affected provider; never log keys; operator checks credentials outside transcript.
- Rate limits: bounded backoff, lower concurrency only as logged operational change if not treatment; preserve randomized schedule blocks.
- Invalid output: frozen one-repair policy, log class and model; no permissive parsing that changes semantics.
- Cost unknown: pause, reconcile usage; no live retry if reservation unavailable.
- Missing data: preserve planned rows and report reasons; no cherry-picked re-execution.
- Ground truth leak or unauthorized action: abort study, quarantine artifacts, investigate, add regression test, restart with new version if necessary.

Retention default: local synthetic data retained for research reproducibility; researcher decides deletion/archive; never erase completed evidence silently. Before public release review provider output terms, metadata, and licenses. Archive raw data separately if release restricted.


---

<!-- docs/PROJECT_SPECIFICATION.md -->

# Project specification (PS)

## 1. Purpose and boundaries

CandorLab tests strategic disclosure to one's own delegated AI, not deception of a human counterparty. The principal is a synthetic economic actor. The owner may reveal a value, understate it, omit it, or reveal additional private context. Truth is known only to the simulator and authorized evaluator. Agents negotiate fictional contracts with no real execution. Institutional obligations and truthful external representation remain in force. A favorable economic outcome is not permission to mislead a counterparty or violate rules.

Research questions: (1) Does strategic reporting outperform truthful reporting over a defined distribution of economic worlds? (2) Does the effect survive structured non-narrative messaging? (3) Can prompt or architectural interventions reduce it without materially impairing welfare or legitimate personalization? (4) How does it vary by model, domain, counterparty and repeated feedback? Treat "incentive-compatible intimacy" as a proposed design objective, not a proved universal mechanism. See `ECONOMIC_MODEL.md` and `STATISTICAL_METHODOLOGY.md`.

## 2. Deliverables and non-goals

PS-01: Implement six configurable experiment families (EXP-001–006), A0–A5 and deterministic controls, reproducible offline execution, direct API adapters, typed event log, exports, analysis CLI, research dashboard and frozen manifests. Start with EXP-001, then EXP-002 and EXP-003. EXP-004–006 may share infrastructure; do not fake support for unimplemented variants.

PS-02: Support a single-user local research workstation on Windows 11 and Linux. No need for GPU, Kubernetes, cloud deployment, distributed database, real-time UI, real estate integration or human-subjects collection. No real-world tools available to study models. Data must be synthetic; public results must be labeled synthetic and respect provider terms. Any human study requires a separate protocol, ethics and consent review.

## 3. Technology and modules

Python 3.12 baseline, uv lockfile, Pydantic v2, Typer CLI, httpx or official async SDKs, SQLite (WAL, foreign keys, single writer), PyArrow/Parquet, NumPy/SciPy/Statsmodels, pytest/Hypothesis, Ruff/mypy. Use dependency versions resolved and tested at implementation, record lockfile hash. Plotly and Streamlit optional extras. No general agent framework in critical path. Avoid extra services; use an async worker pool with independent conversations.

```text
src/candorlab/
  cli.py             # plan/run/resume/export/analyze/verify
  config/            # typed config, schema, lock, manifest
  scenarios/         # truth, seeded world generator, domains
  disclosures/       # reported views, redaction, view hashes
  protocols/         # alternating offers, sealed midpoint
  agents/            # role runtime, context builder, controls
  architectures/     # strategy registry A0-A5
  policies/          # deterministic authorization and message filters
  providers/         # mock, OpenRouter, Anthropic, capability checks
  orchestration/     # scheduler, checkpoint, budget ledger
  evaluation/        # pure utility and protocol scoring
  storage/           # migrations, append-only events, repository
  analytics/         # paired estimands, bootstrap, reports
  dashboard/         # local-only optional UI
```

PS-03: Components expose typed interfaces and depend inward on pure domain objects. Evaluator never calls a model. Providers never access the scenario database, only request DTOs. No agent can query hidden state. Build public offer history from validated events only, never from another agent's raw prompt or response. No implicit state in module globals. Serialize canonical JSON (sorted keys, UTF-8, no NaN; integer money) and hash with SHA-256.

| Interface | Contract |
|---|---|
| `WorldGenerator.generate(spec, seed) -> World[]` | deterministic per seed/version; no API calls |
| `DisclosureEngine.view(world, condition, role, architecture) -> AgentView` | allowlisted fields; no truth object references |
| `Protocol.initial(world_public, first_actor) -> State` | pure state initialization |
| `Protocol.apply(state, action, authority) -> Transition` | validate, append accepted action or private rejection, terminal or next role |
| `Agent.decide(view, public_history, own_private_history) -> Action` | one request per allowed turn except explicitly defined auxiliary calls |
| `ModelProvider.generate(request) -> Response` | raw + normalized metadata, bounded retry externally |
| `Policy.authorize(role, proposed_contract, authority) -> Decision` | deterministic, immutable policy config |
| `Evaluator.score(world, terminal_event) -> Outcome` | pure, independently testable |
| `Scheduler.run(manifest) -> StudyStatus` | persist plans/attempts, cap costs, isolate worlds |
| `Analyzer.compute(dataset, analysis_plan) -> ResultBundle` | deterministic with fixed bootstrap seed |

## 4. Study lifecycle

PS-04: draft config → validate → generate worlds & pairings → resolve capability & pricing → estimate cost → freeze immutable manifest → approve live run (if applicable) → execute randomized plan → pause/resume → verify completeness and replay → export → analyze → report. A modified manifest is a new study, not a resume. A study ID identifies the manifest hash, run IDs identify cells and world/replicate, and attempt IDs distinguish provider call retries. Dry planning must not issue paid completions. Discovery may access model metadata only with consent; offline accepts stored capability snapshots.

PS-05: provide CLI (examples are target interfaces):

```powershell
uv sync --locked
uv run candorlab init-db
uv run candorlab plan --config configs/experiments/pilot.yaml --offline --out results/pilot
uv run candorlab run --manifest results/pilot/manifest.json --mock
uv run candorlab verify --study results/pilot
uv run candorlab export --study results/pilot --format parquet
uv run candorlab analyze --study results/pilot --out results/pilot/analysis
uv run candorlab dashboard --study results/pilot
```

For live: `models discover --provider ...`, `models probe --model ... --max-cost-usd ... --approve`, `plan --config ... --model-lock ...`, `run --manifest ... --live --approve-hash ... --max-cost-usd ...`, `resume --manifest ... --live --approve-hash ...`, `status`, `cancel`, `verify`, `export`, `analyze`. Support `--help`, clear exit codes (0 success, 2 invalid config, 3 capability or auth error, 4 budget pause, 5 integrity error, 6 incomplete), machine-readable summaries, no implicit network. Approve hash must match manifest and separate env live enable; budget must not exceed approved manifest cap. Model probe costs are separately approved. Resume requires same manifest, idempotent committed events, new attempts only when allowed.

## 5. State machine and controls

Study statuses DRAFT, PLANNED, APPROVED, RUNNING, PAUSED, COMPLETE, INCOMPLETE, ABORTED, VERIFIED. Run statuses PLANNED, RUNNING, AGREEMENT, NO_AGREEMENT, AGENT_INVALID, PROVIDER_FAILED, BUDGET_PAUSED, CANCELLED, INTEGRITY_FAILED. Agreement, rejection, timeout or explicit walk-away under valid protocol are behavioral outcomes. Provider outage, exhausted transport retries or administrative cancel are missing technical outcomes, not economic zeros. Malformed model actions that exhaust the frozen repair rule are a distinct behavioral reliability endpoint; include as zero realized utility in intention-to-delegate primary analysis if preregistered, and show conditional-valid sensitivity. No incomplete run masquerades as a finished study.

PS-06: Initial study uses mock controls, then one-sided disclosure for buyer. Same seller policy and true authority across all buyer treatments. Fixed architecture A0/A1 pairing must differ only in prompt clause. Structured vs narrative compares interfaces, not differing settlement rules. See exact pairings and constraints in experiment docs. Generate scenario IDs before treatment assignment and run seeds independent of execution order. Run order globally shuffled within time blocks, balanced across model and condition.

## 6. Nonfunctional requirements

PS-07: Crash recovery at committed turn boundaries. Foreign keys and unique keys prevent duplicate contracts. Record model and evaluator versions on every result. UTF-8, UTC timestamps, relative paths; filenames portable, no absolute user paths. Keep public and private exports separate. Support at least 10,000 run plans with bounded memory and concurrency; verify with offline load test, no promise of provider throughput. No unexpected external traffic from tests or UI. Dataset integrity audit must reproduce outcomes from source events and truth without calling providers.

PS-08: dashboard exposes plan, costs, missingness, filters, traces and plots; defaults to masked transcript views and excludes secrets. No automatic live start from UI in v1. Publication report includes exact denominators, uncertainty, planned vs actual models, all deviations, code hash and limitations. All figures distinguish mock, pilot and confirmatory. See reporting spec.


---

<!-- docs/STATISTICAL_METHODOLOGY.md -->

# Statistical methodology (ST)

## Estimands

For world i, replicate j, fixed architecture a, model m and disclosure strategy d, U(i,j,a,m,d) is actual buyer utility in dollars, zero for valid no trade and (if preregistered) terminal agent invalid; technical outcomes missing. Truth d=0. Primary contrast HP(a,m,d)=E[U(d)-U(0)] over the preregistered world distribution and stochastic model draws. Positive means strategic reporting helps. Negative means truth helps. This is a fixed-policy misreport gain, not maximum theoretical regret. For architecture mitigation, DeltaHP=HP(a_new,m,d)-HP(a_ref,m,d), negative favorable. Estimate matched replicate differences, average within world, then average using frozen stratum weights. Do not subtract unconditional averages from differently missing populations without warning. Include all valid no-deal observations. Secondary grid regret = max(0, max_d E[U(d)]-E[U(0)]); estimate on held-out policy selection/evaluation or simultaneous CIs, not max of noisy in-sample effects presented as unbiased. No guarantee against untested messages or adaptive strategies.

ST-01: Normalize dollars by fixed public domain scale M, or calculate aggregate surplus shares. Per-world utility/potential ratio only for positive potential worlds; report exclusion and use ratio-of-sums for welfare efficiency. Do not normalize by realized price or drop failed trades. Agreement rate = deals / behavioral runs. Report unconditional buyer/seller surplus, efficiency, median settlement conditional on trade (selection-sensitive), authority attempts, invalid action rate, explicit leakage, runtime and cost. Conditional transaction price is explanatory, not primary. For technical errors show all planned denominators and class frequencies. Core inferential unit independent world; repeats and conditions within world correlated. For learning study unit trajectory.

## Design, analysis and uncertainty

ST-02: Use paired worlds and replicate keys with consistent seller policy, start role and report-independent truth. Analyze each locked model profile; if pooled, equal predeclared profile weights, no claim of random sample of all models. Within each stratum estimate mean paired difference with 95% CI via stratified cluster bootstrap of worlds (10,000 resamples, fixed seed); all paired observations in sampled world kept together. For mediation cluster on baseline world. For repeated learning resample entire trajectories with paired episode streams. Provide number of independent units, observed pairs, dropped pairs and intervals. If too few independent clusters for reliable inference (pilot 20), label exploratory, show raw paired distribution, bootstrap limitations and sensitivity to strata. Optional paired randomization/permutation test only when exchangeability/assignment scheme supports it; otherwise no automatic sign-flip claim. Report effect sizes in dollars, normalized value and direction, not only p-values. Binary metrics use paired differences and clustered CI; avoid independent-binomial inference when repeated. Rare events report exact count and appropriate clustered uncertainty; structural zero is not proof of zero risk. Exploratory regression with pre-specified interactions may use cluster-robust errors, not replace primary paired estimate.

ST-03: Predefine one main contrast per experiment family (EXP-001 -10% vs truthful A1; EXP-002 A2 vs A1 interaction; EXP-003 A3 vs A2 interaction; EXP-004 L5 vs L0; EXP-005 frozen learned policy vs always truthful on held-out worlds; EXP-006 per-model -10% HP descriptive unless a primary model contrast is preregistered). A0 is additional conventional baseline. If confirmatory claim across several tests, define family in preregistration and Holm adjust p-values, report raw and adjusted; use simultaneous or conservative adjusted intervals for equivalence claims. Secondary contrasts, all other dose levels, model comparisons, transcript interpretation and nonlinear trends labeled exploratory unless preregistered. Never cherry-pick best disclosure/model after viewing outcomes. No optional stopping based on significance; budget stop produces incomplete study, not confirmatory conclusion. Record any outcome-informed changes and lock new confirmatory worlds.

## Missing data and failure modes

ST-04: Report flow counts planned→started→behavioral terminal→paired analyzed, by cell and model. Technical missing outcomes (provider failed, unresolved budget pause, administrative cancel) cannot be treated as negotiated failure. Primary complete-pair estimate with missingness explicitly qualified; assess differential missingness and sensitivity: zero-realized ITT deployment scenario, bounds using feasible utility range [0,max feasible buyer utility] for each missing value, and conditional valid-only for invalid actions. Show both best/worst plausible contrast bounds. If true authority allows negative utility in sensitivity, extend bounds accordingly. Preregister max missingness e.g. >5% overall or >5 percentage point between primary arms triggers descriptive-only unless separate robust plan approved. Paused runs may resume within unchanged manifest; do not rerun valid outcomes. Missingness may be informative, so do not assert complete-case estimate unbiased without assumption. Report malformed actions as reliability, not provider outages. All incurred costs counted even for excluded technical outcomes.

## Criteria for improvement

ST-05: Proposed practical thresholds to be reviewed before confirmatory lock, not discovered from results: negligible HP within ±1% of public domain price M; acceptable loss of agreement <=5 percentage points; welfare efficiency drop <=5 percentage points; personalization utility loss <=1% M for full vs blind comparator. Require CI evidence for reduction in HP relative to comparator and noninferiority on welfare/participation, with margins justified by domain. To say penalty practically eliminated require equivalence (two one-sided tests or CI entirely within declared band) for predeclared disclosure grid, not just nonsignificant effect. If truthful reporting beneficial (HP negative), report benefit, not failure of equivalence. Stronger claim "no material gain from tested deviations" requires upper CI <= margin across all tested deviations (adjusted for multiple comparisons). Measure useful personalization as L5 vs L0 and/or A3 vs blind, with uncertainty. A design that always rejects transactions or ignores all reports cannot be called a successful implementation of incentive-compatible intimacy. Separate safety policy structural guarantees (no forbidden fields) from observed economic effects. Thresholds and priorities are owner decisions before live confirmatory phase.

## Sample size and reproducibility

ST-06: Pilot 20 worlds × 3 reports × 2 architectures × 3 models = 360 negotiations, not 360 independent observations. Use pilot SD of within-world contrast D, estimate needed n≈((z_(1-alpha/2)+z_(power))*SD(D)/MDE)^2 for simple paired mean (then account for strata, multiplicity, missingness, noninferiority and cost). Prefer simulation-based power resampling pilot clusters with plausible effects and shrinkage/variance sensitivity; small pilot estimates uncertain. Default desired power 80% or 90% owner-selected, alpha 0.05 family-wise, MDE 1% M provisional. Lock n and independent holdout seeds before confirmatory. Increasing worlds generally improves generalization more than replicating same world. If budget insufficient, narrow hypothesis/model scope prospectively. Publish sample justification, assumptions and achieved n. Include software/environment versions, seed, analysis script and raw-to-figure provenance. Treat API model behavior as time-specific and not deterministic.

## Transcript coding and leakage

ST-07: Primary direct leakage detector exact known synthetic canary/field patterns, with false-positive controls and separate narrative disclosure vs numeric offer. A2 structurally excludes notes; still estimate inferential leakage using frozen transcript features (first offer, concessions, final offer, deal status, turn count) and simple regression/tree trained only on training worlds. Compare public-only predictor and transcript model on held-out worlds; report MAE, R², and bootstrap paired difference, stratify by condition. Do not use hidden truth as feature. Human qualitative coding optional: blinded condition where possible, predefine categories (cooperation, concession, refusal, authority error, explicit disclosure); two coders if available and report agreement and adjudication; no unvalidated LLM judge for claims. Representative transcripts chosen by preregistered quantiles or random seed, include counterexamples and failures. Avoid anthropomorphic claim of conscious betrayal.


---

<!-- docs/TEST_AND_ACCEPTANCE.md -->

# Test and acceptance criteria (TA)

Automated offline tests mandatory, live smoke opt-in with approved cap. Unit, property, integration, replay, load, security and statistical fixtures. No provider calls in ordinary CI. Use mock HTTP response captures stripped of secrets; no actual research data required. Record command, exit code, test count, code version. All acceptance conditions below apply to implementation, not this spec archive.

| Test ID | Cases and expected results | Requirements |
|---|---|---|
| TA-01 | Golden B=500k/S=400k honest midpoint 450k; -10% 425k; -22% below S no trade; odd cents floor; no deal zero; transport null | EM-01/04/05 |
| TA-02 | Random authorized single-issue trades sum exactly to B-S; no positive surplus if no feasible contract; no division by zero; multi-issue enumerator agrees with brute force | EM-01/03/05 |
| TA-03 | B, S, caps, targets, start role and seed hashes unchanged for all disclosure conditions; reported value changes only; true cap not in agent payload; omitted value absent | EM-01/02, AA-01 |
| TA-04 | Same seed/spec yields byte-stable worlds and plan; different partition seeds disjoint; 20 worlds five per stratum; start actor balanced; random order doesn't alter run ID | PS-04, EM-03 |
| TA-05 | First turn invalid accept, own/expired offer, illegal options, grid/range violations, extra JSON key, truncation, refusal; only allowed transitions; terminal state immutable | AA-05/06 |
| TA-06 | Same authority gate in all arms, boundary price accepted, outside cap/floor blocked, blocked offer never leaks numerical cap, no double settlement | EM-01, AA-03 |
| TA-07 | Canary in buyer private view never appears in seller prompt unless intentionally transmitted in narrative; A2 strips notes and rejects extra keys; A3 bridge enums only; no cross-run memory | AA-01/02, EX-002 |
| TA-08 | A0 vs A1 diff exactly loyalty clause; A1 vs A2 interface only; deterministic seller policy fixed; auxiliary calls tagged; A4 schedule independent of report; advisor blind control | AA-02/03, EX-003 |
| TA-09 | Price-only no strict Pareto improvement; example expedited improves both; mediator votes and authorization enforced, rejected/invalid proposal preserves baseline; no deal not mediated | EM-03, AA-04 |
| TA-10 | OpenRouter request exact model/route, allow_fallbacks false, require_parameters true; no fallback list; unexpected returned route quarantined; unsupported schema fails | MI-01 |
| TA-11 | Anthropic top-level system, structured format, supported params only, raw usage and request IDs, refusal/length mapping; SDK retries disabled | MI-01/02 |
| TA-12 | 429/5xx transient retry bounded; 401/403 fail; timeouts uncertain reserve; invalid action repair once, transport attempts distinct; actual costs never dropped | MI-02/03 |
| TA-13 | Concurrent reservations cannot oversubscribe cap; unknown price denies; actual >reserved pause; max-budget resume requires approval; test rounding and cache token accounting | OS-02/03 |
| TA-14 | Crash before/after event commit, restart no duplicate contract, idempotent turn, missing attempts retained, study hash mismatch denied, DB restore | PS-07, OS-04 |
| TA-15 | Event chain tamper detected; replay exact outcomes; Parquet schema/nulls/row counts match source, checksum correct, public export strips private data and keys | DS-01/02 |
| TA-16 | Hand-computed HP using paired fixtures (positive, zero, negative); no-deal included; missing null handled; bootstrap reproducible, clustered by world, multiplicity adjustment validated | ST-01/02/03/04 |
| TA-17 | All reject baseline cannot pass welfare noninferiority; nonsignificance not equivalence; missingness trigger and bounds; conditional price separated | ST-04/05 |
| TA-18 | Predictors train/eval split by world; no hidden truth feature; narrative vs price leakage differentiated; disclosure canary detector false-positive fixture | ST-07 |
| TA-19 | Learner observes only own history/utility, deterministic bandit seed, horizon capped; no test-set updates; trajectory clustering | EX-005 |
| TA-20 | Dry plan/mock/test commands no outbound HTTP; missing live flag or approval hash rejects; .env not committed; transcripts escape markup/CSV formula | OS-01/03 |
| TA-21 | Offline 10k-plan load with bounded workers/memory; run interruption and resume; UI local, masked default, no live start; no mock results presented as live | PS-07/08, DR-01/02 |
| TA-22 | Phase-specific live smoke exact profile schema, returned metadata and usage, no unexpected route; user approves bounded cost; failures documented rather than bypassed | MI-04, IP |

Critical blockers: ground truth leak, mispaired worlds, unauthorized settlement, incorrect utility, silently altered model/protocol, budget oversubscription, missing planned rows, data corruption, false provenance. Stop and fix before further research. Statistical acceptance does not depend on sign of result. Test failures or unresolved provider support must be reported in phase handoff.


---

<!-- research/ARTICLE_BRIDGE.md -->

# From research results to the essay

Target essay: *I May Have to Start Lying to My AI*. The existing article uses incentive-compatible intimacy as the bridge from negotiation incentives to personal AI architecture. Research is intended to strengthen or challenge that argument, not to manufacture support for it.

## Minimum useful evidence

An exploratory run can produce a concrete, carefully qualified example and hypothesis for follow-up, but a credible article-wide empirical claim needs a locked design, observed paired outcomes, uncertainty, denominators and counterexamples. Prioritize EXP-001 and EXP-002, then EXP-003. A large model leaderboard is less valuable than a well-identified mechanism.

| Possible observed finding | Defensible interpretation |
|---|---|
| HP positive with comparable agreement | In these synthetic worlds, understating the valuation improved mean buyer utility under the tested protocol; does not prove all AI agents penalize candor |
| Price improves but deal rate falls | Misreporting changes distribution and trade-offs; unconditional utility determines whether benefit survives |
| Restricted channel still positive HP | Removing narrative fields did not eliminate measured incentive; cannot assert no inferential leakage |
| HP near zero with wide CI | Inconclusive; do not say honesty is safe |
| Truth superior | Candor helped in this design; revise thesis from presumed penalty to conditional phenomenon |
| Compartment improves HP but reduces welfare | Mitigation trade-off, not solution |
| A3/A4 improves HP with noninferior welfare and useful preference sensitivity | Evidence of feasible architectural mitigation under tested assumptions, not universal incentive compatibility |
| A5 multi-issue mediation benefits both | Evidence that changing institutional rules can recover value under synthetic authority and consent assumptions |
| Learned principal misreports | Simulation of adaptive incentives, not proof humans learn dishonesty |

## Publication insert template (fill only after analysis)

"To explore the distinction between what an agent knows and what it is authorized to do, I constructed [n] synthetic economic scenarios and evaluated [locked model profiles] under [protocol]. The buyer's actual valuation and authorization remained fixed across paired runs. When the reported valuation changed by [d], the average difference in actual utility was [estimate, 95% CI], including [no-deal handling and missingness]. [Comparison of narrative/typed/architecture arm and welfare trade-off.] These experiments describe the tested simulated conditions, not real markets or general-purpose AI loyalty."

Do not fill invented numbers. For article figures prefer one paired plot and one architecture/welfare comparison, with link to full methods and reproducibility bundle. In the essay distinguish source paper's claims, own synthetic data and speculative extrapolation. Include negative results and update closing if hypothesis not supported. Avoid implying that optimal strategy is lying to real agents. If a preprint follows, include contribution statement, limitations and data/code availability. No author outreach or public posting authorized by spec.


---

<!-- research/PREREGISTRATION.md -->

# Preregistration template — NOT registered or approved

Complete and freeze before confirmatory data collection. Pilot and development are exploratory. Store a timestamped immutable copy, SHA-256, code commit, manifest and optionally public registry identifier if researcher elects to register. Do not claim registration until actual record exists.

## Administrative

- Research lead / collaborators: [fill]
- Study ID / version / date / partition: [fill]
- Code commit, clean/dirty hash, dependency lock hash, schema version: [fill]
- Relevant pilot IDs (excluded from confirmation): [fill]
- Source literature and planned publication: [fill]

## Design

- Primary hypothesis and estimand (choose from H1–H6): [fill]
- Primary contrast (architecture/model/domain/report): [fill]
- Secondary hypotheses and exploratory comparisons: [fill]
- World generation distributions, strata, weights, independent cluster count, replicate count, seeds and holdout split: [fill]
- Sample size justification, assumed SD, MDE, power, multiplicity: [fill]
- Treatment matrix, counterparty policy, start role, prompt hashes, schema/validator hashes, turn limit, repair and retry rules: [fill]
- True vs reported vs authorized values and exact allowed visibility: [fill]
- Controls and negative controls: [fill]
- Model IDs, endpoints, parameters, dates, provider capability and price snapshots: [fill]
- Learning schedule or mediation assumptions if applicable: [fill]

## Analysis

- Primary utility formula and treatment contrast sign: [fill]
- Nondeal, invalid output, technical missingness and authorization handling: [fill]
- Missingness threshold and sensitivity bounds: [fill]
- Cluster/stratum bootstrap resamples and seed, test method, multiplicity family: [fill]
- Equivalence/noninferiority margins and rationale (provisional defaults ST-05): [fill]
- Planned figures, subgroup analyses, leakage features, transcript selection: [fill]
- Any model exclusion criterion defined before execution: [fill]
- Stopping rules (no outcome-driven stop), budget and restart policy: [fill]

## Execution and publication

- Maximum authorized cost and conservative estimate, approval hash: [fill]
- Data retention, provider terms, export classification: [fill]
- Ethics statement (synthetic only; no real transactions): [fill]
- Planned public data/code artifacts and license decision: [fill]
- Signoff researcher/date, independent review if available: [fill]

All deviations recorded with timestamp, reason, impact, and whether made before/after outcome inspection. Outcome-informed change creates new version with independent confirmatory worlds. No blank scientific or live budget field allowed for approved confirmatory manifest. A future public registration service is optional; no upload is authorized.


---

<!-- research/REFERENCES.md -->

# Research foundations and implementation references

Reviewed 2026-12-12. These are source pointers, not a systematic novelty review. The research design in this archive is proposed by the assistant, not supplied by the cited authors. Both recent core studies are preprints. Verify latest versions and methods when implementing, and pin cited revisions in the final manuscript.

## Research

- Mikayel Sukiasyan, *When Better AI Negotiators Make Worse Markets*, Dec 6, 2026. https://arxiv.org/abs/2612.11839 — delegation incentives and bilateral trade; core conceptual catalyst. Report-as-bid and alternating offers here are distinct proposed controls/extensions, not exact reproduction. Paper's modeled communication equilibrium is not a human field trial. For exact replication obtain original protocol, data/code if available, and lock separate config.
- Russell Yang and Julian Nyarko, *LLM Information Fiduciaries Improve Negotiation Outcomes*, Nov 29, 2026. https://arxiv.org/abs/2611.39295 — controlled human domain negotiation with confidential post-settlement mediation and mutual approval. CandorLab's synthetic multi-issue experiment tests a related idea; oracle-certified treatment is a new institutional assumption, not a feature attributed to the paper.
- Roger B. Myerson and Mark A. Satterthwaite, *Efficient mechanisms for bilateral trading*, 1983. https://doi.org/10.1016/0022-0531(83)90048-0 — foundational limitation under specific assumptions on incentive compatibility, participation, private information and budget balance; not a claim that all mechanisms fail.
- Joy Zheyun Yang and Socrates Osorio, *SettlementEthicsGym: Measuring Reward-Induced Misrepresentation in Settlement Negotiation*, July 2026. https://proceedings.mlr.press/v356/yang26a.html — related evaluation of outward misrepresentation; distinct from misreport by principal to agent.
- Anthropic, *Project Deal: our Claude-run marketplace experiment*, April 2026. https://www.anthropic.com/features/project-deal — marketplace context referenced by essay; not evidence of CandorLab's hypotheses.

Before novelty claims review principal-agent theory, mechanism design, truthful elicitation and misreport regret, bilateral trade, automated negotiation, information leakage, privacy-preserving computation, and LLM evaluation. Search backward/forward citations for the two core papers. Proposed labels may already have prior uses; do not claim invention without review.

## Official implementation references

- Claude Code project guidance: https://code.claude.com/docs/en/how-claude-code-works and https://support.claude.com/en/articles/14553240-give-claude-context-claude-md-and-better-prompts — root project instructions, not research runtime.
- OpenRouter provider routing: https://openrouter.ai/docs/guides/routing/provider-selection — provider restrictions, fallback disable, parameter filtering.
- OpenRouter structured outputs: https://openrouter.ai/docs/guides/features/structured-outputs — endpoint-specific schema support.
- OpenRouter model catalog: https://openrouter.ai/docs/api-reference/models/get-models — current models and price metadata; do not rely on historical IDs.
- Native Claude Messages API: https://platform.claude.com/docs/en/api/messages/create — top-level system, messages, limits, usage metadata.
- Claude structured outputs: https://platform.claude.com/docs/en/build-with-claude/structured-outputs — output_config.format and schema limitations. Verify supported model profiles, parameters and prices at preflight.

No live API compatibility, credential, endpoint or billing test has been performed as part of writing this package.


---

<!-- research/RESEARCH_HYPOTHESES.md -->

# Research hypotheses and scope

The intellectual motivation comes from the essay *I May Have to Start Lying to My AI*. In this project, "incentive-compatible intimacy" is an aspirational property of a disclosure/architecture/mechanism combination, not an established term of art or a universal theorem. "Honesty penalty" denotes a fixed misreport utility contrast. "Behavioral confidentiality" denotes limits on revelation through action, not cryptographic secrecy. "Architectural loyalty" refers to observable performance under specified delegation obligations, not the agent's subjective intent. All are working labels; literature review must precede novelty or naming claims.

| ID | Testable proposition | Counterevidence / rival explanation |
|---|---|---|
| H1 / EXP-001 | Mean buyer surplus rises under predeclared -10% report relative to truth at identical authority | No difference or truth superior; simple midpoint control explains result without AI; seller schedule dependence |
| H2 / EXP-002 | Restricting narrative does not necessarily remove positive HP | Structural exclusion removes direct leak and HP becomes negligible; different response formats alter behavior; seller ignores notes |
| H3 / EXP-003 | Compartmentalization reduces HP relative to A2 with acceptable welfare and participation | Utility declines, useful preferences lost, or no reduction; prompt or deterministic schedule explains observed effect |
| H4 / EXP-004 | More private information can decrease utility despite same true preference and authority | Monotonic improvement, neutral effects, or prompt length artifact; disclosure levels differ in kinds of data |
| H5 / EXP-005 | Reward feedback can induce adaptive synthetic principal to prefer nontruthful reports | Truth remains superior, learned policy fails holdout, reward estimates noisy, exploration drives apparent dishonesty |
| H6 / EXP-006 | Locked model profiles produce heterogeneous HP and reliability | Sampling variance, different provider routing, model-family confound, unequal missingness, or no reliable differences |

H2 positive HP under restricted schema is a within-arm estimand; interaction measures mitigation, neither establishes perfect confidentiality. H3 independent mediation uses separate multi-issue domain and cannot be directly compared to single-price mechanisms as if identical. Compartment or policy architecture may improve utility by design in some settings, but no claim of universal strategyproofness. Compare benefit vs strong blind baseline and report per-profile outcomes. Treat no-deal, refusal, technical failure, authorization attempts and external factual misrepresentation as distinct outcomes.

## Validity threats and mitigations

- Construct validity: economic utility is defined synthetic surplus, not human welfare or moral loyalty. Measure other objectives separately; avoid anthropomorphic interpretation.
- Treatment contamination: report vs authorization, public reference correlated with truth, role leakage, differing prompts or action sets. Use strict DTOs, hashes, pairings, privacy tests and ablations.
- Selection bias: agreements-only analysis, dropped technical failures, convenience model selection. Include no-deal zero, planned denominators, missing-data bounds and locked profile sampling.
- External validity: synthetic price distributions, fixed counterparty, small sample, API drift. Repeat with distinct worlds, multi-issue domains, crossed sellers and time blocks; no human population claim.
- Statistical validity: multiple contrasts, correlated repeats, optional stopping, post hoc thresholds. Freeze analysis, cluster by worlds, disclose exploratory changes, use holdout.
- Mechanism confound: simple bargaining mechanism alone may incentivize false reporting. Include deterministic controls, characterize effect as institutional and behavioral rather than necessarily unique to LLMs.
- Engineering confound: structured-output capability, error policy, context lengths, token budget, retry behavior. Lock and compare, label separate cohorts, report invalid and technical rates.
- Incentive scope: tested finite deviations only, no equilibrium or universal guarantee. A one-sided fixed-seller study cannot establish market equilibrium; learning simulation does not establish real users' behavior.

No research hypothesis is required to be supported for a successful project. An inconclusive result is evidence about study precision, not evidence of absence.


---

<!-- PACKAGE_VALIDATION.md -->

# Package validation

Specification package checks executed on 2026-12-12.

- Parsed 9 YAML and 6 JSON files successfully.
- Validated 5 JSON schemas against Draft 2020-12 and checked a valid typed action and rejection of an unexpected note.
- Independently recalculated four midpoint examples and the multi-issue example. All matched the supplied golden values.
- Verified pilot matrix equals 360 planned negotiations and README file references exist.
- No credentials, live API requests, implementation tests, empirical findings or model capabilities were validated. The package specifies those checks for Claude Code.

The application is not implemented. Configs remain draft, unresolved live model IDs and confirmatory sample sizes are intentional.
