# The tailoring loop ends with a submit tool and a soft text-size target
- Date: 2026-12-08
- Area: agents, llm, render
- Status: superseded by 2026-12-10-tailoring-fit-range.md
- Source: /compose, phase 2

## Context
Phase 2 replaces the single tailoring call with a hand-written tool loop. The template already shrinks text from 11pt to 9pt, so "one page" alone accepts cramped resumes.

## Decision
The model calls tools (search the bank, render a draft, check drift) and ends by calling `submit_decision`, which runs the phase 1 validator. A submission is accepted when it is valid, fits one page and its body size is at least the target (10pt to start). A valid one-page submission below the target is refused once with a request to make room; the next one-page submission is accepted whatever its size. Tool functions and schemas are plumbing written by agents; the descriptions the model reads are prompt text written by the user. The single call stays, behind `tailor` without `--loop`, until the comparison in P2.S11.

## Rejected options
- A loop driven by code (re-ask while the page overflows): cheaper and predictable, but skips tool calling, the phase's learning goal.
- One page at any size: accepts cramped 9pt resumes without trying to make room.
- A hard size minimum: can make the loop fail on long but good resumes.

## Consequences
Render must report the body size it used. The target size and the turn and cost limits live in `LoopLimits`, to tune from P2.S11's runs.
