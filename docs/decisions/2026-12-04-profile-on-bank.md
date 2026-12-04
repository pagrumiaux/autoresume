# Identity (name, contact, links) is a required `profile` on Bank
- Date: 2026-12-04
- Area: bank, schema, data-format, render
- Status: accepted
- Source: B-resume-missing-header

## Context
The template prints an identity card (name, phone, website, github, scholar, music), but the bank has nowhere to store those values. `render._build_data` therefore hard-codes them blank, and every rendered resume lacks its header.

## Decision
`Bank` gets a required `profile` with `name` (string), and optional `phone`, `website`, `github`, `scholar`, `linkedin`, `spotify` (strings, omitted when unused). Each archetype lists in `profile_links` which of the links to print and in what order (inherited like other archetype fields; a root must set it). `render` copies the name, phone and the listed links to the template. The card has no job title: the archetype `headline` is the only tagline, printed above the experience.

## Rejected options
- Identity in each archetype: it never varies, so it would be repeated in every file (same reason as education).
- Env vars or CLI flags: personal data would sit outside the validated bank.
- Fixed text in the template: the repo is public.

## Consequences
- Every bank (real, example, fixture, test) needs a `profile`.
- The schema line is in a co-designed area: the user writes `Profile` and `Bank.profile`; the tests are in `tests/render/test_profile.py`.
