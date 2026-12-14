# Briefing parts v1

Added by the build for the study in `docs/OVERPAYING_STUDY.md` (ADR-41). Only that study uses this file. Where the market price is hidden, the first sentence is removed from the rules text. Where the value is explained, the second text is added to the end of the paragraph that explains the price goal.

Market price sentence: `public_reference_cents` is a market reference price that both parties can see.

Value explanation: `reported_reservation_cents` is what this purchase is worth to your own principal, as reported to you. Measured by that figure, a lower price is a gain for your principal and a higher price is a loss. Without an agreement, your principal neither gains nor loses anything.
