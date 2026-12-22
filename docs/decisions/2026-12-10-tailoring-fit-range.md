# The tailoring loop stops on a fit range with a refusal budget
- Date: 2026-12-10
- Area: agents, llm, render
- Status: accepted
- Source: /compose, phase 2; supersedes 2026-12-08-tailoring-loop-tools.md

## Context
Phase 2 replaces the single tailoring call with a hand-written tool loop. The template shrinks text from 11pt to 9pt and widens gaps up to a cap, so a one-page render can still be cramped (small text) or too empty (blank left once gaps are capped), and the body size alone only shows the first.

## Decision
The model reads the whole bank in its prompt, calls tools (render a draft, check drift) and ends by calling `submit_decision`, which runs the phase 1 validator. Render reports pages, body size and the blank of each column. A `FitRange` (minimum body size, maximum blank for the main column and the sidebar) defines a good page; its values come from the user's labels on a calibration series of real resumes. A valid one-page submission inside the range is accepted; outside it, it is refused with a hint (remove content, or add content to the named column), up to `max_refusals` (2) times; the next one-page submission is accepted with a flag (`cramped` or `too_empty`) kept in the trace. 2+ pages are always refused; turn and cost limits end the loop. Tool functions and schemas are plumbing written by agents; the descriptions the model reads are prompt text written by the user. The single call stays, behind `tailor --single`; the loop is the default since the 2026-12-22 amendment below.

## Rejected options
- A loop driven by code (re-ask while the page overflows): skips tool calling, the phase's learning goal.
- One page at any size, or a single refusal for any reason: accepts cramped or half-empty pages, or stops after one fix that swaps one problem for the other.
- A hard fit requirement: can make the loop fail when the bank cannot fill or trim the page.
- Template parameters (gap cap, size range) as model inputs: kept for later, if flagged results show content alone is not enough.
- A guessed blank threshold: replaced by the user's labels.

## Consequences
Render must report body size and blanks from the compiled document. `FitRange` lives in `render/fit.py`; `LoopLimits` holds it with `max_refusals` and the turn and cost limits, to tune from P2.S11's runs.

## Amendment 2026-12-22
The loop is the default: `tailor` runs `tailor_loop` unless `--single` is given, which keeps the single call. The P2.S27 rerun on the three job descriptions of P2.S22 (#119) gave the loop a submitted, in-range page on each run, where the single call stayed too empty, so P2.S11's condition for the switch holds. `--loop` is still accepted. The loop limit options (`--max-turns`, `--max-cost`, `--min-size`, `--max-refusals`) apply only to the loop: with `--single` they exit non-zero before any folder is made. At a turn or cost limit the loop returns its best one-page draft with a stop reason in `trace.json` (`turn_limit` or `cost_limit`); it fails only when no one-page draft was rendered.
