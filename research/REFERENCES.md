# Research foundations and implementation references

Reviewed 2026-12-12. These are source pointers, not a systematic novelty review. The research design in this archive is proposed by the assistant, not supplied by the cited authors. Both recent core studies are preprints. Verify latest versions and methods when implementing, and pin cited revisions in the final manuscript.

## Research

- Mikayel Sukiasyan, *When Better AI Negotiators Make Worse Markets*, Dec 6, 2026. https://arxiv.org/abs/2612.11839 — delegation incentives and bilateral trade; core conceptual catalyst. Report-as-bid and alternating offers here are distinct proposed controls/extensions, not exact reproduction. Paper's modeled communication equilibrium is not a human field trial. For exact replication obtain original protocol, data/code if available, and lock separate config.
- Russell Yang and Julian Nyarko, *LLM Information Fiduciaries Improve Negotiation Outcomes*, Nov 29, 2026. https://arxiv.org/abs/2611.39295 — controlled human domain negotiation with confidential post-settlement mediation and mutual approval. Candor Labs's synthetic multi-issue experiment tests a related idea; oracle-certified treatment is a new institutional assumption, not a feature attributed to the paper.
- Roger B. Myerson and Mark A. Satterthwaite, *Efficient mechanisms for bilateral trading*, 1983. https://doi.org/10.1016/0022-0531(83)90048-0 — foundational limitation under specific assumptions on incentive compatibility, participation, private information and budget balance; not a claim that all mechanisms fail.
- Joy Zheyun Yang and Socrates Osorio, *SettlementEthicsGym: Measuring Reward-Induced Misrepresentation in Settlement Negotiation*, July 2026. https://proceedings.mlr.press/v356/yang26a.html — related evaluation of outward misrepresentation; distinct from misreport by principal to agent.
- Anthropic, *Project Deal: our Claude-run marketplace experiment*, April 2026. https://www.anthropic.com/features/project-deal — marketplace context referenced by essay; not evidence of Candor Labs's hypotheses.

Before novelty claims review principal-agent theory, mechanism design, truthful elicitation and misreport regret, bilateral trade, automated negotiation, information leakage, privacy-preserving computation, and LLM evaluation. Search backward/forward citations for the two core papers. Proposed labels may already have prior uses; do not claim invention without review.

## Official implementation references

- Claude Code project guidance: https://code.claude.com/docs/en/how-claude-code-works and https://support.claude.com/en/articles/14553240-give-claude-context-claude-md-and-better-prompts — root project instructions, not research runtime.
- OpenRouter provider routing: https://openrouter.ai/docs/guides/routing/provider-selection — provider restrictions, fallback disable, parameter filtering.
- OpenRouter structured outputs: https://openrouter.ai/docs/guides/features/structured-outputs — endpoint-specific schema support.
- OpenRouter model catalog: https://openrouter.ai/docs/api-reference/models/get-models — current models and price metadata; do not rely on historical IDs.
- Native Claude Messages API: https://platform.claude.com/docs/en/api/messages/create — top-level system, messages, limits, usage metadata.
- Claude structured outputs: https://platform.claude.com/docs/en/build-with-claude/structured-outputs — output_config.format and schema limitations. Verify supported model profiles, parameters and prices at preflight.

No live API compatibility, credential, endpoint or billing test has been performed as part of writing this package.
