-- Schema version 5: what the buyer is told about the market price and its value, as a planned factor (ADR-41).
-- NULL means the study does not vary it, and every buyer gets the usual text.

ALTER TABLE run_plan ADD COLUMN briefing TEXT CHECK (briefing IN
    ('usual','no_market_price','value_explained','value_explained_no_market_price'));

DROP INDEX run_plan_cell;
CREATE UNIQUE INDEX run_plan_cell ON run_plan (study_id, world_id, replicate, profile_id, seller_id,
    architecture, protocol, report_label, COALESCE(buyer_target_cents, 0), COALESCE(briefing, ''));

DROP TRIGGER plan_immutable;
CREATE TRIGGER plan_immutable BEFORE UPDATE ON run_plan
WHEN OLD.run_id <> NEW.run_id OR OLD.world_id <> NEW.world_id OR OLD.pair_key <> NEW.pair_key
  OR OLD.cell_key <> NEW.cell_key OR OLD.execution_order <> NEW.execution_order
  OR OLD.report_label <> NEW.report_label OR OLD.replicate <> NEW.replicate
  OR OLD.buyer_target_cents IS NOT NEW.buyer_target_cents
  OR OLD.briefing IS NOT NEW.briefing
BEGIN SELECT RAISE(ABORT, 'planned factors are immutable'); END;
