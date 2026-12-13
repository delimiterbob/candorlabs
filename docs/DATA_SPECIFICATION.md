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
