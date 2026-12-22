# Changelog

## Phase 2: tool-calling loop and fit checks

- `autoresume tailor` now runs a tool-calling loop by default: the model reads the bank with tools and submits a selection that must fit one page and a good fit range. Out-of-range submissions are refused twice before one is accepted with a flag (`cramped` or `too_empty`).
- `autoresume tailor --single` keeps the earlier single model call. `--loop` is still accepted.
- Loop limits `--max-turns`, `--max-cost`, `--min-size` and `--max-refusals` apply to the loop only; they are rejected with `--single`.
- When a loop limit is reached, `tailor` returns its best one-page draft instead of failing. Each run writes a `trace.json` with the stop reason (`submitted`, `turn_limit` or `cost_limit`) and the fit flag.
- `autoresume tailor --transcript` writes `transcript.jsonl` in the application folder: every model call with its messages, reply and tool calls. A failed single call keeps its folder when this flag is set.
- `scripts/calibrate_fit.py` renders each archetype at several densities for hand labelling with `too_dense`, `good` or `too_empty`; the fit limits come from those labels.
- `scripts/compare_tailor.py` runs the single call and the loop on the same job descriptions and prints their fit, turns and cost side by side.
- The call log `logs/llm.jsonl` records cached prompt tokens and cache writes when the provider reports them.

## Phase 1: tailoring and bank interview

- `autoresume tailor --jd <file> --archetype <id> --name <slug>` picks and orders bank content for a job description and saves an application folder (job description, `decision.json`, one-page `resume.pdf`) under `applications/` in the data directory. Prints tokens and cost.
- `autoresume add experience` and `autoresume add project` interview you in batched questions (capped at 8 rounds, multi-line answers), then show a FR/EN draft you can save, revise or cancel. Saving updates `bank.yaml` and keeps its comments.
- Optional `interview_areas.yaml` in the data directory sets the interview's focus.
- The resume header shows the name and phone from the new `profile` section of `bank.yaml` (now required) and the links chosen by the archetype's `profile_links`.
- LLM calls go through OpenRouter (`OPENROUTER_API_KEY`, `--model`) and are logged to `logs/llm.jsonl` in the data directory.

## Phase 0: foundations

- Project skeleton: installable with `uv sync`, `autoresume` command with `--help`.
- Experience bank format: skills, bullets, education, projects and archetypes, loaded and validated from YAML.
- Fictional example bank in `examples/bank` for demos and tests.
- Resume layout in Typst, in English and French, with a sidebar design. Soft skills are not printed.
- `autoresume render --archetype <id> --out <file.pdf>` renders a resume from a bank, reading it from `AUTORESUME_DATA_DIR` by default. Accepts `--lang en|fr` and `--bank`.
- Guardrails: pre-commit blocks commits of files under the data directory, and CI runs lint and tests on every pull request.
