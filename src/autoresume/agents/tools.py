"""Read-only tools of the tailoring loop."""

from dataclasses import dataclass
from typing import Any

from autoresume.bank import Archetype, Bank
from autoresume.render.fit import FitRange

TOOL_DESCRIPTIONS: dict[str, str] = {}


@dataclass
class ToolContext:
    """What the tools read: the bank, the base archetype, the fit range and the language."""

    bank: Bank
    base: Archetype
    fit_range: FitRange
    lang: str = "en"


def tool_specs() -> list[dict[str, Any]]:
    """OpenAI-format tool definitions. Stub: not implemented yet."""
    raise NotImplementedError


def run_tool(name: str, arguments: str, context: ToolContext) -> dict[str, Any]:
    """Dispatch a tool call by name. Stub: not implemented yet."""
    raise NotImplementedError
