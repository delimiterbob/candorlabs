-- Schema version 2: what live connections report about cost and failures. NULL means not reported.

ALTER TABLE attempts ADD COLUMN error_json TEXT;
ALTER TABLE usage_ledger ADD COLUMN cache_read_tokens INTEGER;
ALTER TABLE usage_ledger ADD COLUMN cache_write_tokens INTEGER;
ALTER TABLE usage_ledger ADD COLUMN reasoning_tokens INTEGER;
-- 'provider' is the amount the provider stated. 'computed' is tokens times the recorded price.
ALTER TABLE usage_ledger ADD COLUMN cost_source TEXT CHECK (cost_source IN ('provider', 'computed'));
