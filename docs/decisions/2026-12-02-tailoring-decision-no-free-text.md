# A tailoring decision may not set headline, description or signals
- Date: 2026-12-02
- Area: agents, schema, privacy
- Status: accepted
- Source: issue #43 / PR Q-unchecked-free-text
- Related: 2026-12-01-tailoring-decision.md

## Context
The decision validated ids and drift, but the model could still write `headline`, `description` and `signals`. `headline` is printed on the resume: a claim outside the verified bank.

## Decision
A `TailoringDecision` may not set `headline`, `description` or `signals`. They are always inherited from the base archetype, so no model-written text reaches the resume outside the bank.

## Rejected options
- Headline variants stored in the bank and chosen by the model: bigger bank schema and a plan change. Revisit if a per-job headline proves necessary.
- Accept and document: breaks "verified claims only".

## Consequences
- No per-job headline for now.
- The decision's JSON schema sent to the model (P1.S7/P1.S8) still lists these inherited fields unless excluded, so a model may send them and burn a retry. The prompt or schema should leave them out (to decide in P1.S8).

## Amendment 2026-12-08
`summary` (profile summary under the headline) is inherited, never set by the model.
