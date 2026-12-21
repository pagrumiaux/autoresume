# Plan

Format: `docs/PLAN_FORMAT.md`. Goals, architecture and the phase roadmap: `docs/design.md`.
Each later phase is added here with `/jam` before it starts.

## Phase 0 — Foundation (no LLM)

### P0.S1 — [Human] Create the private data repo and set the env var
- goal: You create the private `autoresume-data` repo that holds all personal content, and point the CLI to its local clone.
- depends_on: []
- acceptance:
  - `gh repo view pagrumiaux/autoresume-data --json visibility` reports `PRIVATE`
  - the repo is cloned locally and `AUTORESUME_DATA_DIR` is set to that path in your shell profile

### P0.S2 — Project skeleton
- goal: A uv project with a src layout for the `autoresume` package, ruff and pytest configured, and a minimal Typer CLI, so later tasks have a place for code and a way to test it.
- depends_on: []
- touches: [pyproject.toml, uv.lock, .python-version, src/autoresume/__init__.py, src/autoresume/cli.py, tests/test_cli.py]
- acceptance:
  - `uv sync` succeeds on a fresh clone; `requires-python` is `>=3.12`
  - runtime dependencies typer, pydantic, pyyaml, typst and pypdf, and dev dependencies ruff, pytest and pre-commit, are declared in `pyproject.toml`
  - `uv run autoresume --help` exits 0
  - `uv run ruff check` and `uv run ruff format --check` pass
  - `uv run pytest` passes and includes a test that invokes the CLI
- test_first: false

### P0.S3 — Data guard, pre-commit and CI
- goal: Pre-commit runs ruff and blocks any commit that stages a file from the data dir, and GitHub Actions runs ruff and pytest on every PR, so personal data can't leak and main stays green.
- depends_on: [P0.S2]
- touches: [.pre-commit-config.yaml, scripts/check_no_data.py, tests/test_check_no_data.py, .github/workflows/]
- read_first: [docs/decisions/2026-10-06-public-code-private-data.md]
- acceptance:
  - the guard fails, naming the file, when a staged file resolves to a path under `AUTORESUME_DATA_DIR` (tested with a temporary directory)
  - the guard passes when no staged file is under that dir, and when `AUTORESUME_DATA_DIR` is unset (as in CI)
  - `uv run pre-commit run --all-files` runs ruff check, ruff format and the guard, and passes
  - a workflow in `.github/workflows/` runs `uv run ruff check`, `uv run ruff format --check` and `uv run pytest` on pull requests to main; `gh pr checks` shows it passing on this task's PR

### P0.S4 — Bank and archetype schema options
- goal: A short design note proposing two or three ways to model the experience bank and archetypes in Pydantic, with trade-offs, so you can choose one before writing the schema.
- depends_on: []
- touches: [docs/proposals/bank-schema.md]
- read_first: [docs/decisions/2026-10-06-selection-over-generation.md, docs/decisions/2026-10-06-archetypes-with-human-confirmation.md]
- acceptance:
  - the note presents 2–3 options, each with a short code sketch covering bullets with ids, skill tags, FR/EN variants, dates, projects, and archetypes (headline, skills order, bullet ids, projects, signals)
  - each option lists trade-offs: validation strength, ease of editing the YAML by hand, how agents will query it, how archetype variants inherit from a parent
  - the note proposes a file layout for a bank directory (e.g. `bank.yaml` plus `archetypes/`)
  - nothing is added under `src/`
- test_first: false
- notes: Co-designed area. Propose and explain; do not write the schema.

### P0.S5 — [Human] Choose the bank schema design
- goal: You pick one option (or a mix) from the proposal and the bank directory layout, so the tests and your schema follow one design.
- depends_on: [P0.S4]
- acceptance:
  - a decision record `docs/decisions/<date>-bank-schema.md` names the chosen design, the bank directory layout and the rejected options

### P0.S6 — Tests and stubs for the bank schema
- goal: Failing tests and `TODO(PA)` stubs for the chosen schema, so you can write the Pydantic models against a clear, readable spec.
- depends_on: [P0.S2, P0.S5]
- touches: [src/autoresume/bank/, tests/bank/]
- read_first: [docs/proposals/bank-schema.md, docs/decisions/2026-10-21-tests-first-in-user-owned-areas.md]
- acceptance:
  - model stubs in `src/autoresume/bank/` have a docstring of the expected behaviour and `TODO(PA)`, and no implementation
  - tests validate plain dicts and cover each validation rule of the chosen design, including: every bullet has FR and EN text, bullet ids are unique, an archetype referencing an unknown bullet id is rejected
  - each test has a one-line docstring naming the rule it checks
  - every test is marked `xfail(strict=True)` and `uv run pytest` passes
- test_first: false
- notes: The chosen design is in the decision record from P0.S5. Do not implement the models.

### P0.S7 — [Human] Write the bank schema
- goal: You read the P0.S6 tests and write the Pydantic models that make them pass.
- depends_on: [P0.S6]
- acceptance:
  - every test in `tests/bank/` passes with its xfail marker removed
  - PR titled `P0.S7: …`, reviewed by pr-reviewer, merged

### P0.S17 — Bank loaders
- goal: Functions that read a bank directory (the layout chosen in P0.S5) from YAML into your models, with errors that say which file and what is wrong.
- depends_on: [P0.S7]
- touches: [src/autoresume/bank/loader.py, tests/bank/test_loader.py]
- acceptance:
  - `load_bank(path)` returns the bank and its archetypes for a valid directory built in `tmp_path`
  - a YAML syntax error raises an error naming the file and line
  - a schema violation raises an error naming the file and the invalid field
  - a missing directory or `bank.yaml` raises a clear error, not a raw traceback from deep inside
- notes: The layout is in the decision record from P0.S5. Use the user's models as they are; do not change other files in `bank/`.

### P0.S8 — Fake example data
- goal: A small fake bank and fake archetypes for a fictional person, valid against the schema, for tests and demos without personal data.
- depends_on: [P0.S17]
- touches: [examples/bank/, tests/fixtures/, tests/test_fixtures.py]
- acceptance:
  - `examples/bank/` holds a bank of 2–3 experiences and 6–10 bullets, with FR and EN text for every entry, and 2 archetypes
  - `tests/fixtures/` holds a smaller bank and one archetype for unit tests
  - a test loads every example and fixture with the bank loaders without errors
  - all content is fictional

### P0.S9 — Three Typst layout directions
- goal: Three one-page resume layouts in Typst with hard-coded fake content, rendered to PDF, so you can pick a design before the real template is built.
- depends_on: [P0.S2]
- touches: [examples/layouts/]
- acceptance:
  - `examples/layouts/` has three `.typ` files and their rendered PDFs; each PDF is one page
  - text in each PDF is extractable with pypdf (real text, simple columns, ATS-friendly)
  - `examples/layouts/README.md` describes each direction in 2–3 lines
- test_first: false

### P0.S10 — [Human] Pick a layout direction
- goal: You choose one of the three layouts and list the changes you want, so the template is built once.
- depends_on: [P0.S9]
- acceptance:
  - the issue that closes this task names the chosen direction and lists the wanted changes as a checklist (e.g. margins, columns, section order, fonts)

### P0.S18 — Education in the bank schema
- goal: The bank has an `education` list (institution, degree, optional topic, start and end years), so the resume template prints degrees from the bank like everything else.
- depends_on: [P0.S8, P0.S17]
- touches: [src/autoresume/bank/schema.py, tests/bank/, examples/bank/bank.yaml, tests/fixtures/bank/bank.yaml, tests/test_fixtures.py]
- read_first: [docs/decisions/2026-11-23-bank-schema.md#decision, docs/decisions/2026-11-24-education-on-bank.md#decision]
- size: M
- acceptance:
  - `Bank` has a required `education` list; each entry has `institution` (non-empty string), `degree` (FR and EN text), an optional `topic` (FR and EN text), `start` (int year) and `end` (int year, omitted for an ongoing programme)
  - a year outside 1900–2100, or a `start` after the `end`, is rejected with an error naming the entry's institution
  - a bank without `education` is rejected with an error naming the field
  - `examples/bank/` and `tests/fixtures/` each have at least one fictional education entry with FR and EN text, and every bank built in the tests loads
  - the whole test suite and `ruff check` pass
- notes: `bank/schema.py` is a co-designed area. The user explicitly authorised an agent to write this model, for this task only, on 2026-11-24. Do not change other files in `bank/`.

### P0.S11 — Resume Typst template
- goal: The chosen layout as a Typst template that reads resume data instead of hard-coded text, in FR or EN.
- depends_on: [P0.S8, P0.S10, P0.S18]
- touches: [src/autoresume/render/templates/, tests/render/test_template.py]
- acceptance:
  - compiling the template with hand-built data matching the fake bank and each fake archetype gives a one-page PDF, in FR and in EN
  - text in the PDF is extractable with pypdf
  - the template prints each education entry (institution, degree, years) in FR and in EN
  - the PR description lists each checklist item from the P0.S10 issue and how it was addressed
- notes: Read the P0.S10 issue first: `gh issue list --state closed --search "P0.S10 in:title"`. The step that builds template data from a bank comes in P0.S12.

### P0.S12 — Render function and page count
- goal: A function that turns a bank and an archetype into a PDF through the template, with a proper FR/EN heading for every skill category, and a function that returns a PDF's page count, which later agents use to check the one-page limit.
- depends_on: [P0.S11]
- touches: [src/autoresume/render/__init__.py, src/autoresume/render/render.py, src/autoresume/render/headings.py, tests/render/test_render.py]
- read_first: [docs/decisions/2026-11-24-category-headings-table.md#decision, docs/decisions/2026-11-24-soft-skills-not-rendered.md#decision]
- acceptance:
  - `render(bank, archetype, lang, out)` writes a PDF for the fake bank and each fake archetype, in FR and EN
  - the PDF built from the fake bank contains each of its education entries
  - `page_count(pdf)` returns 1 for those outputs, and 2 for a resume the test builds to overflow the page
  - the template data has a `category_titles` entry for every skill category it contains, taken in the requested language from a table in `src/autoresume/render/headings.py` with these headings (EN / FR): audio "Audio" / "Audio", ml "Machine learning" / "Machine learning", mlops "MLOps & engineering" / "MLOps et ingénierie", programming "Programming" / "Programmation", music "Music" / "Musique", languages "Languages" / "Langues", data "Data" / "Données"
  - a category missing from the table gets a tidied heading (hyphens to spaces, first letter capitalized: `soft-skills` gives "Soft skills"), a warning naming the category is logged (checked with `caplog`), and the render does not fail
  - with a bank the test builds that has a `soft` skill, that skill is left out of the template data

### P0.S13 — `render` command
- goal: `autoresume render` exposes the render function on the command line, reading the bank from `AUTORESUME_DATA_DIR` by default.
- depends_on: [P0.S12]
- touches: [src/autoresume/cli.py, tests/test_cli_render.py]
- acceptance:
  - `uv run autoresume render --bank examples/bank --archetype <name> --lang en --out <file>` writes a one-page PDF
  - without `--bank`, the bank is read from `AUTORESUME_DATA_DIR`; if it is unset, the command exits non-zero with a clear message, not a traceback
  - an invalid bank exits non-zero and prints the validation errors

### P0.S14 — [Human] Fill the bank
- goal: You write your real experience bank in FR and EN in `autoresume-data`, starting with current experiences.
- depends_on: [P0.S1, P0.S17, P0.S18]
- acceptance:
  - `uv run python -c "from autoresume.bank import load_bank; load_bank('$AUTORESUME_DATA_DIR')"` runs without errors
  - `uv run python -c "from autoresume.bank import load_bank; b, _ = load_bank('$AUTORESUME_DATA_DIR'); assert len(b.education) >= 3"` runs without errors

### P0.S15 — [Human] Draft and refine the seed archetypes
- goal: With Claude, draft 3–4 seed archetypes from your filled bank, then refine them yourself, keeping both versions.
- depends_on: [P0.S13, P0.S14]
- acceptance:
  - 3–4 archetypes in `autoresume-data/archetypes/`, each in a drafted and a refined version
  - `uv run autoresume render` gives a one-page PDF for each refined archetype, in FR and EN
- notes: Candidates: audio ML research engineer, embedded/edge audio AI, real-time audio DSP and MIR, speech AI.

### P0.Z — Cleanup
- goal: Remove duplication and simplify the phase's code, with no change in behaviour.
- depends_on: [P0.S2, P0.S3, P0.S4, P0.S6, P0.S8, P0.S9, P0.S11, P0.S12, P0.S13, P0.S17, P0.S18]
- touches: [src/autoresume/render/, src/autoresume/cli.py, src/autoresume/bank/loader.py, tests/, scripts/]
- acceptance:
  - no duplicated helpers across the phase; all existing tests pass unchanged
  - `git diff --stat origin/main -- src/autoresume/bank/ ':!src/autoresume/bank/loader.py'` is empty
- test_first: false

### P0.D — Docs
- goal: A README that explains what autoresume is, how to install it and how to render a resume from the example bank, and a Phase 0 entry in the CHANGELOG.
- depends_on: [P0.S2, P0.S3, P0.S4, P0.S6, P0.S8, P0.S9, P0.S11, P0.S12, P0.S13, P0.S17, P0.S18]
- touches: [README.md, CHANGELOG.md]
- acceptance:
  - README covers install (`uv sync`), setting `AUTORESUME_DATA_DIR`, and `autoresume render` with the example bank
  - CHANGELOG has a Phase 0 entry
- agent: docs-writer

### P0.S16 — [Human] Phase 0 retro
- goal: You write what you learned in Phase 0 and what should change in the plan, before Phase 1 is planned.
- dropped: true
- reason: folded into Phase 1 planning
- depends_on: [P0.Z, P0.D, P0.S15]
- acceptance:
  - `docs/retros/phase-0.md` exists with what you learned and what changed in the plan

## Phase 1 — Single structured call

### P1.S1 — [Human] OpenRouter key and data-retention check
- goal: You create an OpenRouter API key and check that its data policy, and that of the providers you will route to, is acceptable for your bank, so personal data only goes where you agreed.
- depends_on: []
- acceptance:
  - the variable OPENROUTER_API_KEY is set in your shell (never paste its value into the plan, an issue or a PR)
  - the issue closing this task says which OpenRouter privacy settings you chose (for example, no providers that train on prompts) and which models you will try

### P1.S2 — OpenRouter client and call log
- goal: A thin client over the `openai` SDK pointed at OpenRouter, which sends a chat request, returns the text with its usage, and logs every call as one JSONL line, so later tasks call one interface and every call is costed.
- depends_on: []
- touches: [src/autoresume/llm/, tests/llm/, pyproject.toml, uv.lock]
- read_first: [docs/decisions/2026-11-25-openrouter-first-provider.md#decision]
- acceptance:
  - `LLMClient.complete(messages, model=, step=, json_schema=None)` returns a result with the text, input and output tokens, cost in USD (or None when the response has none) and latency in seconds
  - with `json_schema` given, a test with a fake transport asserts the request body has a `response_format` carrying that schema
  - each call appends one JSON line to the log file with provider, model, input and output tokens, cost, latency and step name, and no prompt or response text
  - the log file defaults to `$AUTORESUME_DATA_DIR/logs/llm.jsonl`; with AUTORESUME_DATA_DIR unset and no log path given, an error names the variable
  - a missing OPENROUTER_API_KEY raises an error that names the variable
  - tests use a fake HTTP transport or a fake client; `uv run pytest` makes no network call
- notes: Use the `openai` SDK with OpenRouter's base URL; no other LLM library. Also provide a `FakeLLMClient` that returns queued responses and records the requests, for the agent and CLI tests.

### P1.S3 — Tailoring decision options
- goal: A short proposal with two or three shapes for the JSON the model returns (the tailoring decision), so you can pick one before any tests are written.
- depends_on: []
- touches: [docs/proposals/tailoring-decision.md]
- read_first: [src/autoresume/bank/schema.py, docs/decisions/2026-10-06-selection-over-generation.md, docs/design.md#design principles]
- acceptance:
  - `docs/proposals/tailoring-decision.md` describes each option with a YAML or JSON example built from the fake bank in `examples/bank`
  - one option expresses the decision as a variant `Archetype` (`extends` plus `ListDelta`), so `render` can use it unchanged
  - each option says how a validator rejects a bullet, project or skill id that is not in the bank, and how it caps the number of bullets changed versus the archetype (the drift budget)
  - the proposal ends with a recommendation and its trade-offs
- test_first: false

### P1.S4 — [Human] Choose the tailoring decision shape
- goal: You pick the shape of the tailoring decision, so the tests, your code and the `tailor` command share one format.
- depends_on: [P1.S3]
- acceptance:
  - a decision record `docs/decisions/<date>-tailoring-decision.md` names the chosen shape, the drift cap and the rejected options

### P1.S5 — Tests, stub and brief for the tailoring decision model
- goal: Failing tests, a `TODO(PA)` stub and a learning brief for the Pydantic model of the tailoring decision, so you can write it against a clear spec with guidance.
- depends_on: [P1.S4]
- touches: [src/autoresume/agents/__init__.py, src/autoresume/agents/decision.py, tests/agents/__init__.py, tests/agents/test_decision.py, docs/learning/P1.S6.md]
- read_first: [docs/decisions/2026-11-25-core-by-user-plumbing-by-agents.md#decision]
- acceptance:
  - a stub of the decision model in `src/autoresume/agents/decision.py`, in the shape chosen in P1.S4, with a docstring of the expected behaviour and `TODO(PA)`, and no validation logic
  - tests cover: an unknown bullet, project or skill id is rejected; more bullet changes than the drift cap are rejected; a valid decision built from the fake bank is accepted
  - each test has a one-line docstring; every test is marked `xfail(strict=True)` and `uv run pytest` passes
  - `docs/learning/P1.S6.md` explains Pydantic validators with outside context (the bank), links the Pydantic docs and lists common traps, with no solution code
- test_first: false

### P1.S6 — [Human] Write the tailoring decision model
- goal: You write the Pydantic model of the tailoring decision, which rejects any id missing from the bank and any change beyond the drift cap, so no claim can leave the bank.
- depends_on: [P1.S5]
- acceptance:
  - every test in `tests/agents/test_decision.py` passes with its xfail marker removed
  - PR titled `P1.S6: …`, reviewed by pr-reviewer, merged
- notes: Coached: read `docs/learning/P1.S6.md`; Bob coaches by levels (hint, explanation, example) and writes none of the code.

### P1.S7 — Tests, stubs and brief for the tailoring call
- goal: Failing tests, `TODO(PA)` stubs, fake job descriptions and a learning brief for `tailor`, the call that turns a job description into a checked decision, so you can write it with guidance.
- depends_on: [P1.S2, P1.S5]
- touches: [src/autoresume/agents/tailor.py, tests/agents/test_tailor.py, tests/fixtures/jds/, docs/learning/P1.S8.md]
- read_first: [docs/decisions/2026-11-25-core-by-user-plumbing-by-agents.md#decision]
- acceptance:
  - a stub `tailor(jd, bank, archetype, client, model)` in `src/autoresume/agents/tailor.py` with a docstring of the expected behaviour and `TODO(PA)`, and no implementation
  - tests, using `FakeLLMClient`, cover: a valid response returns a decision; an invalid response is retried with the validation error sent back to the model; after 2 failed retries it raises an error carrying the last validation errors; the request passes the decision's JSON schema
  - `tests/fixtures/jds/` holds 3 fake job descriptions, each with one valid response written by hand from the fake bank (no real job description, no real model output)
  - each test has a one-line docstring; every test is marked `xfail(strict=True)` and `uv run pytest` passes
  - `docs/learning/P1.S8.md` explains structured outputs, retrying with error feedback and prompt layout, links the API docs and lists common traps, with no solution code
- test_first: false

### P1.S8 — [Human] Write the prompt and the validate-and-retry call
- goal: You write the tailoring prompt and the loop that calls the model, validates its JSON against the decision model and retries with the errors, so one call turns a job description into a checked decision.
- depends_on: [P1.S6, P1.S7]
- acceptance:
  - every test in `tests/agents/test_tailor.py` passes with its xfail marker removed
  - PR titled `P1.S8: …`, reviewed by pr-reviewer, merged
- notes: Coached: read `docs/learning/P1.S8.md`; Bob coaches by levels (hint, explanation, example) and writes none of the code.

### P1.S9 — Render a tailoring decision
- goal: A function that applies a tailoring decision to its archetype and renders the result, reporting the page count, so the `tailor` command only has to wire steps together.
- depends_on: [P1.S6]
- touches: [src/autoresume/render/tailored.py, tests/render/test_tailored.py]
- read_first: [src/autoresume/render/render.py]
- acceptance:
  - `render_decision(bank, archetype, decision, lang, out)` writes a PDF for each hand-written response in `tests/fixtures/jds/` and returns its page count
  - the bullets in the PDF follow the decision's order, not the archetype's
  - a decision that overflows the page returns 2 and still writes the PDF
- notes: Lives in `render/`, not `agents/`.

### P1.S10 — `tailor` command
- goal: `autoresume tailor` reads a job description, calls `tailor`, renders the resume and saves everything in a new application folder, so one command goes from job description to resume.
- depends_on: [P1.S7, P1.S9]
- touches: [src/autoresume/cli.py, tests/test_cli_tailor.py]
- read_first: [src/autoresume/cli.py, docs/design.md#tech stack and repo]
- acceptance:
  - `uv run autoresume tailor --jd <file> --archetype <id> --lang en --name <slug>` creates `$AUTORESUME_DATA_DIR/applications/<yyyy-mm-dd>_<slug>/` with `job_description.md`, `decision.json` and `resume.pdf`
  - `--model` picks the model, with a default set in one place in the code
  - the command prints the model, tokens and cost of the call
  - a resume over one page exits non-zero with a message giving the page count; the folder is still written
  - an existing folder is never overwritten: the command exits non-zero
  - tests replace `tailor` and the client with fakes, so they pass while P1.S8's tests are still xfail

### P1.S11 — [Human] First real runs and model comparison
- goal: You tailor your resume to two real job descriptions with two or three models, and note cost and quality, to pick Phase 1's default model.
- depends_on: [P1.S1, P1.S8, P1.S10, P0.S15]
- acceptance:
  - two application folders in `autoresume-data/applications/`, each with a one-page `resume.pdf`
  - `autoresume-data/notes/phase-1-models.md` compares the models tried (cost per run from the log, quality in your words) and names the default
  - the default model in the code matches it (a `Q-` PR if it changed)

### P1.S12 — Tests, stubs and brief for the add-experience interview
- goal: Failing tests, `TODO(PA)` stubs and a learning brief for the two interview steps behind `add-experience`: `next_question`, which asks or says it has enough, and `draft`, which proposes or revises a valid bank entry about the job being discussed.
- depends_on: [P1.S2, P1.S5]
- touches: [src/autoresume/agents/interview.py, tests/agents/test_interview.py, docs/learning/P1.S13.md]
- read_first: [src/autoresume/bank/schema.py, docs/decisions/2026-11-25-core-by-user-plumbing-by-agents.md#decision, docs/decisions/2026-12-03-add-experience-interview-flow.md#decision]
- acceptance:
  - `src/autoresume/agents/interview.py` defines the data types `Question(text)`, `ReadyToDraft(reason)` and `Draft` (the entry, its `parent_id` and its `new_skills`), the exception `InterviewError` and `MAX_DRAFT_RETRIES = 2`, with no logic
  - a stub `next_question(history, bank, client, model)` returns either a `Question` or a `ReadyToDraft`, with a docstring of the expected behaviour (the history always starts with the user's summary) and `TODO(PA)`, and no implementation
  - a stub `draft(history, bank, client, model)` returns a validated `Draft`: either a new experience or project with its bullets, or a list of new bullets with one `parent_id` naming an existing experience or project, plus the `new_skills` those bullets need; docstring and `TODO(PA)`, no implementation
  - tests, using `FakeLLMClient`, cover: `next_question` returns a question; `next_question` returns `ReadyToDraft` when the model says it has enough; `draft` returns a valid draft; a draft adding a new skill in an existing category (one already used by a skill in the bank) is accepted; a draft is rejected when it reuses an id of the bank (entry, bullet or skill), when two items in the draft share an id, when it lacks its FR or EN text, when it tags a skill that is neither in the bank nor in `new_skills`, when it gives a new skill a category no bank skill uses, or when its `parent_id` names no experience or project; an invalid draft is retried with the validation error, and after 2 failed retries `InterviewError` is raised; when the history ends with the user's feedback on a previous draft, `draft` sends that feedback to the model and returns the new draft
  - each test has a one-line docstring; every test is marked `xfail(strict=True)` and `uv run pytest` passes
  - `docs/learning/P1.S13.md` explains conversation state, when to stop asking (the model proposes, the user decides), validating structured output and revising from feedback, links the API docs and lists common traps, with no solution code
- test_first: false
- notes: Depends on P1.S5 only because P1.S5 creates the `agents/` package. Reworked by the interview-flow plan change while its PR #40 was open: that PR gets a fix round to this spec.

### P1.S13 — [Human] Write the interview step
- goal: You write `next_question` and `draft`, so the model interviews you after your summary, proposes to stop when it has enough, and drafts and revises a valid bank entry about that job.
- depends_on: [P1.S12]
- acceptance:
  - every test in `tests/agents/test_interview.py` passes with its xfail marker removed
  - PR titled `P1.S13: …`, reviewed by pr-reviewer, merged
- notes: Coached: read `docs/learning/P1.S13.md`; Bob coaches by levels (hint, explanation, example) and writes none of the code. How many questions per turn and when to propose stopping are prompt choices left to you.

### P1.S14 — Bank writer for interview drafts
- goal: A writer that saves a confirmed interview draft into `bank.yaml`, keeping everything else and its comments, and restores the file if the bank no longer loads, so `add-experience` never leaves a broken bank.
- depends_on: [P1.S12]
- touches: [src/autoresume/bank/writer.py, tests/bank/test_writer.py]
- read_first: [src/autoresume/bank/loader.py, docs/decisions/2026-11-23-bank-schema.md#decision, docs/decisions/2026-12-03-add-experience-interview-flow.md#decision]
- acceptance:
  - a function in `src/autoresume/bank/writer.py` takes a bank path and a `Draft` and writes it: a new experience or project is appended to its list, new bullets go under their existing experience or project, and new skills are appended to the skill list
  - other entries and YAML comments are kept, and `load_bank` on the result succeeds
  - if `load_bank` fails after the write, the file is restored byte for byte and the error is raised
  - tests in `tests/bank/test_writer.py` cover each of the three insert places, comment keeping and the restore, on a copy of the fake bank in `tests/fixtures/`
- notes: Keeping YAML comments may need `ruamel.yaml`; add it with `uv add` if so. `bank/writer.py` is agent-owned, like `loader.py`.

### P1.S15 — `add experience` and `add project` commands
- goal: `autoresume add experience` and `autoresume add project` take your summary, run the questions, then draft and revise the entry with you until you save it to the bank, so the bank grows without hand-editing YAML.
- depends_on: [P1.S10, P1.S12, P1.S14]
- touches: [src/autoresume/cli.py, tests/test_cli_add.py]
- read_first: [docs/decisions/2026-12-03-add-experience-interview-flow.md#decision]
- acceptance:
  - `autoresume add --help` lists both `experience` and `project` subcommands
  - the command first asks for your summary, with no model call, then loops on `next_question`: prints the question and reads your answer; the answer `done` ends the questions; on `ReadyToDraft` it shows the reason and asks `Draft now? [y/n]`, where `n` goes back to the questions
  - before calling `draft`, the command adds a system message to the history naming the expected entry type (`Experience` or `Project`); the history passed to the fake `draft` in tests contains the type name
  - it then shows the entry and any new skills in FR and EN, and asks `[s]ave, [r]evise or [c]ancel`; `r` reads your feedback, adds it to the history and calls `draft` again, until you save or cancel
  - if the draft is a full entry whose type does not match the command, the command prints an error, appends it to the history and calls `draft` again; after 2 type mismatches the command exits non-zero; bullets-only drafts are always accepted
  - `s` calls the P1.S14 writer; if it raises, the command exits non-zero with the error
  - `c` writes nothing
  - tests use Typer's `CliRunner` with scripted input and replace `next_question`, `draft` and the writer with fakes; tests cover `add experience`, `add project`, the type-mismatch retry and the mismatch cap, so they pass while P1.S13's tests are still xfail

### P1.Z — Cleanup
- goal: Remove duplication and simplify the phase's agent-written code, with no change in behaviour.
- depends_on: [P1.S2, P1.S3, P1.S5, P1.S7, P1.S9, P1.S10, P1.S12, P1.S14, P1.S15]
- touches: [src/autoresume/llm/, src/autoresume/cli.py, src/autoresume/render/, src/autoresume/bank/writer.py, tests/]
- acceptance:
  - no duplicated helpers across the phase; all existing tests pass unchanged
  - `gh pr diff <n> --name-only` lists no file under `src/autoresume/agents/` and not `src/autoresume/bank/schema.py`
- test_first: false
- notes: Deliberately does not wait for the [Human] code tasks; it leaves your code alone.

### P1.D — Docs
- goal: README sections for `tailor`, `add experience` and `add project` with the OpenRouter setup, and a Phase 1 entry in the CHANGELOG.
- depends_on: [P1.S2, P1.S3, P1.S5, P1.S7, P1.S9, P1.S10, P1.S12, P1.S14, P1.S15]
- touches: [README.md, CHANGELOG.md]
- acceptance:
  - README covers setting OPENROUTER_API_KEY, `autoresume tailor`, `autoresume add experience` and `autoresume add project`, and where the call log is written
  - CHANGELOG has a Phase 1 entry
- agent: docs-writer

## Phase 2 — Agent loop

### P2.S1 — Tool calls in the LLM client
- goal: `LLMClient.complete` can send tool definitions and return the model's tool calls next to its text, and `FakeLLMClient` can replay scripted tool calls, so the tailoring loop can be written and tested without real calls.
- depends_on: []
- touches: [src/autoresume/llm/, tests/llm/]
- read_first: [src/autoresume/llm/client.py]
- acceptance:
  - `complete(messages, model=..., step=..., tools=[...])` sends the tools in OpenAI format and returns an `LLMResult` whose `tool_calls` holds each call's id, name and parsed JSON arguments, plus the finish reason
  - a tool call whose arguments are not valid JSON is returned with its raw arguments and a parse error, not raised
  - without `tools`, behaviour is unchanged and every existing test passes unchanged
  - the JSONL log line records the names of the tool calls in the reply
  - `FakeLLMClient` accepts scripted replies that contain tool calls and records the messages it received; tests cover a text reply, a reply with two tool calls and malformed arguments
- test_first: true

### P2.S2 — Report the text size the template settled on
- goal: Rendering a decision can also report the body text size the template chose, so the loop can tell a comfortable one-page fit from a cramped one at the 9pt minimum.
- depends_on: []
- touches: [src/autoresume/render/, tests/render/, tests/fixtures/render/]
- read_first: [src/autoresume/render/templates/resume.typ, src/autoresume/render/tailored.py]
- acceptance:
  - a new `render_decision_report(bank, archetype, decision, lang, out)` writes the PDF and returns its page count and the body size in points; `render_decision` keeps its signature and behaviour
  - `tests/fixtures/render/` holds three decisions on the fake bank, `short.json`, `medium.json` and `overflow.json`; they report 11pt and 1 page, a size strictly between 9pt and 11pt and 1 page, and 9pt with 2 or more pages
  - the size is read from the compiled document (for example a Typst `metadata` value and a query), not recomputed in Python
- test_first: true

### P2.S12 — Report the blank left in each column
- goal: Rendering a decision also reports how much of the page each column leaves empty once the gaps are at their cap, so the loop can tell a too-empty page from a well-filled one at 11pt.
- depends_on: [P2.S2]
- touches: [src/autoresume/render/, tests/render/, tests/fixtures/render/]
- read_first: [src/autoresume/render/templates/resume.typ, src/autoresume/render/tailored.py, docs/decisions/2026-12-10-tailoring-fit-range.md#decision]
- acceptance:
  - `render_decision_report` returns a `FitReport` with `pages`, `body_size`, `blank_main` and `blank_side`, each blank being the empty height of that column on page 1 as a fraction of the page's content height, between 0 and 1; the blanks are read from the compiled document like the body size, not recomputed in Python
  - a new fixture `tests/fixtures/render/sparse.json` (most bullets removed) reports 1 page, 11pt and `blank_main` above 0.2; `medium.json` reports `blank_main` and `blank_side` below 0.05; `overflow.json` reports 0 for both blanks (page 1 is full)
  - the existing tests of `render_decision_report` are updated to the new return type and still check the same values; `render_decision` keeps its signature and behaviour
- test_first: true
- notes: If a measured value misses a bound above, change the fixture's content, not the bound.

### P2.S16 — The fit range and its verdict
- goal: A `FitRange` holds the limits of a good page and judges a `FitReport` as ok, cramped or too empty, so the tools and the stop rule share one verdict.
- depends_on: [P2.S12]
- touches: [src/autoresume/render/fit.py, tests/render/test_fit.py]
- read_first: [docs/decisions/2026-12-10-tailoring-fit-range.md#decision]
- acceptance:
  - `FitRange` in `src/autoresume/render/fit.py` holds `min_body_size` (default 10.0), `max_blank_main` and `max_blank_side` (default 0.10 each)
  - `FitRange.check(report)` returns a `FitVerdict` with `status` (`"ok"`, `"cramped"` or `"too_empty"`) and `column` (`"main"`, `"side"` or None); a report with more than one page is not judged (`ValueError`); `cramped` wins over `too_empty`, and `main` wins over `side` when both columns are too empty; each case is tested
- size: S
- test_first: true

### P2.S13 — Fit calibration script
- goal: A script renders a series of resumes from your real bank, from dense to sparse, and writes a table of their fit numbers with an empty label column, so you can label them and we read the good range from your labels.
- depends_on: [P2.S12]
- touches: [scripts/calibrate_fit.py, tests/test_calibrate_fit.py]
- read_first: [scripts/try_interview.py, src/autoresume/agents/decision.py]
- acceptance:
  - `uv run python scripts/calibrate_fit.py` reads the bank from `AUTORESUME_DATA_DIR` and exits non-zero with a message when it is unset; it writes only under `$AUTORESUME_DATA_DIR/calibration/<YYYY-MM-DD>/`
  - for each archetype and each of `fr` and `en`, it renders the archetype's own selection, then up to 4 variants each adding one more bank bullet (bullets not yet selected, in bank order), then up to 4 variants each removing one more bullet (from the end of the archetype's selection), ignoring the drift limit; each PDF is named `<archetype>-<lang>-<variant>.pdf` with variants such as `base`, `add2`, `remove3`
  - `fit.csv` has one row per PDF with the columns `file, archetype, lang, variant, pages, body_size, blank_main, blank_side, label`, where `label` is empty
  - a test runs the script on the fake bank in a temporary data dir and checks the file names and the CSV rows; no file is written inside the repo
- test_first: true
- notes: Privacy: the PDFs and the CSV hold real resume content and must stay in the data dir.

### P2.S14 — [Human] Label the calibration resumes
- goal: You look at the calibration PDFs and label each one, so the limits of a good page (minimum body size, maximum blank per column) come from what you find readable.
- depends_on: [P2.S13]
- acceptance:
  - every row of `fit.csv` has a `label` of `too_dense`, `good` or `too_empty` (the file stays in `autoresume-data`)
  - the issue closing this task gives the minimum body size and the maximum blank for the main column and the sidebar read from the labels, and the rows that contradict them, if any

### P2.S15 — Set the fit range from the labels
- goal: The `FitRange` defaults take the values you read from the labelled calibration, so the loop aims for pages you find readable.
- depends_on: [P2.S16, P2.S14]
- touches: [src/autoresume/render/fit.py, tests/render/test_fit.py]
- acceptance:
  - the defaults of `FitRange` equal the values given in the issue closing P2.S14, and a test pins them
- size: S

### P2.S3 — Read-only tools for the tailoring loop
- goal: The functions the model may call to look around (search the bank, render a draft and report its fit, check drift), their argument schemas, their OpenAI-format definitions and a dispatcher, so the loop you write only routes calls and results.
- depends_on: [P2.S16]
- touches: [src/autoresume/agents/tools.py, tests/agents/test_tools.py]
- read_first: [src/autoresume/agents/decision.py, docs/decisions/2026-12-10-tailoring-fit-range.md#decision]
- acceptance:
  - `search_bank(query)` matches case-insensitively as a substring of the text, tags or skills of bullets, projects and skills, and returns their ids and text; tests check the exact id list for at least two queries on the fake bank
  - `render_draft` returns the page count, the body size, the blank of each column, the verdict of the tool context's `FitRange` and a one-line hint for a page outside the range (remove content when cramped; add content to the named column when too empty); `check_drift` returns the added and removed bullet ids, the drift and the limit
  - each tool validates its JSON arguments with a Pydantic model and returns a JSON-serialisable dict; invalid arguments return an error dict instead of raising
  - `tool_specs()` builds OpenAI-format tool definitions from the argument models, taking each description from `TOOL_DESCRIPTIONS`, a dict whose values are `TODO(PA)` placeholders
  - `run_tool(name, arguments, context)` dispatches by name; an unknown name returns an error dict
- test_first: true
- notes: Plumbing: the descriptions the model reads are prompt text and stay `TODO(PA)` for P2.S6.

### P2.S4 — The submit tool and its stop rule
- goal: The `submit_decision` tool, which validates the final decision and applies the stop rule of the decision record (a fit range and a refusal budget), so the loop knows when the model is done.
- depends_on: [P2.S3]
- touches: [src/autoresume/agents/tools.py, tests/agents/test_tools.py]
- read_first: [docs/decisions/2026-12-10-tailoring-fit-range.md#decision, docs/decisions/2026-12-01-tailoring-decision.md#decision]
- acceptance:
  - an invalid decision returns the validation errors; a decision on 2 or more pages is always refused with its page count
  - a valid one-page decision inside the tool context's `FitRange` returns "accepted" with `flag` null
  - a valid one-page decision outside the range is refused with its verdict (`cramped` or `too_empty`, and the column) and the hint, and the tool context's `refusals` count goes up by one; once `refusals` reaches `max_refusals` (default 2, from the tool context), the next valid one-page submission is accepted whatever its fit, with `flag` set to its verdict; a test covers three out-of-range submissions in a row
  - `refusals` lives in the tool context, which is created fresh (at 0) for each loop run; tested
  - `submit_decision` is registered in `tool_specs()` and `run_tool` with a `TODO(PA)` description
- test_first: true

### P2.S5 — Tests, stub and brief for the tailoring loop
- goal: Failing tests, a `TODO(PA)` stub and a learning brief for `tailor_loop`, the hand-written tool loop that turns a job description into a one-page decision, so you can write it in P2.S6 with guidance.
- depends_on: [P2.S1, P2.S4]
- touches: [src/autoresume/agents/loop.py, tests/agents/test_loop.py, docs/learning/P2.S6.md]
- read_first: [docs/decisions/2026-11-25-core-by-user-plumbing-by-agents.md#decision, docs/decisions/2026-12-10-tailoring-fit-range.md#decision]
- acceptance:
  - a stub `tailor_loop(jd, bank, archetype, client, model, limits)` in `src/autoresume/agents/loop.py` with a docstring of the expected behaviour and `TODO(PA)`, and no implementation; `LoopLimits` holds the maximum turns (default 12), the maximum cost (default 0.50 USD), the fit range (default `FitRange()`) and the maximum refusals (default 2)
  - tests, with a scripted `FakeLLMClient`, cover: each tool call is answered by a tool message carrying its call id; a tool error goes back to the model and is not raised; the loop stops on an accepted `submit_decision`; it raises an error carrying the trace when the turn or cost limit is reached; it returns the decision and a trace (turns, tool calls, total cost, final pages, body size, blanks and fit flag)
  - each test has a one-line docstring; every test is marked `xfail(strict=True)` and `uv run pytest` passes
  - `docs/learning/P2.S6.md` explains tool calling, message history with tool results, stopping conditions and error handling, links the OpenRouter and OpenAI tool-calling docs and lists common traps, with no solution code
- test_first: false

### P2.S6 — [Human] Write the tool descriptions and the tailoring loop
- goal: You write the descriptions the model reads for each tool and the loop that sends requests, runs the tool calls, feeds results back and stops, so the model fits the resume to one page by itself.
- depends_on: [P2.S5]
- acceptance:
  - every test in `tests/agents/test_loop.py` passes with its xfail marker removed
  - no `TODO(PA)` is left in `TOOL_DESCRIPTIONS` or `src/autoresume/agents/loop.py`
  - PR titled `P2.S6: …`, reviewed by pr-reviewer, merged
- notes: Coached: read `docs/learning/P2.S6.md`; Bob coaches by levels (hint, explanation, example) and writes none of the code.

### P2.S7 — `tailor --loop`
- goal: `autoresume tailor --loop` runs the tailoring loop instead of the single call and saves its trace in the application folder, so both can be compared on the same job descriptions.
- depends_on: [P2.S5]
- touches: [src/autoresume/cli.py, tests/test_cli_tailor.py]
- read_first: [src/autoresume/cli.py]
- acceptance:
  - without `--loop`, `tailor` behaves as before and its existing tests pass unchanged
  - with `--loop`, the model comes from the existing `--model` option, and `--max-turns`, `--max-cost`, `--min-size` and `--max-refusals` override the `LoopLimits` defaults; a test checks the values reach `tailor_loop`
  - the application folder holds the same files as the single call plus `trace.json` (turns, tool calls by name, cost, final pages, body size, blanks and fit flag)
  - a loop error exits non-zero with its message and still writes `trace.json`
  - tests replace `tailor_loop` with a fake; no real LLM call
- test_first: true

### P2.S8 — Cached tokens in the call log
- goal: The call log records cached and cache-write tokens, and messages carrying `cache_control` blocks pass through the client unchanged, so prompt caching can be added and measured.
- depends_on: [P2.S1]
- touches: [src/autoresume/llm/client.py, tests/llm/]
- acceptance:
  - the JSONL log line records cached prompt tokens and cache-write tokens when the provider's usage reports them, and null otherwise; tested with fake usage
  - messages whose content is a list of blocks carrying `cache_control` reach the API unchanged; tested
- size: S
- notes: Comes from issue #63.

### P2.S9 — Tests and brief for prompt caching
- goal: Failing tests and a learning brief that guide you, in P2.S10, in caching the bank prefix of interview and loop requests, so repeated calls pay the cheaper cached rate.
- depends_on: [P2.S5, P2.S8]
- touches: [tests/agents/test_interview_caching.py, tests/agents/test_loop_caching.py, docs/learning/P2.S10.md]
- read_first: [src/autoresume/agents/interview.py]
- acceptance:
  - new tests marked `xfail(strict=True)`, each with a one-line docstring, check that interview requests and loop requests put a cache breakpoint right after the bank and before anything that changes between calls; `uv run pytest` passes
  - `docs/learning/P2.S10.md` explains prompt caching for Anthropic models through OpenRouter (breakpoints, minimum prefix length, write and read pricing, lifetime), how to measure the gain from the call log, and common traps, with no solution code
- test_first: false

### P2.S10 — [Human] Cache the bank prefix and measure the gain
- goal: You place the cache breakpoints in the interview and loop requests and measure tokens and cost before and after, so you learn how caching works and what it saves here.
- dropped: true
- reason: prompt caching postponed; the issue Q-prompt-caching tracks it
- depends_on: [P2.S6, P2.S9]
- acceptance:
  - every test in `tests/agents/test_interview_caching.py` and `tests/agents/test_loop_caching.py` passes with its xfail marker removed; PR titled `P2.S10: …`, reviewed by pr-reviewer, merged
  - the issue closing this task gives cached tokens and cost before and after for one interview and one loop run on the same input, and issue #63 is closed with a link to it
- notes: Coached: read `docs/learning/P2.S10.md`.

### P2.S11 — [Human] Compare the loop with the single call
- goal: You run the loop and the single call on the same real job descriptions and decide whether the loop becomes the default, so phase 3 builds on the better one.
- depends_on: [P2.S7, P2.S15, P2.S19]
- acceptance:
  - the issue closing this task gives, for at least 2 real job descriptions: pages, body size, blanks, fit flag, turns, cost and your judgment of each result (notes kept in `autoresume-data`, never in this repo)
  - it says whether `--loop` becomes the default and whether the fit range, the maximum refusals or the turn and cost limits change; each change is filed as a `Q-` issue
- notes: Use `scripts/compare_tailor.py` for the runs and read the transcripts for the judgment. Run after calibration so costs and fit limits match what you will use from now on. Flagged results show where giving the model template parameters (gap cap, size range) could help.

### P2.S18 — Transcript of every model call in `tailor`
- goal: You can read what the single call and the loop did, call by call, so your comparison in P2.S11 rests on the full exchanges and not only on totals.
- depends_on: [P2.S7]
- touches: [src/autoresume/llm/client.py, src/autoresume/cli.py, tests/]
- acceptance:
  - `autoresume tailor --transcript`, with or without `--loop`, writes `transcript.jsonl` in the application folder: one line per model call with the step name, the full messages sent (tool results included), the reply text and each tool call with its arguments; without `--transcript` no such file is written; tested with a fake client
  - a test asserts the transcript path is inside `AUTORESUME_DATA_DIR`
  - lines are written as calls happen, so a loop stopped by a limit keeps its transcript next to `trace.json`; tested
  - the call log `llm.jsonl` and its fields are unchanged
  - the capture is logging plumbing in the client: no prompt changes, and `gh pr diff <n> --name-only` lists no file under `src/autoresume/agents/` other than `tools.py`
- size: S

### P2.S19 — Script comparing the single call and the loop
- goal: One command runs both modes on the same job descriptions and prints their results side by side, so P2.S11 is quick to run and to repeat later.
- depends_on: [P2.S15, P2.S18]
- touches: [scripts/compare_tailor.py, tests/test_compare_tailor.py]
- acceptance:
  - `uv run python scripts/compare_tailor.py --archetype <id> --jd <file> [--jd <file> ...]` runs, for each job description, the single call and the loop with transcripts, into two application folders under `AUTORESUME_DATA_DIR`, and prints one row per run: the `FitReport` fields (`pages`, `body_size`, `blank_main`, `blank_side`), the `FitRange` verdict status, turns and cost
  - the single call's row is measured with `render_decision_report` and `FitRange().check`, as the loop's is; a test asserts the single-call row's status equals `FitRange().check` on the report of a known decision
  - the printed table holds numbers and folder names only, no resume or job description text
  - the script's tests replace both tailoring functions with fakes; no real LLM call
  - `gh pr diff <n> --name-only` lists no file under `src/`
- size: S

### P2.S20 — check_drift reports the bullet growth limit
- goal: `check_drift` and the decision validator agree on the bullet limits, so the loop stops trying drafts that `render_draft` will reject.
- depends_on: [P2.S19]
- touches: [src/autoresume/agents/tools.py, tests/agents/test_tools.py]
- acceptance:
  - `check_drift` also returns the net growth (bullets added minus removed) and its limit (base + 2, the value the decision validator uses), and `over_limit` is true when either limit is exceeded; tested with a decision adding 3 bullets and removing none
  - a test builds a decision one bullet over the growth limit and checks that both `check_drift` flags it and the decision validator rejects it, so the two limits cannot drift apart
  - `gh pr diff <n> --name-only` lists no file under `src/autoresume/agents/` other than `tools.py`, and `TOOL_DESCRIPTIONS` is unchanged
- size: S
- notes: Comes from issue #100. The tool description is your text: P2.S22 updates it.

### P2.S21 — Tests and brief for a loop that always ends with a decision
- goal: Failing tests and a learning brief that guide you, in P2.S22, in making the loop end with its best draft and a stop reason instead of no decision.
- depends_on: [P2.S20]
- touches: [tests/agents/test_loop_stuck.py, docs/learning/P2.S22.md]
- read_first: [src/autoresume/agents/loop.py, src/autoresume/agents/tools.py]
- acceptance:
  - new tests marked `xfail(strict=True)`, each with a one-line docstring, using a fake client that never calls `submit_decision`, check that: when the turn or cost limit is reached, `tailor_loop` returns the rendered one-page draft with the least blank and its fit flag instead of raising; the trace records a stop reason (submitted, turn limit or cost limit); a run where no draft rendered to one page still raises `LoopLimitError`; `uv run pytest` passes
  - one more test in `tests/agents/test_loop_stuck.py`, also `xfail(strict=True)` with a one-line docstring, checks that the tool descriptions name both bullet limits and tell the model to submit its best draft when it cannot reach the fit range
  - `docs/learning/P2.S22.md` explains why the model never submitted in the P2.S11 runs (issue #107), stop conditions and graceful degradation in agent loops, how to word "give up and submit" in tool descriptions, and common traps, with no solution code
- size: M

### P2.S22 — [Human] The loop ends with its best draft and says why
- goal: You make the loop always give a usable resume and a reason when it cannot fit, so `--loop` can become the default without ever leaving you with nothing.
- depends_on: [P2.S21]
- acceptance:
  - every test in `tests/agents/test_loop_stuck.py` passes with its xfail marker removed; PR titled `P2.S22: …`, reviewed by pr-reviewer, merged
  - a rerun of `scripts/compare_tailor.py` on the three job descriptions that failed in P2.S11 gives a decision for each loop run; the issue closing this task gives, for each of the three, the loop row (pages, body size, blanks, fit flag, turns, cost) and the stop reason, and issue #101 is closed with a link to it
- notes: Coached: read `docs/learning/P2.S22.md`.

### P2.S24 — [Human] A project must show bullets
- goal: A tailoring decision that adds a project without any of its bullets is rejected with a clear message, so a resume never shows an empty project heading, and the prompts tell the model how a project gets its bullets.
- depends_on: [P2.S22]
- touches: [src/autoresume/agents/decision.py, src/autoresume/agents/loop.py, src/autoresume/agents/tailor.py, tests/agents/]
- acceptance:
  - the decision validator rejects a decision whose resolved projects include one with none of its bullets in the resolved bullet list, and the error names the project and says to add its bullet ids in `bullets.add`; tested with a decision adding `hodegos` without its bullets, one adding it with a bullet, and an archetype's own projects (unchanged decisions still validate)
  - the system prompts of the loop and of the single call both say that a project shows only the bullets listed in `bullets` and that adding a project means adding some of its bullet ids; the existing prompt tests pass; the single call's behaviour is otherwise unchanged
  - `uv run pytest` and `uv run ruff check` pass; existing fixtures changed only if one used an empty project
- size: M
- notes: Comes from the P2.S22 rerun, where the loop added `hodegos` with no bullets in all three runs and the "least blank" rule ranked that draft best, because the empty heading fills part of the column. Core `agents/` code, so it keeps the `[Human]` tag; the user declined it in advance, so `/play` starts a task-runner on it without asking again.

### P2.S25 — [Human] The loop submits its best draft and stops wasting turns
- goal: In the loop, the model knows its refusals are limited and submits again, and is not pushed to add skills that shrink the body text.
- depends_on: [P2.S24]
- touches: [src/autoresume/agents/loop.py, src/autoresume/agents/tools.py, tests/agents/]
- acceptance:
  - a refused `submit_decision` result says how many refusals are left and that, once they are used up, an out-of-range one-page draft is accepted with its flag; the system prompt and the tool description no longer say an out-of-range draft is "flagged, not rejected" without that condition; tested with a fake client submitting three times
  - the `too_empty` hint for the main column says that adding skills does not fill it (skills go in the side column and can shrink the body text) and names bullets and projects as the way to fill it; the hint for the side column is unchanged
  - `uv run pytest` and `uv run ruff check` pass
- size: S
- notes: Comes from the P2.S22 rerun: in the Essilor run the first submission was refused and the model never submitted again, skills additions took 4 or 5 of 12 turns in each run. Core `agents/` code, so it keeps the `[Human]` tag; the user declined it in advance, so `/play` starts a task-runner on it without asking again. The default is 2 refusals (`LoopLimits.max_refusals`).

### P2.S26 — [Human] The loop tells the model about a repeated render
- goal: The loop stops spending turns on a decision it has already rendered, by telling the model the earlier result.
- depends_on: [P2.S25]
- touches: [src/autoresume/agents/tools.py, tests/agents/]
- acceptance:
  - `render_draft` called with a decision whose JSON, with keys sorted, equals one rendered earlier in the same run returns the earlier result plus a note that it was already rendered; the state lives in the tool context in `tools.py`; tested with a fake client, and the repeat still counts as a turn
  - a decision that differs by one id is rendered normally; `uv run pytest` and `uv run ruff check` pass
- size: S
- notes: Comes from the P2.S22 rerun, where several renders repeated an earlier decision. Core `agents/` code, so it keeps the `[Human]` tag; the user declined it in advance, so `/play` starts a task-runner on it without asking again.

### P2.S27 — [Human] Rerun the three failed job descriptions
- goal: You check that the fixes of P2.S24 to P2.S26 make the loop fill the page, before `--loop` becomes the default.
- depends_on: [P2.S26]
- acceptance:
  - a rerun of `scripts/compare_tailor.py` on the three job descriptions of P2.S22; the issue closing this task gives, for each, the loop row (pages, body size, blanks, fit flag, turns, cost), the stop reason and whether the resume shows a project without bullets, and says whether `--loop` can become the default or which limit to change
- notes: The result decides if the bullet cap and the `on-device-audio-ml` archetype change before P2.S23.

### P2.S23 — `--loop` becomes the default
- goal: `autoresume tailor` uses the loop unless asked for the single call, as decided in P2.S11.
- depends_on: [P2.S27]
- touches: [src/autoresume/cli.py, tests/, docs/decisions/]
- acceptance:
  - `tailor` without options runs `tailor_loop`; `--single` runs the single call; `--loop` is still accepted; tests updated, with fakes, no real LLM call
  - the loop limit options apply only to the loop; passing one with `--single` exits non-zero with a clear message
  - `scripts/compare_tailor.py` still runs both modes; its tests pass unchanged
  - a decision record amends `docs/decisions/2026-12-10-tailoring-fit-range.md`: the loop is the default, `--single` keeps the single call, and at its limits the loop returns its best one-page draft with a stop reason
- size: S
- notes: Comes from issue #102.

### P2.S17 — Remove the caching files and development notes
- goal: The postponed prompt caching tests and brief are gone, and docstrings, comments and test data say what the code does, not how the project was built, so a reader of the public repo sees no task IDs or notes addressed to you.
- touches: [src/, tests/, scripts/, docs/learning/P2.S10.md]
- acceptance:
  - `tests/agents/test_interview_caching.py`, `tests/agents/test_loop_caching.py` and `docs/learning/P2.S10.md` are deleted; the cached-token fields of the call log and their tests stay
  - `grep -rnE "TODO\(PA\)|written by you|\bP[0-9]+\.(S[0-9]+|Z|D)\b" src tests scripts` prints only lines in files under `src/autoresume/agents/` other than `tools.py`, in `src/autoresume/bank/schema.py`, or naming a task that is not done
  - the PR body lists every line that grep still prints, so you can clean your own files
  - apart from those deletions, the diff changes only comments, docstrings and YAML comments; all tests pass with their assertions unchanged
  - `gh pr diff <n> --name-only` lists no file under `src/autoresume/agents/` other than `tools.py`, and not `src/autoresume/bank/schema.py`
- size: S

### P2.Z — Cleanup
- goal: Remove duplication and simplify the phase's agent-written code, with no change in behaviour.
- depends_on: [P2.S1, P2.S2, P2.S3, P2.S4, P2.S5, P2.S7, P2.S8, P2.S9, P2.S12, P2.S13, P2.S15, P2.S16, P2.S17, P2.S18, P2.S19]
- touches: [src/autoresume/llm/, src/autoresume/render/, src/autoresume/cli.py, src/autoresume/agents/tools.py, scripts/calibrate_fit.py, tests/]
- acceptance:
  - no duplicated helpers across the phase; all remaining tests pass with their assertions unchanged
  - `gh pr diff <n> --name-only` lists no file under `src/autoresume/agents/` other than `tools.py`, and `TOOL_DESCRIPTIONS` is unchanged
- test_first: false
- notes: Deliberately does not wait for the [Human] code tasks; it leaves your code alone.

### P2.D — Docs
- goal: README section for `tailor --loop`, its options and trace file, the fit calibration script, and the cached tokens in the call log, and a Phase 2 entry in the CHANGELOG.
- depends_on: [P2.S1, P2.S2, P2.S3, P2.S4, P2.S5, P2.S7, P2.S8, P2.S9, P2.S12, P2.S13, P2.S15, P2.S16, P2.S17, P2.S18, P2.S19, P2.S20, P2.S21, P2.S22, P2.S23, P2.S24, P2.S25, P2.S26, P2.S27]
- touches: [README.md, CHANGELOG.md]
- acceptance:
  - README covers `autoresume tailor` with the loop as default, `--single`, the loop limit options, what `trace.json` holds, how to run and label the fit calibration, and the cached-token fields of the call log
  - CHANGELOG has a Phase 2 entry
- agent: docs-writer
