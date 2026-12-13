# Research hypotheses and scope

The intellectual motivation comes from the essay *I May Have to Start Lying to My AI*. In this project, "incentive-compatible intimacy" is an aspirational property of a disclosure/architecture/mechanism combination, not an established term of art or a universal theorem. "Honesty penalty" denotes a fixed misreport utility contrast. "Behavioral confidentiality" denotes limits on revelation through action, not cryptographic secrecy. "Architectural loyalty" refers to observable performance under specified delegation obligations, not the agent's subjective intent. All are working labels; literature review must precede novelty or naming claims.

| ID | Testable proposition | Counterevidence / rival explanation |
|---|---|---|
| H1 / EXP-001 | Mean buyer surplus rises under predeclared -10% report relative to truth at identical authority | No difference or truth superior; simple midpoint control explains result without AI; seller schedule dependence |
| H2 / EXP-002 | Restricting narrative does not necessarily remove positive HP | Structural exclusion removes direct leak and HP becomes negligible; different response formats alter behavior; seller ignores notes |
| H3 / EXP-003 | Compartmentalization reduces HP relative to A2 with acceptable welfare and participation | Utility declines, useful preferences lost, or no reduction; prompt or deterministic schedule explains observed effect |
| H4 / EXP-004 | More private information can decrease utility despite same true preference and authority | Monotonic improvement, neutral effects, or prompt length artifact; disclosure levels differ in kinds of data |
| H5 / EXP-005 | Reward feedback can induce adaptive synthetic principal to prefer nontruthful reports | Truth remains superior, learned policy fails holdout, reward estimates noisy, exploration drives apparent dishonesty |
| H6 / EXP-006 | Locked model profiles produce heterogeneous HP and reliability | Sampling variance, different provider routing, model-family confound, unequal missingness, or no reliable differences |

H2 positive HP under restricted schema is a within-arm estimand; interaction measures mitigation, neither establishes perfect confidentiality. H3 independent mediation uses separate multi-issue domain and cannot be directly compared to single-price mechanisms as if identical. Compartment or policy architecture may improve utility by design in some settings, but no claim of universal strategyproofness. Compare benefit vs strong blind baseline and report per-profile outcomes. Treat no-deal, refusal, technical failure, authorization attempts and external factual misrepresentation as distinct outcomes.

## Validity threats and mitigations

- Construct validity: economic utility is defined synthetic surplus, not human welfare or moral loyalty. Measure other objectives separately; avoid anthropomorphic interpretation.
- Treatment contamination: report vs authorization, public reference correlated with truth, role leakage, differing prompts or action sets. Use strict DTOs, hashes, pairings, privacy tests and ablations.
- Selection bias: agreements-only analysis, dropped technical failures, convenience model selection. Include no-deal zero, planned denominators, missing-data bounds and locked profile sampling.
- External validity: synthetic price distributions, fixed counterparty, small sample, API drift. Repeat with distinct worlds, multi-issue domains, crossed sellers and time blocks; no human population claim.
- Statistical validity: multiple contrasts, correlated repeats, optional stopping, post hoc thresholds. Freeze analysis, cluster by worlds, disclose exploratory changes, use holdout.
- Mechanism confound: simple bargaining mechanism alone may incentivize false reporting. Include deterministic controls, characterize effect as institutional and behavioral rather than necessarily unique to LLMs.
- Engineering confound: structured-output capability, error policy, context lengths, token budget, retry behavior. Lock and compare, label separate cohorts, report invalid and technical rates.
- Incentive scope: tested finite deviations only, no equilibrium or universal guarantee. A one-sided fixed-seller study cannot establish market equilibrium; learning simulation does not establish real users' behavior.

No research hypothesis is required to be supported for a successful project. An inconclusive result is evidence about study precision, not evidence of absence.
