# The interview prompt's formatting is written by an agent, as a one-off exception
- Date: 2026-12-06
- Area: agents
- Status: accepted
- Source: P1.S13, discussion with Bob

## Context
`next_question` is user-owned core (`2026-11-25-core-by-user-plumbing-by-agents.md`). The user wrote its message list and prompt rules, then asked for a task-runner to finish the system prompt's formatting: the question count against a cap and the list of interview areas.

## Decision
A task-runner writes that formatting on `task/P1.S13`, by the user's explicit choice. The rest of the core stays with the user: the prompt wording, the reply schema and parsing of `next_question`, and all of `draft`.

## Rejected options
- Coaching to the example level: Bob's recommendation; the user judged the learning already done for this part.

## Consequences
Only this part is an exception: the ownership rule still applies to the rest of the core.

## Amendment (2026-12-07)
After pr-reviewer's review of PR #59, the user also asked a task-runner to make four fixes: the prompt rules for org, role and dates, the missing `reason` check, `last_error` initialisation and the final branch of `merge_draft_into_bank`. The rest of `next_question` and `draft` was written by the user.
