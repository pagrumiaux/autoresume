# The model's tailoring decision is a variant Archetype (extends + ListDelta)
- Date: 2026-12-01
- Area: bank, agents, render
- Status: accepted
- Source: P1.S4 (proposal: docs/proposals/tailoring-decision.md)

## Context
The tailoring agent must return a decision that code can validate, bound and render. Three shapes were compared in the proposal.

## Decision
Option A: the model returns a variant `Archetype` whose `extends` names a base archetype, with `ListDelta` for the lists, so `render` runs unchanged. Drift is capped by `MAX_BULLET_SWAPS = 5`, a starting value to tune with evals. It lives in config, not in the model's JSON. Drift is the diff of the resolved bullet list against the base: `max(len(added), len(removed))`. On a longer resume, the resolved list must also stay within the one-page limit (proposal: `len(resolved) <= len(base) + 2`).

## Rejected options
- Option B (flat selection of full ordered lists): kept as fallback. The file no longer records its parent.
- Option C (list of changes, each with a reason and a job-description quote): deferred. We start with A and may move to C if A is not enough, mainly to get the model's reasons for subjective evaluation.

## Consequences
- The implementation must expose a public resolver that takes an in-memory variant and the loaded archetypes and returns the resolved `Archetype`.
- The validator checks that `extends` names an existing archetype (and is not `None`) before resolving, and that removed ids are in the resolved base.
- The model gives no reasons, so the user sees what changed but not why.
- Tuning `MAX_BULLET_SWAPS` is left to evals.
