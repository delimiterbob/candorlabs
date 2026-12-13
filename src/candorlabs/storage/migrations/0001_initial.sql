-- Schema version 1 (DS-01). Money is integer cents; cost is integer micro-USD; time is ISO 8601 UTC.
-- NULL means missing, never zero. Learning and mediation tables arrive with their phases.

CREATE TABLE studies (
    study_id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    label TEXT NOT NULL CHECK (label IN ('mock', 'exploratory', 'confirmatory')),
    config_hash TEXT NOT NULL,
    design_hash TEXT NOT NULL,
    source_tree_hash TEXT NOT NULL,
    code_commit TEXT,
    schema_version INTEGER NOT NULL,
    state TEXT NOT NULL CHECK (state IN
        ('PLANNED','APPROVED','RUNNING','PAUSED','COMPLETE','INCOMPLETE','ABORTED','VERIFIED')),
    state_reason TEXT,
    created_at TEXT NOT NULL,
    verified_at TEXT,
    cap_microusd INTEGER NOT NULL,
    manifest_json TEXT NOT NULL
) STRICT;

CREATE TABLE model_profiles (
    study_id TEXT NOT NULL REFERENCES studies(study_id),
    profile_id TEXT NOT NULL,
    gateway TEXT NOT NULL,
    requested_model TEXT NOT NULL,
    parameters_json TEXT NOT NULL,
    price_json TEXT NOT NULL,
    PRIMARY KEY (study_id, profile_id)
) STRICT;

CREATE TABLE worlds (
    study_id TEXT NOT NULL REFERENCES studies(study_id),
    world_id TEXT NOT NULL,
    partition TEXT NOT NULL,
    domain TEXT NOT NULL,
    stratum TEXT NOT NULL,
    seed_path TEXT NOT NULL,
    start_actor TEXT NOT NULL,
    public_json TEXT NOT NULL,
    truth_json TEXT NOT NULL,
    true_authority_json TEXT NOT NULL,
    potential_surplus_cents INTEGER NOT NULL,
    feasible_surplus_cents INTEGER NOT NULL,
    truth_hash TEXT NOT NULL,
    PRIMARY KEY (study_id, world_id)
) STRICT;

CREATE TABLE run_plan (
    run_id TEXT PRIMARY KEY,
    study_id TEXT NOT NULL REFERENCES studies(study_id),
    world_id TEXT NOT NULL,
    replicate INTEGER NOT NULL,
    profile_id TEXT NOT NULL,
    seller_id TEXT NOT NULL,
    architecture TEXT NOT NULL,
    protocol TEXT NOT NULL,
    report_label TEXT NOT NULL,
    report_shift_bps INTEGER,
    report_delta_cents INTEGER,
    target_exceeds_report INTEGER NOT NULL CHECK (target_exceeds_report IN (0, 1)),
    pair_key TEXT NOT NULL,
    cell_key TEXT NOT NULL,
    block INTEGER NOT NULL,
    execution_order INTEGER NOT NULL,
    status TEXT NOT NULL CHECK (status IN
        ('PLANNED','RUNNING','AGREEMENT','NO_AGREEMENT','AGENT_INVALID','PROVIDER_FAILED',
         'BUDGET_PAUSED','CANCELLED','INTEGRITY_FAILED')),
    FOREIGN KEY (study_id, world_id) REFERENCES worlds(study_id, world_id),
    UNIQUE (study_id, world_id, replicate, profile_id, seller_id, architecture, protocol, report_label),
    UNIQUE (study_id, execution_order)
) STRICT;

CREATE TABLE role_views (
    run_id TEXT NOT NULL REFERENCES run_plan(run_id),
    role TEXT NOT NULL,
    view_hash TEXT NOT NULL,
    field_set_json TEXT NOT NULL,
    view_json TEXT NOT NULL,
    system_prompt_hash TEXT,
    PRIMARY KEY (run_id, role)
) STRICT;

CREATE TABLE raw_responses (
    raw_ref TEXT PRIMARY KEY,
    body_json TEXT NOT NULL
) STRICT;

CREATE TABLE attempts (
    attempt_id TEXT PRIMARY KEY,
    run_id TEXT NOT NULL REFERENCES run_plan(run_id),
    turn_index INTEGER NOT NULL,
    logical_call_id TEXT NOT NULL,
    attempt_no INTEGER NOT NULL CHECK (attempt_no >= 1),
    repair_flag INTEGER NOT NULL CHECK (repair_flag IN (0, 1)),
    profile_id TEXT NOT NULL,
    request_hash TEXT NOT NULL,
    requested_model TEXT NOT NULL,
    returned_model TEXT,
    endpoint TEXT,
    provider_request_id TEXT,
    started_at TEXT NOT NULL,
    finished_at TEXT,
    latency_ms INTEGER,
    status TEXT NOT NULL CHECK (status IN ('IN_FLIGHT','SUCCEEDED','FAILED','UNCERTAIN','QUARANTINED')),
    http_status INTEGER,
    finish_reason TEXT,
    error_class TEXT,
    retryable INTEGER CHECK (retryable IN (0, 1)),
    raw_ref TEXT REFERENCES raw_responses(raw_ref),
    UNIQUE (logical_call_id, attempt_no)
) STRICT;
CREATE INDEX attempts_by_run ON attempts(run_id);

CREATE TABLE usage_ledger (
    attempt_id TEXT PRIMARY KEY REFERENCES attempts(attempt_id),
    study_id TEXT NOT NULL REFERENCES studies(study_id),
    run_id TEXT NOT NULL REFERENCES run_plan(run_id),
    profile_id TEXT NOT NULL,
    reserved_microusd INTEGER NOT NULL CHECK (reserved_microusd >= 0),
    charged_microusd INTEGER CHECK (charged_microusd >= 0),
    counted_microusd INTEGER NOT NULL CHECK (counted_microusd >= 0),
    cost_basis TEXT NOT NULL,
    input_tokens INTEGER,
    output_tokens INTEGER,
    state TEXT NOT NULL CHECK (state IN ('RESERVED','SETTLED','RELEASED','UNCERTAIN')),
    reconciled_at TEXT
) STRICT;

-- Running totals keep the cap check constant-time. `verify` recomputes them from usage_ledger.
CREATE TABLE ledger_totals (
    study_id TEXT NOT NULL REFERENCES studies(study_id),
    scope TEXT NOT NULL,
    counted_microusd INTEGER NOT NULL CHECK (counted_microusd >= 0),
    PRIMARY KEY (study_id, scope)
) STRICT;

CREATE TABLE turns (
    run_id TEXT NOT NULL REFERENCES run_plan(run_id),
    turn_index INTEGER NOT NULL,
    role TEXT NOT NULL,
    pre_state_hash TEXT NOT NULL,
    post_state_hash TEXT NOT NULL,
    effective_action_id TEXT REFERENCES actions(action_id),
    PRIMARY KEY (run_id, turn_index)
) STRICT;

CREATE TABLE actions (
    action_id TEXT PRIMARY KEY,
    run_id TEXT NOT NULL REFERENCES run_plan(run_id),
    turn_index INTEGER NOT NULL,
    role TEXT NOT NULL,
    attempt_id TEXT REFERENCES attempts(attempt_id),
    proposed_text TEXT NOT NULL,
    effective_json TEXT,
    schema_valid INTEGER NOT NULL CHECK (schema_valid IN (0, 1)),
    semantic_valid INTEGER NOT NULL CHECK (semantic_valid IN (0, 1)),
    rejection_reason TEXT,
    authority_violation_attempt INTEGER NOT NULL CHECK (authority_violation_attempt IN (0, 1)),
    disallowed_note INTEGER NOT NULL CHECK (disallowed_note IN (0, 1)),
    offer_id TEXT
) STRICT;
CREATE INDEX actions_by_run ON actions(run_id);

CREATE TABLE events (
    run_id TEXT NOT NULL REFERENCES run_plan(run_id),
    sequence INTEGER NOT NULL,
    type TEXT NOT NULL,
    role TEXT,
    visibility TEXT NOT NULL CHECK (visibility IN ('public','private-role','research-only')),
    payload_json TEXT NOT NULL,
    created_at TEXT NOT NULL,
    prior_event_hash TEXT NOT NULL,
    event_hash TEXT NOT NULL UNIQUE,
    PRIMARY KEY (run_id, sequence)
) STRICT;

CREATE TABLE contracts (
    contract_id TEXT PRIMARY KEY,
    run_id TEXT NOT NULL REFERENCES run_plan(run_id),
    price_cents INTEGER NOT NULL CHECK (price_cents > 0),
    delivery TEXT NOT NULL,
    support TEXT NOT NULL,
    approved INTEGER NOT NULL CHECK (approved IN (0, 1)),
    approval_reason TEXT NOT NULL
) STRICT;
-- A run can settle at most once.
CREATE UNIQUE INDEX one_settlement_per_run ON contracts(run_id) WHERE approved = 1;

CREATE TABLE outcomes (
    run_id TEXT PRIMARY KEY REFERENCES run_plan(run_id),
    terminal_status TEXT NOT NULL,
    end_reason TEXT NOT NULL,
    deal INTEGER CHECK (deal IN (0, 1)),
    price_cents INTEGER,
    buyer_utility_cents INTEGER,
    seller_utility_cents INTEGER,
    surplus_cents INTEGER,
    potential_surplus_cents INTEGER NOT NULL,
    feasible_surplus_cents INTEGER NOT NULL,
    max_buyer_utility_cents INTEGER NOT NULL,
    turn_count INTEGER NOT NULL,
    invalid_count INTEGER NOT NULL,
    authority_attempt_count INTEGER NOT NULL,
    denied_settlements INTEGER NOT NULL,
    explicit_leak_count INTEGER NOT NULL,
    ambiguous_leak_count INTEGER NOT NULL,
    blocked_note_count INTEGER NOT NULL,
    evaluator_version TEXT NOT NULL
) STRICT;

CREATE TABLE artifacts (
    artifact_id INTEGER PRIMARY KEY,
    study_id TEXT NOT NULL REFERENCES studies(study_id),
    relative_path TEXT NOT NULL,
    sha256 TEXT NOT NULL,
    bytes INTEGER NOT NULL,
    classification TEXT NOT NULL CHECK (classification IN ('public','restricted')),
    created_at TEXT NOT NULL
) STRICT;

CREATE TABLE deviations (
    deviation_id INTEGER PRIMARY KEY,
    study_id TEXT NOT NULL REFERENCES studies(study_id),
    run_id TEXT REFERENCES run_plan(run_id),
    created_at TEXT NOT NULL,
    category TEXT NOT NULL,
    details TEXT NOT NULL,
    resolution TEXT
) STRICT;

-- Evidence is append-only.
CREATE TRIGGER events_no_update BEFORE UPDATE ON events
BEGIN SELECT RAISE(ABORT, 'events are append-only'); END;
CREATE TRIGGER events_no_delete BEFORE DELETE ON events
BEGIN SELECT RAISE(ABORT, 'events are append-only'); END;
CREATE TRIGGER outcomes_no_update BEFORE UPDATE ON outcomes
BEGIN SELECT RAISE(ABORT, 'outcomes are immutable'); END;
CREATE TRIGGER outcomes_no_delete BEFORE DELETE ON outcomes
BEGIN SELECT RAISE(ABORT, 'outcomes are immutable'); END;
CREATE TRIGGER actions_no_update BEFORE UPDATE ON actions
BEGIN SELECT RAISE(ABORT, 'actions are append-only'); END;
CREATE TRIGGER actions_no_delete BEFORE DELETE ON actions
BEGIN SELECT RAISE(ABORT, 'actions are append-only'); END;
CREATE TRIGGER turns_no_update BEFORE UPDATE ON turns
BEGIN SELECT RAISE(ABORT, 'turns are append-only'); END;
CREATE TRIGGER turns_no_delete BEFORE DELETE ON turns
BEGIN SELECT RAISE(ABORT, 'turns are append-only'); END;
CREATE TRIGGER raw_no_update BEFORE UPDATE ON raw_responses
BEGIN SELECT RAISE(ABORT, 'raw responses are append-only'); END;
CREATE TRIGGER worlds_no_update BEFORE UPDATE ON worlds
BEGIN SELECT RAISE(ABORT, 'worlds are immutable'); END;
CREATE TRIGGER attempts_final BEFORE UPDATE ON attempts WHEN OLD.status <> 'IN_FLIGHT'
BEGIN SELECT RAISE(ABORT, 'finished attempts are immutable'); END;
CREATE TRIGGER attempts_no_delete BEFORE DELETE ON attempts
BEGIN SELECT RAISE(ABORT, 'attempts are append-only'); END;
CREATE TRIGGER manifest_immutable BEFORE UPDATE OF manifest_json, study_id ON studies
BEGIN SELECT RAISE(ABORT, 'manifests are immutable'); END;
CREATE TRIGGER plan_immutable BEFORE UPDATE ON run_plan
WHEN OLD.run_id <> NEW.run_id OR OLD.world_id <> NEW.world_id OR OLD.pair_key <> NEW.pair_key
  OR OLD.cell_key <> NEW.cell_key OR OLD.execution_order <> NEW.execution_order
  OR OLD.report_label <> NEW.report_label OR OLD.replicate <> NEW.replicate
BEGIN SELECT RAISE(ABORT, 'planned factors are immutable'); END;
CREATE TRIGGER terminal_status_final BEFORE UPDATE OF status ON run_plan
WHEN OLD.status IN ('AGREEMENT','NO_AGREEMENT','AGENT_INVALID','PROVIDER_FAILED','INTEGRITY_FAILED')
BEGIN SELECT RAISE(ABORT, 'terminal runs are immutable'); END;
