# Guide to the documents

Start with the results. The rest explains how they came about and lets you check them.

## Results

Every study so far is exploratory.

| Document | Question |
|---|---|
| [EXPANSION_RESULTS.md](EXPANSION_RESULTS.md) | Does it pay to lie to your own AI agent? Seven studies with fifteen models. |
| [NEXT_EXPERIMENTS_RESULTS.md](NEXT_EXPERIMENTS_RESULTS.md) | Is it better to be honest and set a tough price goal? Do agents accept a bad final offer? |
| [OVERPAYING_RESULTS.md](OVERPAYING_RESULTS.md) | Why does Claude Haiku agree to prices above the value it was told? |
| [THINKING_RESULTS.md](THINKING_RESULTS.md) | Does thinking first stop it? |
| [PILOT_RESULTS.md](PILOT_RESULTS.md) | Did the instrument work with real models? |

The paper in [`paper/`](../paper/README.md) brings them together.

## Designs, written before the data

| Document | Covers |
|---|---|
| [EXPANSION_PROPOSAL.md](EXPANSION_PROPOSAL.md), [EXPANSION_ANALYSIS.md](EXPANSION_ANALYSIS.md) | The seven studies, and how they would be compared |
| [NEXT_EXPERIMENTS.md](NEXT_EXPERIMENTS.md) | Honest but tough, and the single final offers |
| [OVERPAYING_STUDY.md](OVERPAYING_STUDY.md), [THINKING_STUDY.md](THINKING_STUDY.md) | The two studies of overpaying |
| [MODEL_PROPOSAL.md](MODEL_PROPOSAL.md) | Models, settings and budget of the pilot |
| [MAIN_STUDY.md](MAIN_STUDY.md) | A larger, registered study. A draft, not approved. |

## How it works

| Document | Covers |
|---|---|
| [NEGOTIATION_RULES.md](NEGOTIATION_RULES.md) | The rules that the agents are told |
| [ECONOMIC_MODEL.md](ECONOMIC_MODEL.md) | Values, gains, properties and spending limits |
| [AGENT_ARCHITECTURES.md](AGENT_ARCHITECTURES.md) | Who may know what, and the versions of the buyer's agent |
| [STATISTICAL_METHODOLOGY.md](STATISTICAL_METHODOLOGY.md) | Estimates and intervals |
| [LIVE_RUNS.md](LIVE_RUNS.md) | What has to be true before a command can cost money |
| [DATA_SPECIFICATION.md](DATA_SPECIFICATION.md) | What is stored and exported |

## Status and decisions

| Document | Covers |
|---|---|
| [BUILD_STATUS.md](BUILD_STATUS.md) | What works, actual test results, known limitations |
| [DECISIONS_REQUIRED.md](DECISIONS_REQUIRED.md) | What the research owner decided, and what is open |
| [SPEC_REVIEW.md](SPEC_REVIEW.md) | Contradictions, gaps and scientific risks found in the specification |
| [ADR_LOG.md](ADR_LOG.md) | Engineering choices and their reasons |
| [TRACEABILITY.md](TRACEABILITY.md) | Which requirement is covered by which code and test |

## The supplied specification

These documents came before the code and describe more than has been built: [PROJECT_SPECIFICATION.md](PROJECT_SPECIFICATION.md),
[EXPERIMENT_PROTOCOLS.md](EXPERIMENT_PROTOCOLS.md), [IMPLEMENTATION_PLAN.md](IMPLEMENTATION_PLAN.md),
[MODEL_INTEGRATION.md](MODEL_INTEGRATION.md), [OPERATIONS_AND_SECURITY.md](OPERATIONS_AND_SECURITY.md),
[TEST_AND_ACCEPTANCE.md](TEST_AND_ACCEPTANCE.md) and [DASHBOARD_AND_REPORTING.md](DASHBOARD_AND_REPORTING.md). The economic,
agent, statistics and data documents above belong to it too. [BUILD_PLAN.md](BUILD_PLAN.md) is the first plan for the code.
