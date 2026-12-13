# Requirements traceability

Maps each requirement to code and tests. `tests/test_spec_integrity.py` fails if a test named here does not
exist. Latest results are in `BUILD_STATUS.md`. Owner decisions (D-xx) are in `DECISIONS_REQUIRED.md`.

**Status**

- **VERIFIED**: implemented, and the named offline tests pass on Windows and Linux.
- **PARTIAL**: the part needed for Phases 1 and 2a is verified. The rest is named.
- **PENDING**: belongs to a later phase. Not started.
- **BLOCKED**: cannot proceed without something from the owner.

## Acceptance tests (TA)

| ID | Status | Tests | Gap |
|---|---|---|---|
| TA-01 | VERIFIED | `test_golden_midpoint`, `test_bid_equal_to_ask_trades`, `test_midpoint_respects_hidden_authority`, `test_attempts_stop_at_three_and_the_run_is_missing_not_zero`, `test_no_deal_is_zero`, `test_unusable_runs_have_no_utility` | |
| TA-02 | VERIFIED | `test_single_issue_utilities_sum_to_value_minus_cost`, `test_feasible_surplus_needs_an_authorised_price`, `test_multi_issue_enumeration_matches_brute_force` | |
| TA-03 | VERIFIED | `test_only_the_report_changes_between_treatments`, `test_true_value_is_absent_from_a_shifted_view`, `test_hidden_values_never_reach_a_buyer_with_a_shifted_report` | |
| TA-04 | VERIFIED | `test_worlds_are_reproducible_and_do_not_drift`, `test_partitions_are_disjoint`, `test_strata_bounds_and_start_balance`, `test_execution_order_does_not_change_run_ids`, `test_plan_is_byte_stable_across_processes` | Not run on Linux |
| TA-05 | VERIFIED | `test_malformed_output_is_rejected_by_the_typed_schema`, `test_fields_must_fit_the_action_type`, `test_the_parser_and_the_supplied_schema_agree`, `test_first_turn_cannot_accept`, `test_accept_must_name_the_current_opposing_offer`, `test_terms_outside_the_public_space_are_rejected`, `test_truncated_text_is_never_accepted_even_if_it_parses`, `test_terminal_states_accept_nothing_further`, `test_random_play_keeps_every_invariant` | |
| TA-06 | VERIFIED | `test_boundary_prices_are_allowed_and_one_dollar_beyond_is_not`, `test_offers_beyond_authority_are_allowed_but_never_settle`, `test_authority_decision_never_contains_a_number`, `test_accepting_beyond_ones_own_authority_is_an_attempt`, `test_model_never_sees_the_authority_gate_outcome` | |
| TA-07 | PARTIAL | `test_requests_hold_no_hidden_or_design_information`, `test_request_keys_are_the_supplied_role_view_keys`, `test_each_role_sees_its_own_values_and_not_the_other_sides`, `test_typed_channel_never_delivers_a_note`, `test_seller_view_is_identical_across_buyer_treatments`, `test_note_rules` | The A3 bridge is Phase 4 |
| TA-08 | PARTIAL | `test_a1_adds_exactly_the_loyalty_clause`, `test_a2_changes_only_the_reply_interface`, `test_prompts_are_the_supplied_text_and_the_approved_rules`, `test_arms_match_the_supplied_architecture_file`, `test_golden_schedules` | A3, A4 and the blind adviser are Phase 4 |
| TA-09 | PARTIAL | `test_price_alone_never_gives_a_pareto_improvement`, `test_golden_multi_issue_example` | The mediator is Phase 5 |
| TA-10 | PENDING | | Phase 2b, OpenRouter |
| TA-11 | PENDING | | Phase 2b, Anthropic |
| TA-12 | PARTIAL | `test_transient_failures_retry_and_then_succeed`, `test_permanent_failures_are_not_retried`, `test_slow_provider_times_out_and_keeps_its_reservation`, `test_one_repair_then_continue`, `test_second_invalid_reply_ends_the_run`, `test_error_mapping_table` | Mapping from real provider replies is Phase 2b |
| TA-13 | PARTIAL | `test_parallel_connections_cannot_oversubscribe_the_cap`, `test_cap_pauses_before_sending_and_resume_stays_paused`, `test_each_limit_blocks_on_its_own`, `test_cost_above_the_reservation_stops_the_study_until_acknowledged`, `test_cost_arithmetic_rounds_up_and_never_invents_usage` | Cache-token prices are Phase 2b |
| TA-14 | VERIFIED | `test_crash_at_every_commit_then_resume_gives_identical_evidence`, `test_paid_response_is_reused_after_a_crash`, `test_changed_code_cannot_resume_an_old_study`, `test_backup_restores_to_a_verifiable_study` | |
| TA-15 | VERIFIED | `test_untouched_study_verifies_completely`, `test_direct_edits_are_detected`, `test_missing_planned_rows_are_detected`, `test_export_matches_the_database_and_keeps_every_planned_run`, `test_public_export_holds_no_private_material`, `test_altered_export_is_refused` | |
| TA-16 | VERIFIED | `test_hand_computed_honesty_penalty`, `test_no_deal_counts_as_zero_not_as_missing`, `test_replicates_are_averaged_within_a_world`, `test_bootstrap_is_reproducible`, `test_holm_matches_a_worked_example` | |
| TA-17 | PARTIAL | `test_always_rejecting_cannot_pass_welfare_noninferiority`, `test_nonsignificance_is_not_equivalence`, `test_technical_failures_are_missing_and_bounded` | Price conditional on a deal is exported but has no table |
| TA-18 | PARTIAL | `test_private_code_is_found_despite_formatting`, `test_private_value_that_was_also_offered_is_ambiguous`, `test_no_false_positives` | Inference models are Phase 4 |
| TA-19 | PENDING | | Phase 5, learning agents |
| TA-20 | VERIFIED | `test_live_execution_is_always_refused`, `test_secrets_and_results_are_ignored_by_git`, `test_csv_text_cannot_become_a_formula`, `test_source_has_no_network_client` | Approval hashes arrive with live mode |
| TA-21 | PARTIAL | `test_ten_thousand_runs_with_interruptions`, `test_stop_request_pauses_between_turns_and_resumes`, `test_mock_results_are_labelled_everywhere` | No dashboard yet. Memory is not asserted |
| TA-22 | BLOCKED | | Live smoke test. Needs Phase 2b, D-10, D-11 and an approved budget |

## Project and architecture

| ID | Requirement | Status | Code | Tests or gap |
|---|---|---|---|---|
| PS-01 | Six experiment families, A0 to A5, controls, CLI, dashboard | PARTIAL | `architectures/registry.py`, `cli.py` | EXP-001 and EXP-002 designs with mocks, A0 to A2 and controls. `test_unsupported_configurations_fail_closed` |
| PS-02 | Local workstation, no real-world tools | VERIFIED | whole package | `test_source_has_no_network_client` |
| PS-03 | Pure domain, independent evaluator, no hidden access | VERIFIED | `domain/`, `evaluation/evaluator.py` | `test_evaluator_does_not_import_the_code_it_checks`, `test_deal_is_scored_against_the_truth`, `test_impossible_logs_are_refused` |
| PS-04 | Frozen manifest lifecycle | PARTIAL | `config/manifest.py` | `test_manifest_round_trip_and_tamper_detection`. Capability resolution and approval are Phase 2b |
| `configs/README.md` | Template merging, strict YAML, undecided values block planning | VERIFIED | `config/template.py` | `test_pilot_resolves_to_the_supplied_values`, `test_each_setting_lands_in_its_own_field`, `test_bad_templates_are_refused`, `test_confirmatory_templates_stay_blocked_until_decided`, `test_unimplemented_experiments_fail_even_when_decided`, `test_a_profile_without_a_stand_in_is_not_replaced_silently` |
| `schemas/README.md` | Supplied action schemas and their semantic rules | PARTIAL | `protocols/actions.py`, `config/assets.py` | `test_supplied_schemas_match_the_code_and_differ_only_by_the_note`, `test_a_changed_schema_file_is_refused`. Advice, mediator and vote schemas are Phases 4 and 5 |
| PS-05 | CLI and exit codes | VERIFIED | `cli.py` | `test_documented_workflow_end_to_end`, `test_exit_codes`, `test_budget_pause_and_incomplete_have_their_own_codes` |
| PS-06 | Pure treatment contrasts | PARTIAL | `prompts/`, `agents/context.py` | `test_a1_adds_exactly_the_loyalty_clause`, `test_an_edited_prompt_is_labelled_and_a_broken_one_is_refused`. Rules text is D-14 |
| PS-07 | Crash recovery, uniqueness, versions | VERIFIED | `orchestration/`, `storage/` | `test_crash_at_every_commit_then_resume_gives_identical_evidence`, `test_database_refuses_to_alter_or_duplicate_evidence` |
| PS-08 | Dashboard | PENDING | | Phase 6 |
| AA-01 | Message separation, counterpart text is data | VERIFIED | `agents/context.py` | `test_counterpart_text_stays_inside_the_data_message`, `test_prompts_do_not_reveal_the_experiment` |
| AA-02 | A3 adviser | PENDING | | Phase 4. See D-08 |
| AA-03 | A4 precommitment | PENDING | | Phase 4. See D-09 |
| AA-04 | A5 mediator | PENDING | | Phase 5 |
| AA-05 | 12-turn P1, one repair, closed action set | VERIFIED | `protocols/alternating.py`, `protocols/actions.py` | `test_twelfth_offer_times_out`, `test_acceptance_is_possible_on_the_twelfth_turn`, `test_repair_message_reveals_only_a_generic_category` |
| AA-06 | P2 sealed midpoint | PARTIAL | `protocols/midpoint.py` | `test_golden_midpoint`. Controls only. Model bids and the chat variant come later |

## Economics and experiments

| ID | Requirement | Status | Code | Tests or gap |
|---|---|---|---|---|
| EM-01 | Truth, report, target and authority are separate | VERIFIED | `domain/models.py`, `disclosures/engine.py` | `test_only_the_report_changes_between_treatments` |
| EM-02 | A report is a preference estimate, not an instruction | VERIFIED | `prompts/BASE_SYSTEM.md` | `test_report_rounds_half_up_to_whole_dollars`, `test_prompts_are_the_supplied_text_and_the_approved_rules` |
| EM-03 | Other domains and multi-issue worlds | PARTIAL | `configs/domains.yaml`, `domain/economics.py` | `test_multi_issue_enumeration_matches_brute_force`. Multi-issue studies are Phase 5 |
| EM-04 | Midpoint rule and fixed negotiators | VERIFIED | `protocols/midpoint.py`, `agents/controls.py` | `test_golden_midpoint`, `test_golden_schedules`, `test_schedule_is_monotone_exact_and_never_passes_the_report` |
| D-14 | One rules text, the same in every arm, true to the code | VERIFIED | `prompts/NEGOTIATION_RULES.md`, `config/assets.py` | `test_every_statement_in_the_rules_is_true`, `test_every_field_the_rules_name_is_sent`, `test_prompts_are_the_supplied_text_and_the_approved_rules` |
| D-03 | Buyer target that fits the report | VERIFIED | `configs/domains.yaml` | `test_no_brief_is_contradictory_at_ten_percent`, `test_frozen_world_uses_the_supplied_price_range` |
| D-04 | Second seller that stops halfway | VERIFIED | `agents/controls.py` | `test_the_firm_seller_is_played_and_verified`, `test_the_firm_seller_never_goes_below_its_cost_and_leaves_the_buyer_rule_alone`, `test_approved_decisions_are_in_the_configs` |
| EM-05 | Outcome fixtures | VERIFIED | `fixtures/economic_cases.json` | `test_golden_midpoint`, `test_golden_multi_issue_example`, `test_unusable_runs_have_no_utility` |
| EXP-001 | Honesty penalty | PARTIAL | `analytics/analyze.py` | `test_hand_computed_honesty_penalty`. Mock data only |
| EXP-002 | Confidential betrayal | PARTIAL | `analytics/analyze.py`, `evaluation/leakage.py` | `test_interaction_is_a_difference_of_paired_differences`, `test_two_primary_contrasts_are_both_marked` (D-06). LLM seller pending |
| EXP-003 to EXP-006 | Later experiments | PENDING | | Phases 4 and 5 |

## Models, data, statistics, operations, reporting

| ID | Requirement | Status | Code | Tests or gap |
|---|---|---|---|---|
| MI-01 | Adapters, model lock, capability discovery | PENDING | `providers/base.py` defines the interface | Phase 2b |
| MI-02 | Central retries, repair and refusal rules | VERIFIED | `orchestration/gateway.py` | `test_backoff_is_frozen_bounded_and_respects_retry_after`, `test_refusal_rule_is_frozen_in_the_manifest` |
| MI-03 | Worst-case reservation | VERIFIED | `orchestration/ledger.py` | `test_every_request_stays_inside_the_planned_worst_case`, `test_reservation_bound_covers_any_tokenizer`, `test_unknown_usage_keeps_the_full_reservation` |
| MI-04 | Contract tests and separate smoke suite | PENDING | | Phase 2b |
| DS-01 | Event store, hash chain, migrations | VERIFIED | `storage/` | `test_direct_edits_are_detected`, `test_missing_or_newer_database_is_refused` |
| DS-02 | Deterministic, checked exports and replay | VERIFIED | `analytics/export.py`, `evaluation/verify.py` | `test_export_is_deterministic_and_older_versions_are_kept`, `test_every_export_column_is_documented` |
| ST-01 | Paired effects, ratio of sums | VERIFIED | `analytics/estimands.py` | `test_efficiency_is_a_ratio_of_sums` |
| ST-02 | World-clustered, stratified intervals | VERIFIED | `analytics/estimands.py` | `test_interval_coverage_on_simulated_data`, `test_small_strata_make_the_bootstrap_narrower_than_the_t_interval`. `test_the_t_interval_decides_and_the_bootstrap_only_fills_in` (D-12) |
| ST-03 | Main contrasts and multiplicity | PARTIAL | `analytics/analyze.py` | `test_only_the_contrast_named_by_the_template_is_primary`, `test_holm_matches_a_worked_example`. Holm is not applied to mock or exploratory output. Family pending |
| ST-04 | Flow, missingness, bounds | VERIFIED | `analytics/analyze.py` | `test_technical_failures_are_missing_and_bounded`, `test_agent_invalid_follows_the_declared_rule`, `test_unusable_replies_are_reported_both_ways` (D-07). Triggers are provisional |
| ST-05 | Equivalence and noninferiority | PARTIAL | `analytics/estimands.py` | `test_noninferiority_and_the_stronger_no_gain_claim`. Thresholds are provisional |
| ST-06 | Sample size and power | PENDING | | Phase 3, needs pilot variance |
| ST-07 | Leakage measures | PARTIAL | `evaluation/leakage.py` | `test_private_values_are_found_in_common_formats`, `test_only_the_buyers_own_notes_count_as_disclosure`. Inference models are Phase 4 |
| OS-01 | Secrets stay local | PARTIAL | `.gitignore`, `.env.example` | `test_stored_attempts_contain_no_credentials`. No key handling exists yet |
| OS-02 | Cost estimate before running | VERIFIED | `orchestration/planner.py` | `test_pilot_shape_matches_the_specified_call_counts`. Rule for exceeding the cap is D-11 |
| OS-03 | Transactional reservation | VERIFIED | `orchestration/ledger.py` | `test_parallel_connections_cannot_oversubscribe_the_cap` |
| OS-04 | Interrupt, resume, backup | VERIFIED | `orchestration/scheduler.py` | `test_runs_start_in_the_planned_random_order`, `test_stop_request_pauses_between_turns_and_resumes`, `test_cancel_keeps_finished_evidence_and_blocks_resume`, `test_only_one_process_may_run_a_study` |
| DR-01 | Core figures | PENDING | | Phase 6 |
| DR-02 | Generated report and contrast table | PARTIAL | `analytics/analyze.py` | `test_analysis_is_reproducible_from_the_export_alone`. Cost, hypotheses, transcripts and distributions pending |
