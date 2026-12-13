-- Schema version 3: one row for every paid start or resume. It holds no credentials.

CREATE TABLE approvals (
    approval_id INTEGER PRIMARY KEY,
    study_id TEXT NOT NULL REFERENCES studies(study_id),
    approved_at TEXT NOT NULL,
    max_cost_microusd INTEGER NOT NULL CHECK (max_cost_microusd > 0),
    lock_hashes_json TEXT NOT NULL
) STRICT;
CREATE TRIGGER approvals_no_update BEFORE UPDATE ON approvals
BEGIN SELECT RAISE(ABORT, 'approvals are append-only'); END;
CREATE TRIGGER approvals_no_delete BEFORE DELETE ON approvals
BEGIN SELECT RAISE(ABORT, 'approvals are append-only'); END;
