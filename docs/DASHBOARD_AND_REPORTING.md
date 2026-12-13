# Dashboard and reporting (DR)

Local Streamlit/Plotly optional extra after CLI works. All views use verified exports or read-only database. No automatic live run or key entry. Default mask private role views, allow explicit researcher-only inspection. Distinguish planned, mock, exploratory pilot, confirmatory. Any demo data labeled synthetic example. No chart with guessed or invented values.

| View | Requirements |
|---|---|
| Study planner | Factors, world counts, actual design matrix, number of independent clusters, calls by role, token assumptions, price source, worst-case cost, manifest hash, validation errors |
| Run monitor | Planned/started/terminal/technical missing by cell, budget reserved/spent/uncertain, latency, retry/error breakdown, pause status, no secret fields |
| Models | Exact model/provider IDs, capabilities, price snapshot, observed endpoint and mismatch, usage and cost; no global moral leaderboard |
| Negotiation explorer | Select run, side-by-side public history and optional masked role views, ground truth only in evaluator view, attempts/effective actions, utility math, violation/repair events |
| Analytics | HP by deviation/architecture/model with CIs, paired distributions, agreement/welfare, personalization, leakage and cost, missingness, learning trajectory if available |
| Export | Manifest, checksums, reproducibility status, public vs restricted dataset, report figures and tables |

DR-01: Core figures: paired honesty effect vs report percentage (zero line; CI and n), architecture HP with welfare/participation trade-off (separate panels), explicit vs inferential leakage (different units), unconditional utility and agreement, personalization level vs utility and cost, learning curve across episodes/trajectories, model profile comparisons with CI and sample. Show units and denominators, no truncation of axes that hides effect direction. Include accessible labels, distinguish color with symbols or line styles, export SVG/PNG plus CSV underlying data. Conditional price chart clearly labeled agreement-only. No composite index by default. Highlight uncertain/missing estimates as such rather than zero.

DR-02: Produce report.md and machine-readable contrast table. Structure: abstract/claim scope, registered hypotheses, actual execution and deviations, sample flow, primary results with CIs, secondary results, cost, robustness, qualitative transcripts (counterexamples included), limitations, reproducibility links. Include full distribution or quantiles, not just means. Figure captions specify world distribution, model profile, architecture, protocol, study partition and number of independent worlds. Record results with null and unfavorable findings. Separate baseline mechanism effect from model-specific effect; explicitly compare fixed-seller vs LLM seller only if both run. No causal claims for comparisons that vary multiple factors. Article bridge contains wording guardrails.
