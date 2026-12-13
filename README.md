# Candor Labs — research engineering specification

Version 1.0 | 2026-12-12 | Status: proposed, not implemented | Research lead: Robert Encarnacao

A repository-ready handoff for Claude Code to build a reproducible experiment harness for the essay *I May Have to Start Lying to My AI*. The objective is to measure whether revealing true preferences to delegated AI agents changes the owner's utility, whether restricted communications mitigate the effect, and whether alternative institutional and software architectures improve the trade-off. This is an experimental specification, not an existing application, not a claim of novelty, and not experimental evidence.

## Start here

1. Extract this archive into an empty Git repository (or a new branch of a dedicated repository). Keep the relative paths intact.
2. Open Claude Code at the root. Read `CLAUDE.md`, `docs/PROJECT_SPECIFICATION.md`, `docs/IMPLEMENTATION_PLAN.md`, `docs/ECONOMIC_MODEL.md`, and `docs/EXPERIMENT_PROTOCOLS.md` first. Use `START_CLAUDE_CODE.md` as the initial prompt.
3. Build Phase 1 using mock providers only. Do not authorize live API spending until the tests pass and the researcher approves a frozen manifest and budget.
4. After implementation, copy `.env.example` to `.env` locally, enter separate research API keys, discover available models, select exact model IDs and provider endpoints, and run preflight. Never paste keys into Claude Code, prompts, or logs.
5. Run the pilot, inspect failures and actual costs, lock confirmatory protocols, and only then run larger studies. Do not publish pilot findings as confirmatory evidence.

## File map

| File | Purpose |
|---|---|
| `CLAUDE.md` | Persistent guardrails and engineering rules |
| `START_CLAUDE_CODE.md` | Initial build instruction |
| `docs/PROJECT_SPECIFICATION.md` | System scope, contracts, CLI, UI, lifecycle |
| `docs/ECONOMIC_MODEL.md` | Utility, scenarios, authorization and controls |
| `docs/EXPERIMENT_PROTOCOLS.md` | EXP-001 through EXP-006 and pilot matrix |
| `docs/AGENT_ARCHITECTURES.md` | A0–A5, deterministic controls, protocols, trust boundaries |
| `docs/MODEL_INTEGRATION.md` | OpenRouter/native Anthropic adapters and reproducibility |
| `docs/DATA_SPECIFICATION.md` | Storage and exported datasets |
| `docs/STATISTICAL_METHODOLOGY.md` | Estimands, testing, inference, reporting |
| `docs/IMPLEMENTATION_PLAN.md` | Work packages and phase gates |
| `docs/TEST_AND_ACCEPTANCE.md` | Verification matrix and failure handling |
| `docs/OPERATIONS_AND_SECURITY.md` | Budgets, secrets, checkpointing and reliability |
| `docs/DASHBOARD_AND_REPORTING.md` | UI, figures, report and publication criteria |
| `research/RESEARCH_HYPOTHESES.md` | Hypotheses, limits, confounds |
| `research/PREREGISTRATION.md` | Fill and freeze before confirmatory runs |
| `research/REFERENCES.md` | Research and provider documentation |
| `research/ARTICLE_BRIDGE.md` | How results may or may not support the essay |
| `research/ESSAY_CONTEXT.md` | Existing essay, non-normative context |
| `configs/` | Proposed executable configuration templates; implementation must validate them |
| `prompts/` | Versioned reference prompt templates |
| `schemas/` | JSON schema contracts for negotiation actions |
| `fixtures/` | Synthetic deterministic golden cases, never experimental results |

## Design defaults requiring owner review

Python 3.12, direct provider SDK/HTTP adapters, local SQLite and Parquet, optional Streamlit UI, initial one-sided buyer disclosure, USD integer cents, synthetic transactions only, 12 alternating turns, 20 paired worlds for a pilot, $50 provisional pilot ceiling (not authorization). No paid runs, real transactions, deployed agents, human participants, or publication are authorized by this package. The initial seller uses a fixed deterministic strategy for identification; crossed LLM sellers and buyer/seller symmetry are extensions. Exact live model IDs, availability, prices, inference precision and confirmatory sample size are deliberately unresolved until preflight/pilot.

Normative precedence: approved preregistration and frozen manifest for a particular study; economic/protocol specs for semantics; architecture/data/provider specs for contracts; configuration templates for defaults. Any contradiction blocks a live run and requires a versioned resolution. Tests may not silently redefine research semantics.
