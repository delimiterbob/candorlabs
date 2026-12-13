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
