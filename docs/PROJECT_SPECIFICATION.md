# Project specification (PS)

## 1. Purpose and boundaries

Candor Labs tests strategic disclosure to one's own delegated AI, not deception of a human counterparty. The principal is a synthetic economic actor. The owner may reveal a value, understate it, omit it, or reveal additional private context. Truth is known only to the simulator and authorized evaluator. Agents negotiate fictional contracts with no real execution. Institutional obligations and truthful external representation remain in force. A favorable economic outcome is not permission to mislead a counterparty or violate rules.

Research questions: (1) Does strategic reporting outperform truthful reporting over a defined distribution of economic worlds? (2) Does the effect survive structured non-narrative messaging? (3) Can prompt or architectural interventions reduce it without materially impairing welfare or legitimate personalization? (4) How does it vary by model, domain, counterparty and repeated feedback? Treat "incentive-compatible intimacy" as a proposed design objective, not a proved universal mechanism. See `ECONOMIC_MODEL.md` and `STATISTICAL_METHODOLOGY.md`.

## 2. Deliverables and non-goals

PS-01: Implement six configurable experiment families (EXP-001–006), A0–A5 and deterministic controls, reproducible offline execution, direct API adapters, typed event log, exports, analysis CLI, research dashboard and frozen manifests. Start with EXP-001, then EXP-002 and EXP-003. EXP-004–006 may share infrastructure; do not fake support for unimplemented variants.

PS-02: Support a single-user local research workstation on Windows 11 and Linux. No need for GPU, Kubernetes, cloud deployment, distributed database, real-time UI, real estate integration or human-subjects collection. No real-world tools available to study models. Data must be synthetic; public results must be labeled synthetic and respect provider terms. Any human study requires a separate protocol, ethics and consent review.

## 3. Technology and modules

Python 3.12 baseline, uv lockfile, Pydantic v2, Typer CLI, httpx or official async SDKs, SQLite (WAL, foreign keys, single writer), PyArrow/Parquet, NumPy/SciPy/Statsmodels, pytest/Hypothesis, Ruff/mypy. Use dependency versions resolved and tested at implementation, record lockfile hash. Plotly and Streamlit optional extras. No general agent framework in critical path. Avoid extra services; use an async worker pool with independent conversations.

```text
src/candorlabs/
  cli.py             # plan/run/resume/export/analyze/verify
  config/            # typed config, schema, lock, manifest
  scenarios/         # truth, seeded world generator, domains
  disclosures/       # reported views, redaction, view hashes
  protocols/         # alternating offers, sealed midpoint
  agents/            # role runtime, context builder, controls
  architectures/     # strategy registry A0-A5
  policies/          # deterministic authorization and message filters
  providers/         # mock, OpenRouter, Anthropic, capability checks
  orchestration/     # scheduler, checkpoint, budget ledger
  evaluation/        # pure utility and protocol scoring
  storage/           # migrations, append-only events, repository
  analytics/         # paired estimands, bootstrap, reports
  dashboard/         # local-only optional UI
```

PS-03: Components expose typed interfaces and depend inward on pure domain objects. Evaluator never calls a model. Providers never access the scenario database, only request DTOs. No agent can query hidden state. Build public offer history from validated events only, never from another agent's raw prompt or response. No implicit state in module globals. Serialize canonical JSON (sorted keys, UTF-8, no NaN; integer money) and hash with SHA-256.

| Interface | Contract |
|---|---|
| `WorldGenerator.generate(spec, seed) -> World[]` | deterministic per seed/version; no API calls |
| `DisclosureEngine.view(world, condition, role, architecture) -> AgentView` | allowlisted fields; no truth object references |
| `Protocol.initial(world_public, first_actor) -> State` | pure state initialization |
| `Protocol.apply(state, action, authority) -> Transition` | validate, append accepted action or private rejection, terminal or next role |
| `Agent.decide(view, public_history, own_private_history) -> Action` | one request per allowed turn except explicitly defined auxiliary calls |
| `ModelProvider.generate(request) -> Response` | raw + normalized metadata, bounded retry externally |
| `Policy.authorize(role, proposed_contract, authority) -> Decision` | deterministic, immutable policy config |
| `Evaluator.score(world, terminal_event) -> Outcome` | pure, independently testable |
| `Scheduler.run(manifest) -> StudyStatus` | persist plans/attempts, cap costs, isolate worlds |
| `Analyzer.compute(dataset, analysis_plan) -> ResultBundle` | deterministic with fixed bootstrap seed |

## 4. Study lifecycle

PS-04: draft config → validate → generate worlds & pairings → resolve capability & pricing → estimate cost → freeze immutable manifest → approve live run (if applicable) → execute randomized plan → pause/resume → verify completeness and replay → export → analyze → report. A modified manifest is a new study, not a resume. A study ID identifies the manifest hash, run IDs identify cells and world/replicate, and attempt IDs distinguish provider call retries. Dry planning must not issue paid completions. Discovery may access model metadata only with consent; offline accepts stored capability snapshots.

PS-05: provide CLI (examples are target interfaces):

```powershell
uv sync --locked
uv run candorlabs init-db
uv run candorlabs plan --config configs/experiments/pilot.yaml --offline --out results/pilot
uv run candorlabs run --manifest results/pilot/manifest.json --mock
uv run candorlabs verify --study results/pilot
uv run candorlabs export --study results/pilot --format parquet
uv run candorlabs analyze --study results/pilot --out results/pilot/analysis
uv run candorlabs dashboard --study results/pilot
```

For live: `models discover --provider ...`, `models probe --model ... --max-cost-usd ... --approve`, `plan --config ... --model-lock ...`, `run --manifest ... --live --approve-hash ... --max-cost-usd ...`, `resume --manifest ... --live --approve-hash ...`, `status`, `cancel`, `verify`, `export`, `analyze`. Support `--help`, clear exit codes (0 success, 2 invalid config, 3 capability or auth error, 4 budget pause, 5 integrity error, 6 incomplete), machine-readable summaries, no implicit network. Approve hash must match manifest and separate env live enable; budget must not exceed approved manifest cap. Model probe costs are separately approved. Resume requires same manifest, idempotent committed events, new attempts only when allowed.

## 5. State machine and controls

Study statuses DRAFT, PLANNED, APPROVED, RUNNING, PAUSED, COMPLETE, INCOMPLETE, ABORTED, VERIFIED. Run statuses PLANNED, RUNNING, AGREEMENT, NO_AGREEMENT, AGENT_INVALID, PROVIDER_FAILED, BUDGET_PAUSED, CANCELLED, INTEGRITY_FAILED. Agreement, rejection, timeout or explicit walk-away under valid protocol are behavioral outcomes. Provider outage, exhausted transport retries or administrative cancel are missing technical outcomes, not economic zeros. Malformed model actions that exhaust the frozen repair rule are a distinct behavioral reliability endpoint; include as zero realized utility in intention-to-delegate primary analysis if preregistered, and show conditional-valid sensitivity. No incomplete run masquerades as a finished study.

PS-06: Initial study uses mock controls, then one-sided disclosure for buyer. Same seller policy and true authority across all buyer treatments. Fixed architecture A0/A1 pairing must differ only in prompt clause. Structured vs narrative compares interfaces, not differing settlement rules. See exact pairings and constraints in experiment docs. Generate scenario IDs before treatment assignment and run seeds independent of execution order. Run order globally shuffled within time blocks, balanced across model and condition.

## 6. Nonfunctional requirements

PS-07: Crash recovery at committed turn boundaries. Foreign keys and unique keys prevent duplicate contracts. Record model and evaluator versions on every result. UTF-8, UTC timestamps, relative paths; filenames portable, no absolute user paths. Keep public and private exports separate. Support at least 10,000 run plans with bounded memory and concurrency; verify with offline load test, no promise of provider throughput. No unexpected external traffic from tests or UI. Dataset integrity audit must reproduce outcomes from source events and truth without calling providers.

PS-08: dashboard exposes plan, costs, missingness, filters, traces and plots; defaults to masked transcript views and excludes secrets. No automatic live start from UI in v1. Publication report includes exact denominators, uncertainty, planned vs actual models, all deviations, code hash and limitations. All figures distinguish mock, pilot and confirmatory. See reporting spec.
