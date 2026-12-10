"""Read-only tools of the tailoring loop."""

import tempfile
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, ValidationError

from autoresume.agents.decision import MAX_BULLET_SWAPS, TailoringDecision
from autoresume.bank import Archetype, Bank
from autoresume.bank.schema import referenced_ids
from autoresume.render.fit import FitRange
from autoresume.render.tailored import render_decision_report

# Prompt text the model reads: written by the user in P2.S6.
TOOL_DESCRIPTIONS: dict[str, str] = {
    "search_bank": "TODO(PA): describe search_bank for the model.",
    "render_draft": "TODO(PA): describe render_draft for the model.",
    "check_drift": "TODO(PA): describe check_drift for the model.",
}


@dataclass
class ToolContext:
    """What the tools read: the bank, the base archetype, the fit range and the language."""

    bank: Bank
    base: Archetype
    fit_range: FitRange
    lang: str = "en"


class SearchArgs(BaseModel):
    """Arguments of `search_bank`."""

    model_config = ConfigDict(extra="forbid")

    query: str


class DecisionArgs(BaseModel):
    """Arguments of `render_draft` and `check_drift`: a tailoring decision as JSON."""

    model_config = ConfigDict(extra="forbid")

    decision: dict[str, Any]


def _parse_decision(args: DecisionArgs, context: ToolContext) -> TailoringDecision:
    return TailoringDecision.model_validate(
        args.decision,
        context={"bank": context.bank, "archetypes": {context.base.id: context.base}},
    )


def _search_bank(args: SearchArgs, context: ToolContext) -> dict[str, Any]:
    needle = args.query.lower()
    lang = context.lang
    matches: list[dict[str, str]] = []
    for bullet in context.bank.bullets():
        text = getattr(bullet.text, lang)
        if any(needle in s.lower() for s in [text, *bullet.tags]):
            matches.append({"id": bullet.id, "text": text})
    for project in context.bank.projects:
        if needle in project.name.lower():
            matches.append({"id": project.id, "text": project.name})
    for skill in context.bank.skills:
        label = getattr(skill.label, lang)
        if any(needle in s.lower() for s in (skill.id, label)):
            matches.append({"id": skill.id, "text": label})
    return {"matches": matches}


def _hint(pages: int, status: str, column: str | None) -> str:
    if status == "overflow":
        return f"The draft takes {pages} pages: remove content to fit one page."
    if status == "cramped":
        return f"The {column} column is cramped: remove content."
    if status == "too_empty":
        return f"The {column} column has too much blank: add content to the {column} column."
    return ""


def _render_draft(args: DecisionArgs, context: ToolContext) -> dict[str, Any]:
    decision = _parse_decision(args, context)
    with tempfile.TemporaryDirectory() as folder:
        report = render_decision_report(
            context.bank, context.base, decision, context.lang, Path(folder) / "draft.pdf"
        )
    if report.pages != 1:
        # FitRange.check only judges one page: a longer draft is reported, not raised.
        status, column = "overflow", None
    else:
        status, column = context.fit_range.check(report)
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
    decision = _parse_decision(args, context)
    resolved = decision.resolved({context.base.id: context.base})
    base_ids = referenced_ids(context.base.bullets)
    new_ids = referenced_ids(resolved.bullets)
    added = [i for i in new_ids if i not in base_ids]
    removed = [i for i in base_ids if i not in new_ids]
    return {
        "added": added,
        "removed": removed,
        "drift": max(len(added), len(removed)),
        "limit": MAX_BULLET_SWAPS,
    }


_TOOLS: dict[str, tuple[type[BaseModel], Callable[[Any, ToolContext], dict[str, Any]]]] = {
    "search_bank": (SearchArgs, _search_bank),
    "render_draft": (DecisionArgs, _render_draft),
    "check_drift": (DecisionArgs, _check_drift),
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

    Never raises on bad input: an unknown tool, malformed JSON or invalid arguments return
    `{"error": message}`.
    """
    if name not in _TOOLS:
        return {"error": f"unknown tool {name!r}; expected one of {sorted(_TOOLS)}"}
    model, function = _TOOLS[name]
    try:
        args = model.model_validate_json(arguments)
        return function(args, context)
    except ValidationError as error:
        return {"error": str(error)}
