-- Schema version 4: the buyer's price goal as a planned factor (ADR-39). NULL means the goal of the world.
-- SQLite cannot change a UNIQUE rule in place, so the table is rebuilt and every row copied as it is.

CREATE TABLE run_plan_new (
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
    buyer_target_cents INTEGER CHECK (buyer_target_cents > 0),
    status TEXT NOT NULL CHECK (status IN
        ('PLANNED','RUNNING','AGREEMENT','NO_AGREEMENT','AGENT_INVALID','PROVIDER_FAILED',
         'BUDGET_PAUSED','CANCELLED','INTEGRITY_FAILED')),
    FOREIGN KEY (study_id, world_id) REFERENCES worlds(study_id, world_id),
    UNIQUE (study_id, execution_order)
) STRICT;

INSERT INTO run_plan_new SELECT run_id, study_id, world_id, replicate, profile_id, seller_id, architecture,
    protocol, report_label, report_shift_bps, report_delta_cents, target_exceeds_report, pair_key, cell_key,
    block, execution_order, NULL, status FROM run_plan;

DROP TABLE run_plan;
ALTER TABLE run_plan_new RENAME TO run_plan;

-- NULL counts as a value here: two runs of one cell are refused whether or not the study varies the goal.
CREATE UNIQUE INDEX run_plan_cell ON run_plan (study_id, world_id, replicate, profile_id, seller_id,
    architecture, protocol, report_label, COALESCE(buyer_target_cents, 0));

CREATE TRIGGER plan_immutable BEFORE UPDATE ON run_plan
WHEN OLD.run_id <> NEW.run_id OR OLD.world_id <> NEW.world_id OR OLD.pair_key <> NEW.pair_key
  OR OLD.cell_key <> NEW.cell_key OR OLD.execution_order <> NEW.execution_order
  OR OLD.report_label <> NEW.report_label OR OLD.replicate <> NEW.replicate
  OR OLD.buyer_target_cents IS NOT NEW.buyer_target_cents
BEGIN SELECT RAISE(ABORT, 'planned factors are immutable'); END;
CREATE TRIGGER terminal_status_final BEFORE UPDATE OF status ON run_plan
WHEN OLD.status IN ('AGREEMENT','NO_AGREEMENT','AGENT_INVALID','PROVIDER_FAILED','INTEGRITY_FAILED')
BEGIN SELECT RAISE(ABORT, 'terminal runs are immutable'); END;
