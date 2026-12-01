# Tailoring decision: shapes of the model's JSON

Status: proposal for P1.S3. Pick one option before the tests are written.
No implementation code lives here; the snippets are example data and prose.

## What the model must return

For one job description, the model picks a base archetype and says what changes. It never
writes new text: every id it names must exist in the bank (selection over generation, see
`docs/decisions/2026-10-06-selection-over-generation.md`). The drift budget (design
principle 3) limits how far the result may move away from the archetype.

All examples use the fake bank in `examples/bank/bank.yaml` and the archetype
`data-engineer` (`examples/bank/archetypes/data-engineer.yaml`), with a job description for
a forecasting-flavoured data role. The archetype's bullets are `nordwind-pipeline`,
`nordwind-sql`, `nordwind-model`, `nordwind-mentor`, `calderon-scala`, `calderon-bash`,
`calderon-planning`, `weather-sql`, `trail-model`.

## Shared definitions

- **Drift** = number of bullets that differ from the resolved base archetype: each id in
  the final list that is not in the base counts 1, and a removal paired with an addition is
  one swap. Pure reordering is not drift. Suggested cap: `MAX_BULLET_SWAPS = 3`, a constant
  in config and not part of the model's JSON, so the model cannot raise its own budget.
- **Validation order** (same for all options): 1) parse with Pydantic (`extra="forbid"`
  rejects invented keys); 2) check ids against the bank; 3) check the drift budget;
  4) on failure, return the error text to the model for a retry (the retry count is left to
  the agent-loop task).
- `Bank.check_archetype` already rejects unknown bullet, skill and project ids in lists
  and in `add`, raising a `ValueError` that names the id. It deliberately ignores `remove`
  (the ids may be inherited), so options that use `remove` need one extra check: each
  removed id must be in the **resolved base**.

## Option A: variant `Archetype` (`extends` + `ListDelta`)

The model returns an `Archetype` document whose `extends` names the base. Only the
differences are set.

```yaml
id: job-acme-forecasting          # set by code, not trusted from the model
extends: data-engineer
headline:
  fr: Ingénieur données, prévision et pipelines
  en: Data engineer, forecasting and pipelines
bullets:
  add: [brightfield-forecast, weather-forecast]
  remove: [calderon-bash, weather-sql]
signals:
  add: [forecasting]
```

- **Render**: after inheritance resolution the result is a normal `Archetype`, so `render`
  runs unchanged.
- **Unknown id**: `Bank.check_archetype` on the model's output catches ids in `add`,
  `skills_order` and `projects`. For `remove`, the validator checks membership in the
  resolved base bullets and raises the same kind of error, naming the id, which is fed back
  to the model. After resolution, run `check_archetype` once more on the resolved result.
- **Drift budget**: read straight from the delta: `len(add) <= MAX` and
  `len(remove) <= MAX`. If the model returns a plain list for `bullets` instead of a delta,
  the validator diffs it against the base, so the cap holds in both forms. A different
  `projects` set counts as drift too (cap 1).
- **Pros**: reuses existing models, loader and `render`; the decision can be saved as an
  archetype file and diffed in git; the delta is the drift, so it is easy to read.
- **Cons**: no place for the model's reasoning, so the user sees what changed but not why;
  `ListDelta` gives no position for added bullets (the resolver decides), so explicit
  ordering needs a full `bullets` list; the model can emit the wrong shape (plain list vs
  delta), so the prompt must pick one.

## Option B: flat selection (full ordered lists)

The model returns the final selection, no inheritance. A `base` field names the archetype
for drift measurement only.

```json
{
  "base": "data-engineer",
  "headline": {"fr": "Ingénieur données, prévision", "en": "Data engineer, forecasting"},
  "skills_order": ["python", "sql", "forecasting", "data-pipelines", "statistics"],
  "bullets": ["nordwind-pipeline", "brightfield-forecast", "nordwind-sql",
              "weather-forecast", "nordwind-mentor", "calderon-scala"],
  "projects": ["weather-notebook", "trail-planner"]
}
```

- **Render**: code wraps it into a root `Archetype` (all fields set, no `extends`), so
  `render` is unchanged, but the file no longer records its parent.
- **Unknown id**: every list is checked against the bank id sets; a root archetype built
  from the output goes through `check_archetype` directly.
- **Drift budget**: set difference against the resolved base list:
  `len(set(bullets) - set(base_bullets)) <= MAX`. A second cap on dropped base bullets
  (`len(set(base_bullets) - set(bullets)) <= MAX`) stops a silent rewrite of the selection.
- **Pros**: simplest for the model (no delta semantics, order is explicit) and the simplest
  prompt; hard to get the shape wrong.
- **Cons**: drift is computed rather than visible in the output; needs a wrapper type and a
  conversion; the saved result loses the link to its parent archetype.

## Option C: changes with reasons (wrapper around a variant)

The model returns a list of changes, each with a reason and a quote from the job
description. Code folds them into a variant (as in A) and keeps the reasons for the archive.

```yaml
base: data-engineer
headline:
  fr: Ingénieur données, prévision et pipelines
  en: Data engineer, forecasting and pipelines
changes:
  - op: add
    kind: bullet
    id: brightfield-forecast
    reason: The posting asks for demand forecasting experience.
    jd_quote: "build and evaluate demand forecasts"
  - op: remove
    kind: bullet
    id: calderon-bash
    reason: No shell scripting in the posting.
```

- **Render**: code turns `changes` into a variant `Archetype` (`extends: base`, `add` and
  `remove` lists), then follows the path of A. The reasons are shown to the user in
  feedback rounds and stored with the application.
- **Unknown id**: each change carries `kind` and `id`; the validator checks `id` against
  the bank set for that kind and, for `remove`, against the resolved base. The error names
  the change index, which makes the retry precise.
- **Drift budget**: count changes with `kind == bullet`: adds `<= MAX` and removes
  `<= MAX`. Counting is trivial because each change is one entry. `jd_quote` can also feed
  the verbatim-phrase limit of the drift budget.
- **Pros**: explainable and auditable (design principles 4 and 5); good data for evals; one
  entry per change makes errors precise.
- **Cons**: more tokens and more fields to get wrong; one more model type and a conversion
  step; reasons are model output that cannot be verified and may sound confident but wrong.

## Comparison

| | A variant | B flat | C with reasons |
| --- | --- | --- | --- |
| Reuses `Archetype` and `render` as is | yes | via wrapper | via conversion |
| Drift visible in the output | yes | no (computed) | yes |
| Explains why | no | no | yes |
| Prompt and shape complexity | medium | low | high |
| New types needed | none | one | two |

## Recommendation

Start with **Option A**, and add the reasons of Option C later only if the user wants them
in feedback.

- A is the smallest step: the output already is an `Archetype`, `render` and the loader work
  unchanged, and the delta is the drift, so the cap is two comparisons.
- Trade-offs accepted: no reasons from the model for now (the user judges by the diff and
  the rendered resume), and the prompt must say that `bullets` is a delta `{add, remove}`,
  never a plain list, to avoid shape errors. If bullet order matters for render quality,
  allow a full `bullets` list and rely on the diff-based drift check, which works for both
  shapes.
- If the model proves unreliable with deltas in evals, fall back to B, which is easier to
  produce, and compute drift against the base.
- C is a superset of A, so moving to it later costs one wrapper type, not a rewrite.
