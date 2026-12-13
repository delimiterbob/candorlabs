# From research results to the essay

Target essay: *I May Have to Start Lying to My AI*. The existing article uses incentive-compatible intimacy as the bridge from negotiation incentives to personal AI architecture. Research is intended to strengthen or challenge that argument, not to manufacture support for it.

## Minimum useful evidence

An exploratory run can produce a concrete, carefully qualified example and hypothesis for follow-up, but a credible article-wide empirical claim needs a locked design, observed paired outcomes, uncertainty, denominators and counterexamples. Prioritize EXP-001 and EXP-002, then EXP-003. A large model leaderboard is less valuable than a well-identified mechanism.

| Possible observed finding | Defensible interpretation |
|---|---|
| HP positive with comparable agreement | In these synthetic worlds, understating the valuation improved mean buyer utility under the tested protocol; does not prove all AI agents penalize candor |
| Price improves but deal rate falls | Misreporting changes distribution and trade-offs; unconditional utility determines whether benefit survives |
| Restricted channel still positive HP | Removing narrative fields did not eliminate measured incentive; cannot assert no inferential leakage |
| HP near zero with wide CI | Inconclusive; do not say honesty is safe |
| Truth superior | Candor helped in this design; revise thesis from presumed penalty to conditional phenomenon |
| Compartment improves HP but reduces welfare | Mitigation trade-off, not solution |
| A3/A4 improves HP with noninferior welfare and useful preference sensitivity | Evidence of feasible architectural mitigation under tested assumptions, not universal incentive compatibility |
| A5 multi-issue mediation benefits both | Evidence that changing institutional rules can recover value under synthetic authority and consent assumptions |
| Learned principal misreports | Simulation of adaptive incentives, not proof humans learn dishonesty |

## Publication insert template (fill only after analysis)

"To explore the distinction between what an agent knows and what it is authorized to do, I constructed [n] synthetic economic scenarios and evaluated [locked model profiles] under [protocol]. The buyer's actual valuation and authorization remained fixed across paired runs. When the reported valuation changed by [d], the average difference in actual utility was [estimate, 95% CI], including [no-deal handling and missingness]. [Comparison of narrative/typed/architecture arm and welfare trade-off.] These experiments describe the tested simulated conditions, not real markets or general-purpose AI loyalty."

Do not fill invented numbers. For article figures prefer one paired plot and one architecture/welfare comparison, with link to full methods and reproducibility bundle. In the essay distinguish source paper's claims, own synthetic data and speculative extrapolation. Include negative results and update closing if hypothesis not supported. Avoid implying that optimal strategy is lying to real agents. If a preprint follows, include contribution statement, limitations and data/code availability. No author outreach or public posting authorized by spec.
