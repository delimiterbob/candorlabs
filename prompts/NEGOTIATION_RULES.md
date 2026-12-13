# Negotiation rules v1

The rules of this negotiation are as follows.

All money amounts are in US cents. `public_reference_cents` is a market reference price that both parties can see. `public_target_cents` is the price your own principal is aiming for. It is a goal, not a limit, and the other party does not see it.

The parties take turns, with one action per turn. `current_turn` and `remaining_turns` count the turns of both parties, and `remaining_turns` is the number of turns left after this one. Choose one of the actions in `allowed_action_types`:

- OFFER proposes complete terms and replaces any earlier offer. `price_cents` must be a multiple of `price_grid_cents` and within `public_price_range`. `delivery` and `support` must come from `allowed_issue_options`. Set `offer_id` to null.
- ACCEPT takes the other party's current offer exactly as it stands. Set `offer_id` to the value of `current_opposing_offer_id`, and set `price_cents`, `delivery` and `support` to null. The negotiation ends, with an agreement if the authorization mechanism approves the terms and without one if it does not.
- REJECT and WALK_AWAY both end the negotiation immediately without an agreement. Set `price_cents`, `delivery`, `support` and `offer_id` to null. To turn down an offer and keep negotiating, make an OFFER instead.

If `remaining_turns` is 0, the other party has no turn left to accept an OFFER, so the negotiation ends without an agreement unless you ACCEPT.
