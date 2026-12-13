# Build plan

Scope authorised now: Phase 0, Phase 1 and Phase 2a of `IMPLEMENTATION_PLAN.md`. Offline, mock providers only.

## Order of work

| Step | Output | Gate |
|---|---|---|
| 0 | Spec documents restored, review, decisions list, ADR log, `pyproject.toml`, lockfile, offline CI file | Owner review of decisions is still open |
| 1 | Integer-cent money, canonical hashing, world generator, disclosure views, utility, multi-issue enumeration, deterministic P1 and P2 controls, strict action parsing, authority gate | Golden and property tests pass |
| 2a | SQLite event store, budget ledger, retry and repair rules, mock provider with fault injection, runner, scheduler, resume, verifier, export, paired analysis, CLI | End-to-end mock study replays exactly; crash and budget tests pass; no network |

## Rules the design enforces

1. **Truth has one owner.** `World` holds truth. Agents receive an `AgentView` built field by field from an
   allowlist. It has no reference back to the world.
2. **The mock provider sees only what a real provider would see.** It parses the request messages. If a needed
   field were missing from the payload, the mock would fail; if a hidden field leaked, the audit would find it.
3. **Code decides outcomes.** The evaluator recomputes every result from stored events and truth, separately
   from the code that ran the negotiation. `verify` compares the two.
4. **Spend is reserved before a request.** One database transaction checks the cap and reserves the worst case.
5. **Evidence is append-only.** Database triggers reject changes to events and outcomes.
6. **Live execution fails closed.** There is no live provider in the code. `--live` is refused.

## Not in this phase

A3, A4, A5 and the mediator; LLM sellers; OpenRouter and Anthropic adapters; EXP-003 to EXP-006; transcript
inference models; dashboard; plots. Requesting one of these in a config is an error, not a silent no-op.
