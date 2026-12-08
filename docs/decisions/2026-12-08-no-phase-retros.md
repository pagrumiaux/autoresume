# No phase retros: phases end with their cleanup and docs tasks
- Date: 2026-12-08
- Area: workflow, plan
- Status: accepted
- Source: Q-no-phase-retros

## Context
CLAUDE.md and docs/design.md asked for a retro in `docs/retros/phase-N.md` as each phase's last `[Human]` task, and the next phase's tasks were to be planned from it. Phase 1 had no retro, so the plan for the next phase was not built from one, and the retro task format was never used.

## Decision
No phase retros. A phase ends with its cleanup (`P<n>.Z`) and docs (`P<n>.D`) tasks. The next phase is planned with `/jam` from `docs/design.md`, the decision records and the code as they are then.

## Rejected options
- Keeping retros as optional: an optional artifact gets skipped without anyone noticing, and the plan would still point at it, so it adds confusion without adding a source the planner relies on.

## Consequences
`[Human]` retro tasks are no longer added to `docs/plan.md`, and the retro bullet in CLAUDE.md is removed. Lessons the user wants to keep go into decision records or the learning briefs under `docs/learning/`. Existing references to retros in the plan (for example P0.S16) are history and are not rewritten.
