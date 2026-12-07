# add-experience: summary first, questions, then draft and revise
- Date: 2026-12-03
- Area: agents, bank, cli
- Status: accepted
- Source: /compose, plan change to P1.S12, P1.S13, P1.S14

## Context
The first plan had one `next_turn` that asked questions until it could propose one bank entry. It started from an empty conversation, could not add skills (bullet tags must name existing skills, so a new skill blocked the draft), took a single bullet at a time, and had no way to revise a draft.

## Decision
The command asks for the user's summary first, with no model call. `next_question` then asks questions or proposes to stop (`ReadyToDraft`); the user decides, or types `done`. `draft` proposes one entry about the job being discussed: a new experience or project with its bullets, or several new bullets for one existing job or project, plus the new skills they need, in existing categories only. The user revises the draft with feedback (`draft` is called again) until they save or cancel. The rest of the bank is only read. No job description is an input: interviews driven by a job ad stay in Phase 7.

## Rejected options
- One `next_turn` returning a question or a draft: mixes two jobs, and revising has no clear entry point.
- Drafting directly when the summary looks complete: a forgotten detail is cheaper to catch with a few questions.
- Existing skills only: a new skill would mean hand-editing YAML mid-interview.
- New skill categories: they would render with an untranslated heading (`2026-11-24-category-headings-table.md`).

## Consequences
More calls per entry (about 4 to 8, see the call log). New skills and bullets enter the bank only on the user's save, as `2026-10-06-selection-over-generation.md` requires. The revise loop is a small first version of Phase 3's revise-until-done.

## Amendment (2026-12-06)
The command is now `autoresume add experience` and `autoresume add project` (Typer subcommands), not `add-experience`. Both share the interview logic; the prompt to `draft` names the expected entry type.

## Amendment (2026-12-07)
Each interview round asks up to 3 related questions (the model chooses how many, numbered in one `text`) and the soft cap is 8 rounds (`MAX_ROUNDS`), so an entry needs fewer calls. A new project is asked only for its name, not org, role or dates. The CLI reads the summary, each answer and the revise feedback as multi-line text ending on an empty line; an answer that is only `done` ends the questions.

## Amendment (2026-12-07)
The round cap is enforced in code: once `MAX_ROUNDS` rounds are asked, `next_question` returns `ReadyToDraft` without calling the model. The question step knows the entry type (`kind`: experience or project) and the prompt forbids re-asking answered topics.
