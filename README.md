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

It creates `$AUTORESUME_DATA_DIR/applications/<YYYY-MM-DD>_<name>/` with `job_description.md`, `decision.json` (what was selected and in which order), `resume.pdf` and, for the loop, `trace.json`, then prints the token count and cost. It selects from the bank and never invents content.

By default `tailor` runs a tool-calling loop. The model reads the bank with read-only tools (rendering a draft to check its fit, and checking the drift of its selection), then submits a selection. A submission that does not fit on one page is refused, and the model is told why. A submission of one page with a body font below the minimum, or with too much blank space in a column, is refused too. After `--max-refusals` such refusals, the next one-page submission is accepted and flagged in `trace.json`: `cramped` (body text below the minimum) or `too_empty` (too much blank space).

Use `--single` to make one model call instead of the loop. The single call writes no `trace.json` and has no refusals.

### Loop limits

The loop stops after `--max-turns` model calls or `--max-cost` dollars, whichever comes first. The defaults are 12 calls, $0.50 and 2 refusals. Limits, all optional:

- `--max-turns`: maximum model calls.
- `--max-cost`: maximum cost in USD, summed over the calls.
- `--min-size`: smallest body font size in points (default 9).
- `--max-refusals`: out-of-range one-page submissions refused before one is accepted (default 2).

The loop limit options only apply to the loop. Passing one of them with `--single` exits with an error before any folder is created. `--loop` is still accepted and does the same as the default.

When a limit is reached, the loop returns its best one-page draft, with its fit flag, and the command succeeds. The stop reason is recorded in `trace.json`. The command fails only when the loop reached a limit without rendering any one-page draft; the folder and its `trace.json` are then kept for inspection.

### trace.json

Every loop run writes `trace.json` in the application folder:

- `turns`: number of model calls.
- `tool_calls`: tool names, in call order.
- `total_cost`: total cost in USD.
- `final_pages`, `body_size`, `blank_main` and `blank_side`: the page count, body font size and blank space per column of the returned draft (`null` when no one-page draft was returned).
- `fit_flag`: `null` when the draft is inside the fit range, otherwise `cramped` or `too_empty`.
- `stop_reason`: `submitted` (a submission was accepted), `turn_limit` or `cost_limit`.

### Transcript

`--transcript` writes `transcript.jsonl` in the application folder, one JSON line per model call, appended as each call returns: the step name, the model, the messages sent (tool results included), the reply text, and each tool call with its name, arguments and any parse error. Without the flag, no transcript is written. The file holds your bank content and job description, so it stays in the data directory like the rest of the folder.

If a `--single` call fails, the folder is removed, unless `--transcript` is set: then the folder and its transcript are kept so you can read the calls made so far.

```sh
uv run autoresume tailor --jd job.md --archetype data-engineer --name acme --transcript
```

### Call log

Each line of `logs/llm.jsonl` also has `cached_tokens` and `cache_write_tokens`: the prompt tokens the provider reports as read from or written to its prompt cache. They are `null` when the provider does not report them.

### Compare the single call and the loop

`scripts/compare_tailor.py` runs both modes on the same job descriptions, writes two application folders per job description, and prints one row per run. Both runs are measured the same way (the page's fit numbers and the fit verdict). It reads the bank from `AUTORESUME_DATA_DIR`:

```sh
AUTORESUME_DATA_DIR=/path/to/autoresume-data uv run python scripts/compare_tailor.py --archetype data-engineer --jd job-a.md --jd job-b.md --tag trial1
```

Options:

- `--archetype` (required): base archetype id.
- `--jd` (required, repeatable): job description file.
- `--lang`: `en` (default) or `fr`.
- `--model`: model id, default as for `tailor`.
- `--tag`: label added to the folder names, `<date>_compare-single-<job>-<tag>` and `<date>_compare-loop-<job>-<tag>`. Without it, the time (HHMM) is used, so repeat runs on the same day do not collide.
- `--max-turns` and `--max-cost`: limits for the loop, as in `tailor`. The effective limits are printed once before the first run.

Each folder holds `transcript.jsonl`, `job_description.md`, `decision.json` and `resume.pdf`; the loop's folder also holds `trace.json`. Each row shows the folder, the mode, the page count, body size, blank space per column, a status, the number of model calls and the cost. The status is one of:

- `ok`, `cramped` or `too_empty`: a one-page result, with its fit verdict.
- `not one page`: the result does not fit on one page.
- `no decision`: the run ended without a decision (a loop that reached a limit with no one-page draft, or a failed single call).
- `failed`: the run raised an unexpected error. The other runs go on.

The printed table shows folder names and numbers only, never resume or job description text. Each run costs model calls, so start with one job description.

### Calibrate the fit limits

`scripts/calibrate_fit.py` renders each archetype in both languages at several densities, so you can judge where a page stops being good. It reads the bank from `AUTORESUME_DATA_DIR` and writes only under `$AUTORESUME_DATA_DIR/calibration/<YYYY-MM-DD>/`:

- one PDF per archetype, language and variant, with a red line at the bottom of each column (about 1.2 cm below the last line of text, because the line is the bottom of the grid cell);
- `fit.csv`, with one row per PDF and an empty `label` column.

```sh
AUTORESUME_DATA_DIR=/path/to/autoresume-data uv run python scripts/calibrate_fit.py
```

Open the PDFs, then fill `label` in `fit.csv` by hand for each one, with one of three values:

- `too_dense`: the text is too small or the page too crowded to read well.
- `good`: a page you would send.
- `too_empty`: the page leaves too much blank space.

The fit limits are the defaults of the fit range: a minimum body size of 9 pt, and at most 5% blank in the main column and 15% in the sidebar. They come from these labels. `--min-size` overrides the body size minimum.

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
