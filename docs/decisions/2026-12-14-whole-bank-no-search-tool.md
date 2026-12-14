# The tailoring loop puts the whole bank in its prompt and has no search tool
- Date: 2026-12-14
- Area: agents
- Status: accepted
- Source: Q-drop-search-bank

## Context
The first message of the tailoring loop already carries the whole bank in a `<bank>` block. A
keyword `search_bank` tool repeated what the prompt held, and it could miss content: a query that
matched no text, tag or skill hid a bullet the model could have used.

## Decision
The loop gives the model the whole bank in its prompt and no search tool. Its tools are
`render_draft`, `check_drift` and `submit_decision`.

## Rejected options
- Keyword search tool (`search_bank`): can miss content the model needs, repeats what the prompt
  already holds, and teaches little next to render, drift and submit.

## Consequences
- Future tools must not re-expose the bank by query; if the bank outgrows the prompt, a new
  record decides how to select from it.
- The tool list of 2026-12-10-tailoring-fit-range.md is updated to these three tools.
