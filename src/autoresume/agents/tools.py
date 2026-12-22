"""Read-only tools of the tailoring loop.

How tool calling works: the model replies with a tool name and a JSON string of arguments; the
loop calls `run_tool(name, arguments, context)`; the result dict goes back to the model as the
tool's answer. Two tools only read: `render_draft` (render a decision and report how well it
fills the page) and `check_drift` (compare a decision's bullets with the base archetype's). The
loop puts the whole bank in the model's prompt, so no tool searches it. The third tool,
`submit_decision`, ends the run: it accepts or refuses the final decision by the fit range and
the refusal budget of the `ToolContext`.

Each tool is two things: an argument model (a Pydantic class whose JSON schema becomes the
tool's `parameters` in the definition sent to the model) and a function that takes the validated
arguments and the `ToolContext` and returns a JSON-serialisable dict. `_TOOLS` pairs them by tool
name. `tool_specs()` builds the OpenAI-format definitions sent to the model from `_TOOLS` and
`TOOL_DESCRIPTIONS`. `run_tool()` validates the model's JSON arguments with the argument model
and calls the function. An unknown tool name, malformed JSON, invalid arguments or an invalid
decision return an `{"error": ...}` dict, and so does any failure inside a tool (a render
error, an unknown language): the loop never crashes on a tool call.
"""

import json
import logging
import tempfile
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, ValidationError

from autoresume.agents.decision import MAX_BULLET_SWAPS, TailoringDecision
from autoresume.bank import Archetype, Bank
from autoresume.bank.loader import merge_archetype
from autoresume.bank.schema import referenced_ids
from autoresume.render.fit import FitRange
from autoresume.render.tailored import render_decision_report

LANGUAGES = ("fr", "en")

# The decision validator caps the resolved bullet list at len(base) + 2. Net growth (bullets
# added minus removed) is that same cap written as a difference: growth > 2 is exactly
# resolved > len(base) + 2. Keep this in step with TailoringDecision._check_drift.
BULLET_GROWTH_LIMIT = 2

logger = logging.getLogger(__name__)

# What the model reads about each tool.
TOOL_DESCRIPTIONS: dict[str, str] = {
    "render_draft": (
        "Render a decision to a throwaway PDF and report how it fills the page. Returns pages, "
        "body_size (points), blank_main and blank_side (blank fraction of each column, 0 to 1), "
        "status ('ok', 'cramped', 'too_empty', or 'overflow' for 2+ pages), column (the column "
        "the status names, or null) and a hint on what to change. Free and unlimited: render "
        "after each change, a few times, until the status is 'ok'. An identical decision gets the "
        "earlier result plus a note, and still costs a turn."
    ),
    "check_drift": (
        "Compare a decision's bullets with the base archetype's. Returns added and removed "
        "(lists of bullet ids), drift (the larger of the two counts), limit (the most allowed: "
        f"at most {MAX_BULLET_SWAPS} bullets added and at most {MAX_BULLET_SWAPS} removed), "
        "growth (net change in bullet count: bullets added minus bullets removed), growth_limit "
        f"(growth is at most {BULLET_GROWTH_LIMIT}) and over_limit. Also returns an error for "
        "an unknown id or a wrong `extends`, so it is a cheap first check of a draft."
    ),
    "submit_decision": (
        "Submit your final decision. It is rendered and judged on the page fit: if accepted, "
        "the run ends. If refused, the result gives the verdict, the column and a hint: follow "
        "the hint, render again until the status is 'ok', then resubmit. Refusals are limited, "
        "so submit only a decision whose last render was 'ok'. A decision on 2+ pages is always "
        "refused. If after several renders the status stays 'too_empty' or 'cramped' and you "
        "cannot change it within the bullet limits, submit your best draft (one page, the least "
        "blank). Once the refusals are used up, a one-page draft outside the fit range is "
        "accepted and flagged, not an error."
    ),
}


@dataclass
class ToolContext:
    """What the tools read: the bank, the base archetype, the fit range and the language."""

    bank: Bank
    base: Archetype
    fit_range: FitRange
    lang: str = "en"
    refusals: int = 0  # out-of-range one-page submissions refused so far in this loop run
    max_refusals: int = 2  # after this many refusals, the next one-page submission is accepted
    # The render result of each decision rendered in this run, keyed by `decision_key`.
    renders: dict[str, dict[str, Any]] = field(default_factory=dict)


class DecisionArgs(BaseModel):
    """Arguments of `render_draft` and `check_drift`: a tailoring decision as JSON."""

    model_config = ConfigDict(extra="forbid")

    decision: dict[str, Any]


def decision_key(decision: dict[str, Any]) -> str:
    """Canonical text of a decision: its JSON with the keys sorted, so key order does not matter."""
    return json.dumps(decision, sort_keys=True)


def _check_extends(decision: dict[str, Any], context: ToolContext) -> None:
    """Raise a ValueError naming the expected base id if `extends` is not the base archetype."""
    if decision.get("extends") != context.base.id:
        raise ValueError(
            f"extends must be {context.base.id!r} (the base archetype), "
            f"got {decision.get('extends')!r}"
        )


def _parse_decision(args: DecisionArgs, context: ToolContext) -> TailoringDecision:
    """Turn the model's decision JSON into a `TailoringDecision` checked against the bank.

    Receives the validated arguments and the context; the base archetype is the only archetype
    `extends` may name. Returns the decision. Raises a pydantic `ValidationError` if the
    decision breaks a rule (unknown id, too much drift, free text set...) and a `ValueError`
    naming the expected base id if `extends` is wrong; `run_tool` turns both into an error dict.
    """
    _check_extends(args.decision, context)
    return TailoringDecision.model_validate(
        args.decision,
        context={"bank": context.bank, "archetypes": {context.base.id: context.base}},
    )


def _hint(pages: int, status: str, column: str | None) -> str:
    """One-line advice for the model, from the page count, the status and the named column.

    "overflow" names the page count and asks to remove content; "cramped" asks to remove
    content and names the column; "too_empty" asks to add content to the named column (for the
    main column it says that skills do not fill it and names bullets and projects instead).
    Returns "" for "ok".
    """
    if status == "overflow":
        return f"The draft takes {pages} pages: remove content to fit one page."
    if status == "cramped":
        return f"The {column} column is cramped: remove content."
    if status == "too_empty" and column == "main":
        return (
            "The main column has too much blank: adding skills does not fill it (skills go in "
            "the side column and can shrink the body text); add bullets or projects instead."
        )
    if status == "too_empty":
        return f"The {column} column has too much blank: add content to the {column} column."
    return ""


def _fit_report(args: DecisionArgs, context: ToolContext) -> tuple[Any, str, str | None]:
    """Parse and render the decision, then judge the page with the fit range.

    Returns `(report, status, column)`: the render report, the verdict ("ok", "cramped",
    "too_empty", or "overflow" for 2 or more pages) and the column the verdict names or None.
    Raises like `_parse_decision` if the decision is invalid.
    """
    decision = _parse_decision(args, context)
    with tempfile.TemporaryDirectory() as folder:
        report = render_decision_report(
            context.bank, context.base, decision, context.lang, Path(folder) / "draft.pdf"
        )
    if report.pages != 1:
        # FitRange.check only judges one page: a longer draft is reported, not raised.
        return report, "overflow", None
    status, column = context.fit_range.check(report)
    return report, status, column


def _render_draft(args: DecisionArgs, context: ToolContext) -> dict[str, Any]:
    """Render the decision to a throwaway PDF and report how well it fills the page.

    Returns `{"pages", "body_size", "blank_main", "blank_side", "status", "column", "hint"}`:
    page count, body size in points, the blank of each column (fraction, 0 to 1, of the page's
    content height), the `FitRange` verdict ("ok", "cramped", "too_empty") with the column it
    names or None, and a hint. A draft of 2 or more pages is not judged by the fit range:
    status "overflow", no column.

    A decision already rendered in this run is not rendered again: the earlier result comes back
    with a `note` saying so, since the same decision gives the same numbers.
    """
    key = decision_key(args.decision)
    if key in context.renders:
        return {
            **context.renders[key],
            "note": (
                "This decision was already rendered earlier in this run; the result is the "
                "earlier one. Change the decision before rendering it again."
            ),
        }
    report, status, column = _fit_report(args, context)
    result = {
        "pages": report.pages,
        "body_size": report.body_size,
        "blank_main": report.blank_main,
        "blank_side": report.blank_side,
        "status": status,
        "column": column,
        "hint": _hint(report.pages, status, column),
    }
    context.renders[key] = result
    return result


def _check_drift(args: DecisionArgs, context: ToolContext) -> dict[str, Any]:
    """Compare the decision's bullets with the base archetype's.

    Returns `{"added", "removed", "drift", "limit", "growth", "growth_limit", "over_limit"}`: the
    bullet ids added to and removed from the base, the drift (the larger of the two counts),
    `MAX_BULLET_SWAPS`, the net growth (resolved count minus base count), `BULLET_GROWTH_LIMIT`,
    and whether either the drift or the growth is above its limit. A decision over a limit is
    reported with its numbers, not rejected: the drift and growth rules of `TailoringDecision`
    are not applied here. The other checks stay: `extends` must be the base and every id must
    exist in the bank, or an error is returned. This only reports numbers: `render_draft` is the
    real validity check of a decision.
    """
    _check_extends(args.decision, context)
    variant = Archetype.model_validate(args.decision)
    context.bank.check_archetype(variant)
    resolved = merge_archetype(variant, context.base)
    base_list = referenced_ids(context.base.bullets)
    new_list = referenced_ids(resolved.bullets)
    # Growth is counted on the lists, duplicates included, as TailoringDecision._check_drift
    # does: a repeated id in a plain list still raises the resolved count.
    growth = len(new_list) - len(base_list)
    # Keep in sync with TailoringDecision._check_drift: drift counts distinct ids (sets), so
    # duplicates in a list must not raise the drift here either.
    base_ids = list(dict.fromkeys(base_list))
    new_ids = list(dict.fromkeys(new_list))
    added = [i for i in new_ids if i not in base_ids]
    removed = [i for i in base_ids if i not in new_ids]
    drift = max(len(added), len(removed))
    return {
        "added": added,
        "removed": removed,
        "drift": drift,
        "limit": MAX_BULLET_SWAPS,
        "growth": growth,
        "growth_limit": BULLET_GROWTH_LIMIT,
        "over_limit": drift > MAX_BULLET_SWAPS or growth > BULLET_GROWTH_LIMIT,
    }


def _submit_decision(args: DecisionArgs, context: ToolContext) -> dict[str, Any]:
    """Submit the final decision: accept it or refuse it, by the stop rule of the fit range.

    An invalid decision returns an error (via `run_tool`) and is not a refusal. A decision on 2
    or more pages is always refused, with its page count in the hint, and does not use the
    refusal budget. A one-page decision inside the fit range is accepted with `flag` None. A
    one-page decision outside it is refused while `context.refusals < context.max_refusals`
    (and `refusals` goes up by one); once the budget is spent it is accepted with `flag` set to
    its verdict ("cramped" or "too_empty").

    Returns `{"status": "accepted", "flag": None | "cramped" | "too_empty", "pages", "body_size",
    "blank_main", "blank_side"}` (the numbers of the render this decision was judged on, so the
    caller needs no second render) or `{"status": "refused", "verdict", "column", "pages",
    "refusals_left", "hint"}`; the hint ends with how many refusals are left and what happens
    once they are used up.
    """
    report, status, column = _fit_report(args, context)
    numbers = {
        "pages": report.pages,
        "body_size": report.body_size,
        "blank_main": report.blank_main,
        "blank_side": report.blank_side,
    }
    if status == "ok":
        return {"status": "accepted", "flag": None, **numbers}
    if status != "overflow":
        if context.refusals >= context.max_refusals:
            return {"status": "accepted", "flag": status, **numbers}
        context.refusals += 1
    refusals_left = context.max_refusals - context.refusals
    if refusals_left > 0:
        budget = (
            f"Refusals left: {refusals_left}. Once they are used up, a one-page draft outside "
            "the fit range is accepted and flagged."
        )
    else:
        budget = "No refusal left: a one-page draft outside the fit range is accepted and flagged."
    return {
        "status": "refused",
        "verdict": status,
        "column": column,
        "pages": report.pages,
        "refusals_left": refusals_left,
        "hint": f"{_hint(report.pages, status, column)} {budget}",
    }


_TOOLS: dict[str, tuple[type[BaseModel], Callable[[Any, ToolContext], dict[str, Any]]]] = {
    "render_draft": (DecisionArgs, _render_draft),
    "check_drift": (DecisionArgs, _check_drift),
    "submit_decision": (DecisionArgs, _submit_decision),
}


def tool_specs() -> list[dict[str, Any]]:
    """OpenAI-format tool definitions, built from the argument models and TOOL_DESCRIPTIONS."""
    return [
        {
            "type": "function",
            "function": {
                "name": name,
                "description": TOOL_DESCRIPTIONS[name],
                "parameters": model.model_json_schema(),
            },
        }
        for name, (model, _) in _TOOLS.items()
    ]


def run_tool(name: str, arguments: str, context: ToolContext) -> dict[str, Any]:
    """Dispatch a tool call by name; `arguments` is the JSON string the model sent.

    Never raises: an unknown tool, malformed JSON, invalid arguments, an invalid decision or an
    unknown language return `{"error": message}`. Any other failure inside a tool (a render
    error, a bug) is logged with its traceback and also returned as an error dict.
    """
    if name not in _TOOLS:
        return {"error": f"unknown tool {name!r}; expected one of {sorted(_TOOLS)}"}
    model, function = _TOOLS[name]
    try:
        args = model.model_validate_json(arguments)
        if context.lang not in LANGUAGES:
            raise ValueError(f"unknown language {context.lang!r}; expected one of {LANGUAGES}")
        return function(args, context)
    except (ValidationError, ValueError) as error:  # expected: the model can fix its call
        return {"error": str(error)}
    except Exception as error:  # unexpected: keep the loop alive but do not hide the bug
        logger.exception("tool %s failed", name)
        return {"error": f"{type(error).__name__}: {error}"}
