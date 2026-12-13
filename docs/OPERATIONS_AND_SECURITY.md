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
