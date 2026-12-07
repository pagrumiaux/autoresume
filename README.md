# autoresume

`autoresume` tailors a resume to a job description. It selects and orders content from a verified **experience bank** instead of inventing new claims. It provides the bank format, the Typst resume layout, `render`, `tailor` (select and order content for a job description) and `add experience` / `add project` (grow the bank through an interview).

## Install

Requires Python 3.12+ and [uv](https://docs.astral.sh/uv/).

```sh
uv sync
uv run autoresume --help
```

## Data directory

Your personal bank lives outside this repository, in a directory you choose (for example a private `autoresume-data` repo). Point the tool at it with an environment variable:

```sh
export AUTORESUME_DATA_DIR=/path/to/autoresume-data
```

Never commit real resume content to this repo. The data guard in pre-commit blocks any staged file under `AUTORESUME_DATA_DIR`.

`bank.yaml` must have a `profile` (required `name`; optional `phone`, `website`, `github`, `scholar`, `linkedin`, `spotify`). See `examples/bank/bank.yaml`.

## Render a resume

`render` writes a one-page PDF for an archetype. Without `--bank`, it reads the bank from `AUTORESUME_DATA_DIR`.

```sh
uv run autoresume render --archetype data-engineer --out resume.pdf
```

Options:

- `--archetype` (required): archetype id, as defined in the bank's `archetypes/` directory.
- `--out` (required): output PDF path.
- `--lang`: `en` (default) or `fr`.
- `--bank`: bank directory. Defaults to `$AUTORESUME_DATA_DIR`.

To try it without personal data, use the fictional bank in `examples/bank`:

```sh
AUTORESUME_DATA_DIR=examples/bank uv run autoresume render --archetype data-engineer --out /tmp/example.pdf
```

The header shows the name and phone from the bank's `profile` and the links the archetype lists in `profile_links`. Known limit: `soft` skills are never printed.

## LLM setup

`tailor` and `add` call a model through [OpenRouter](https://openrouter.ai/). Set your key:

```sh
export OPENROUTER_API_KEY=sk-or-...
```

Both commands accept `--model` (default `anthropic/claude-haiku-5.5`). Every LLM call is appended as one JSON line (provider, model, tokens, cost, latency, step) to `$AUTORESUME_DATA_DIR/logs/llm.jsonl`.

## Tailor a resume

```sh
uv run autoresume tailor --jd job.md --archetype data-engineer --name acme
```

Options: `--jd` (job description file), `--archetype` (base archetype id) and `--name` (folder slug), all required; `--lang en|fr` (default `en`); `--model`.

It creates `$AUTORESUME_DATA_DIR/applications/<YYYY-MM-DD>_<name>/` with `job_description.md`, `decision.json` (what was selected and in which order) and `resume.pdf`, then prints the token count and cost. It selects from the bank and never invents content. If the resume does not fit on one page, the command fails and keeps the files.

## Grow the bank

```sh
uv run autoresume add experience
uv run autoresume add project
```

Each command asks for a short summary (finish multi-line input with an empty line), then the model asks batches of questions, at most 8 rounds. When the model has enough, it prints `Ready to draft: <reason>` and asks `Draft now? [y/n]`; answer `n` to keep going until the cap. Type `done` as an answer to stop the questions early. It then shows a bilingual (FR and EN) draft and asks `[s]ave, [r]evise or [c]ancel`. Saving edits `bank.yaml` in `AUTORESUME_DATA_DIR`, keeping its other entries and comments; the draft may also be new bullets for an existing entry. Option: `--model`.

To change what the interview focuses on, put a YAML list of strings in `$AUTORESUME_DATA_DIR/interview_areas.yaml`; without it, built-in areas are used.

## Development

```sh
uv run pytest
uv run ruff check
uv run ruff format
uv run pre-commit run --all-files
```

Design notes live in `docs/` (`design.md`, and `decisions/` for lasting choices).
