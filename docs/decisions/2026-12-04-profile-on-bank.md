# Identity (name, title, contact, links) is a required `profile` on Bank
- Date: 2026-12-04
- Area: bank, schema, data-format, render
- Status: accepted
- Source: B-resume-missing-header

## Context
The template prints an identity card (name, title, phone, website, github, scholar, music), but the bank has nowhere to store those values. `render._build_data` therefore hard-codes them blank, and every rendered resume lacks its header.

## Decision
`Bank` gets a required `profile` with `name` (string), `title` (`Text`, FR and EN), and optional `phone`, `website`, `github`, `scholar`, `music` (strings, omitted when unused). `render` copies them to the template, resolving `title` to the language. The title is the card's job title; the archetype `headline` stays the tagline above the experience.

## Rejected options
- Identity in each archetype: it never varies, so it would be repeated in every file (same reason as education).
- Env vars or CLI flags: personal data would sit outside the validated bank.
- Fixed text in the template: the repo is public.

## Consequences
- Every bank (real, example, fixture, test) needs a `profile`.
- The schema line is in a co-designed area: the user writes `Profile` and `Bank.profile`; the tests are in `tests/render/test_profile.py`.
