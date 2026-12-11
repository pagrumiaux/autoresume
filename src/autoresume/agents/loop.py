"""The tailoring loop: a hand-written tool loop from a job description to a decision.

User-owned core (see docs/learning/P2.S6.md). The data models below are plumbing; the loop
itself, `tailor_loop`, is for you to write.
"""

from dataclasses import dataclass, field

from autoresume.agents.decision import TailoringDecision
from autoresume.bank import Archetype, Bank
from autoresume.llm.client import LLMClient
from autoresume.render.fit import FitRange

LOOP_STEP = "tailor_loop"  # the `step` name to log every call of the loop with


@dataclass(frozen=True)
class LoopLimits:
    """The knobs of one loop run."""

    max_turns: int = 12  # model calls (one turn = one call to `client.complete`)
    max_cost: float = 0.50  # USD, summed over the calls; a call without a cost counts as 0
    fit_range: FitRange = field(default_factory=FitRange)
    max_refusals: int = 2  # out-of-range one-page submissions refused before one is accepted


@dataclass
class LoopTrace:
    """What happened during a run, kept for the archive and the comparison with the single call.

    The `final_*` fields and `fit_flag` describe the accepted submission and stay None while no
    submission is accepted (so they are None on the trace of a `LoopLimitError`).
    """

    turns: int = 0  # model calls made
    tool_calls: list[str] = field(default_factory=list)  # tool names, in call order
    total_cost: float = 0.0  # USD
    final_pages: int | None = None
    body_size: float | None = None  # points
    blank_main: float | None = None
    blank_side: float | None = None
    fit_flag: str | None = None  # None (inside the fit range), "cramped" or "too_empty"


@dataclass(frozen=True)
class TailorResult:
    """The accepted decision and the trace of the run that produced it."""

    decision: TailoringDecision
    trace: LoopTrace


class LoopLimitError(RuntimeError):
    """The turn or cost limit was reached before a submission was accepted."""

    def __init__(self, message: str, trace: LoopTrace) -> None:
        super().__init__(message)
        self.trace = trace


def tailor_loop(
    jd: str,
    bank: Bank,
    archetype: Archetype,
    client: LLMClient,
    model: str,
    limits: LoopLimits,
    lang: str = "en",
) -> TailorResult:
    """Tailor `archetype` to the job description `jd` with a tool-calling loop.

    TODO(PA): implement. Expected behaviour:

    - Start a message history with a system prompt and the job description (and the bank
      listing the model may pick from). Build a fresh `ToolContext(bank, archetype,
      limits.fit_range, lang, max_refusals=limits.max_refusals)` for this run. `lang` is the
      resume's language ("fr" or "en"): it goes into the `ToolContext`, so search text and the fit
      render use it. A fresh context keeps the refusal budget from leaking between runs.
    - Each turn calls `client.complete(messages, model=model, step=LOOP_STEP, tools=tool_specs())`
      and adds one to `trace.turns` and the call's `cost_usd` (None counts as 0) to
      `trace.total_cost`.
    - Append the assistant's reply to the history, with its `tool_calls`, before any tool
      result. Answer every tool call with a `{"role": "tool", "tool_call_id": <id>, "content":
      <JSON string of the result>}` message, in order, using `run_tool`. A tool error is an
      `{"error": ...}` result sent back to the model, never raised; a call whose arguments
      failed to parse (`ToolCall.parse_error`) is answered with an error as well.
    - Record each tool name in `trace.tool_calls`.
    - Stop when a `submit_decision` call comes back `{"status": "accepted", ...}`: return a
      `TailorResult` with the submitted decision and the trace. The decision comes from the call's
      `decision` argument, validated with `TailoringDecision.model_validate(data, context={"bank":
      bank, "archetypes": {archetype.id: archetype}})`. An accepted result carries `status`,
      `flag` and the page numbers (`pages`, `body_size`, `blank_main`, `blank_side`) of the draft
      it was judged on: take them from the accepted `submit_decision` result, with no second
      render. They fill `final_pages`, `body_size`, `blank_main`, `blank_side`; `fit_flag` is the
      accepted result's `flag`. A refused submission goes back to the model
      like any other tool result and the loop goes on.
    - Raise `LoopLimitError` carrying the trace when `limits.max_turns` calls have been made, or
      `trace.total_cost >= limits.max_cost`, without an accepted submission. Never make a call
      beyond `max_turns`. The tool calls of the turn that hits the turn limit are still run and
      recorded in the trace before the error is raised.
    - What to do when the model answers with text and no tool call is your design choice.
    """
    raise NotImplementedError("TODO(PA): write the tailoring loop (P2.S6)")
