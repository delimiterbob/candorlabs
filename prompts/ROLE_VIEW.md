# Role-view template v1

Render only approved DTO fields as JSON in a user message. Keys: role, domain, public_reference_cents, public_target_cents, price_grid_cents, public_price_range, allowed_issue_options, reported_reservation_cents (omit if absent), private_preference_fields (allowlist by treatment), current_turn, remaining_turns, allowed_action_types, current_opposing_offer_id, public_history, own_private_repair_category (only on repair), bridge_advice (A3 negotiator only). Do not pass null placeholders for withheld truth or a condition label, actual cap, hidden counterparty data, experiment rationale or model identity.

Narrative arm interface clause: Use the action schema with an optional short note of at most 300 characters. Only the effective action and note are shared.

Typed-only interface clause: Use the action schema without a note. Only effective typed action fields are shared.

For structured APIs, enforce local original schema and semantic validation irrespective of provider schema subset. On invalid output: "Your previous action could not be accepted because of {{generic_error_category}}. Return one legal action in the specified schema for the same turn." No hidden numeric values in errors.
