"""Read-only tools of the tailoring loop.

How tool calling works: the model replies with a tool name and a JSON string of arguments; the
loop calls `run_tool(name, arguments, context)`; the result dict goes back to the model as the
tool's answer. Three read-only tools are `search_bank` (look up bullets, projects and
skills), `render_draft` (render a decision and report how well it fills the page) and
`check_drift` (compare a decision's bullets with the base archetype's). The fourth,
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

import logging
import tempfile
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated, Any

from pydantic import BaseModel, ConfigDict, StringConstraints, ValidationError

from autoresume.agents.decision import MAX_BULLET_SWAPS, TailoringDecision
from autoresume.bank import Archetype, Bank
from autoresume.bank.loader import merge_archetype
from autoresume.bank.schema import referenced_ids
from autoresume.render.fit import FitRange
from autoresume.render.tailored import render_decision_report

# Prompt text the model reads: written by the user in P2.S6.
LANGUAGES = ("fr", "en")

logger = logging.getLogger(__name__)

TOOL_DESCRIPTIONS: dict[str, str] = {
    "search_bank": "TODO(PA): describe search_bank for the model.",
    "render_draft": "TODO(PA): describe render_draft for the model.",
    "check_drift": "TODO(PA): describe check_drift for the model.",
    "submit_decision": "TODO(PA): describe submit_decision for the model.",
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


class SearchArgs(BaseModel):
    """Arguments of `search_bank`."""

    model_config = ConfigDict(extra="forbid")

    query: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


class DecisionArgs(BaseModel):
    """Arguments of `render_draft` and `check_drift`: a tailoring decision as JSON."""

    model_config = ConfigDict(extra="forbid")

    decision: dict[str, Any]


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


def _search_bank(args: SearchArgs, context: ToolContext) -> dict[str, Any]:
    """Find bank entries that mention the query.

    The query is a free non-empty string, matched case-insensitively as a substring, in French
    and in English whatever the context language. A bullet matches on its text, its tags and the
    labels of its tag skills; a project on its name (a plain string, the same in every language);
    a skill on its id and label.

    Returns `{"matches": [{"id": str, "text": str}, ...]}`: bullets first, then projects, then
    skills, in bank order. `text` is the bullet text or skill label in the context language, or
    the project name. Bullet ids and project ids are not searched. An empty list means no match.
    """
    needle = args.query.lower()
    lang = context.lang
    skills = {s.id: s for s in context.bank.skills}
    matches: list[dict[str, str]] = []
    for bullet in context.bank.bullets():
        haystack = [bullet.text.fr, bullet.text.en, *bullet.tags]
        for tag in bullet.tags:
            if tag in skills:
                haystack += [skills[tag].label.fr, skills[tag].label.en]
        if any(needle in h.lower() for h in haystack):
            matches.append({"id": bullet.id, "text": getattr(bullet.text, lang)})
    for project in context.bank.projects:
        if needle in project.name.lower():
            matches.append({"id": project.id, "text": project.name})
    for skill in context.bank.skills:
        if any(needle in h.lower() for h in (skill.id, skill.label.fr, skill.label.en)):
            matches.append({"id": skill.id, "text": getattr(skill.label, lang)})
    return {"matches": matches}


def _hint(pages: int, status: str, column: str | None) -> str:
    """One-line advice for the model, from the page count, the status and the named column.

    "overflow" names the page count and asks to remove content; "cramped" asks to remove
    content and names the column; "too_empty" asks to add content to the named column. Returns
    "" for "ok".
    """
    if status == "overflow":
        return f"The draft takes {pages} pages: remove content to fit one page."
    if status == "cramped":
        return f"The {column} column is cramped: remove content."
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
    """
    report, status, column = _fit_report(args, context)
    return {
        "pages": report.pages,
        "body_size": report.body_size,
        "blank_main": report.blank_main,
        "blank_side": report.blank_side,
        "status": status,
        "column": column,
        "hint": _hint(report.pages, status, column),
    }


def _check_drift(args: DecisionArgs, context: ToolContext) -> dict[str, Any]:
    """Compare the decision's bullets with the base archetype's.

    Returns `{"added", "removed", "drift", "limit", "over_limit"}`: the bullet ids added to and
    removed from the base, the drift (the larger of the two counts), `MAX_BULLET_SWAPS` and
    whether the drift is above it. A decision over the limit is reported with its numbers, not
    rejected: the drift rule of `TailoringDecision` is not applied here. The other checks stay:
    `extends` must be the base and every id must exist in the bank, or an error is returned.
    This only reports numbers: `render_draft` is the real validity check of a decision.
    """
    _check_extends(args.decision, context)
    variant = Archetype.model_validate(args.decision)
    context.bank.check_archetype(variant)
    resolved = merge_archetype(variant, context.base)
    base_ids = referenced_ids(context.base.bullets)
    new_ids = referenced_ids(resolved.bullets)
    # Keep in sync with TailoringDecision._check_drift: it counts distinct ids (sets), so
    # duplicates in a list must not raise the drift here either.
    base_ids = list(dict.fromkeys(base_ids))
    new_ids = list(dict.fromkeys(new_ids))
    added = [i for i in new_ids if i not in base_ids]
    removed = [i for i in base_ids if i not in new_ids]
    drift = max(len(added), len(removed))
    return {
        "added": added,
        "removed": removed,
        "drift": drift,
        "limit": MAX_BULLET_SWAPS,
        "over_limit": drift > MAX_BULLET_SWAPS,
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
    caller needs no second render) or `{"status": "refused", "verdict", "column", "pages", "hint"}`.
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
    return {
        "status": "refused",
        "verdict": status,
        "column": column,
        "pages": report.pages,
        "hint": _hint(report.pages, status, column),
    }


_TOOLS: dict[str, tuple[type[BaseModel], Callable[[Any, ToolContext], dict[str, Any]]]] = {
    "search_bank": (SearchArgs, _search_bank),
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
