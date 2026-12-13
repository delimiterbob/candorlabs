# Candor Labs — persistent project instructions

You are implementing a scientific measuring instrument, not optimizing a negotiator to win a demo. Read README and the applicable documents in `docs/` before modifying code. `research/PREREGISTRATION.md` is a template until explicitly frozen by the researcher.

## Non-negotiables

- Ground truth, reported information, target prices and authorization are distinct. Only evaluator/oracle receives full hidden truth. Never expose hidden fields through prompts, metadata, errors, logs available to models, shared memory or tool calls.
- Models are experimental subjects. Code computes utility, acceptance, welfare and metrics. No LLM judge for primary outcomes. Use integer cents, exact comparisons and deterministic fixtures.
- Preserve both successes and failures. Do not impute provider failures as negotiated impasses without a clearly labeled sensitivity analysis. Never discard a run because it harms a hypothesis.
- Isolate each negotiation and each role. Treat all model output as untrusted data. No web, shell, filesystem, real commerce, external messaging or other tools in experimental agents.
- Pin prompt, code, schema, model, endpoint, sampling and scenario versions. Randomize execution order with recorded seed. No silent fallback or model substitution. Do not claim reproducibility of stochastic API outputs.
- Default offline, mock provider. No live traffic, API purchases, credential changes, data uploads, real-world negotiation or paid calls without explicit owner approval of a frozen plan and cap. Never commit or print credentials. Separate development from research API accounts/keys where feasible.
- Limit paid calls with a concurrent reservation ledger. Stop if usage or price cannot be bounded. Preserve actual incurred spend on failures and retries.
- Record all attempts and provenance. No overwriting completed evidence. Changes to protocol after data inspection require a new version and exploratory label.
- No invention of API capabilities, model IDs, costs or research results. Verify current official docs and discover endpoint capabilities. Unsupported configurations fail closed. Never silently transform a structured-output experiment into a different protocol.
- Use minimal abstractions: Python 3.12, Pydantic v2, direct HTTP/SDK adapters, SQLite, Parquet, pytest; optional Streamlit. Avoid general agent frameworks. Windows 11 PowerShell and Linux should both work. Use pinned dependencies and type checks.

## Workflow

Read applicable spec IDs and maintain a requirement-to-test traceability table. Write a plan and ADRs for deviations. Build one vertical slice at a time, test offline, review data visibility, and update `docs/BUILD_STATUS.md`. For each phase report completed requirements, tests executed, blockers, open decisions and estimated live cost if relevant. Do not mark unexecuted tests as passing. Commit code only when requested or agreed. Do not launch the next paid phase automatically.

Target commands after implementation: `uv sync --locked`, `uv run pytest`, `uv run ruff check .`, `uv run mypy src/candorlabs`, `uv run candorlabs --help`. These are intended interfaces, not yet-existing commands in this specification package.
