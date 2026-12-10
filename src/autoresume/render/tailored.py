"""Render a tailoring decision: resolve it against its base archetype, then render the PDF."""

from pathlib import Path

from autoresume.agents.decision import TailoringDecision
from autoresume.bank.schema import Archetype, Bank
from autoresume.render.render import body_size, page_count, render


def render_decision(
    bank: Bank,
    archetype: Archetype,
    decision: TailoringDecision,
    lang: str,
    out: Path,
) -> int:
    """Write the PDF of `decision` applied to `archetype` to `out` and return its page count.

    `archetype` is the decision's base (already resolved). A decision that overflows the page
    still writes the PDF and returns 2 or more: the caller decides what to do.
    """
    resolved = decision.resolved({archetype.id: archetype})
    render(bank, resolved, lang, out)
    return page_count(out)


def render_decision_report(
    bank: Bank,
    archetype: Archetype,
    decision: TailoringDecision,
    lang: str,
    out: Path,
) -> tuple[int, float]:
    """Write the PDF like `render_decision`; return (page count, body size in points)."""
    resolved = decision.resolved({archetype.id: archetype})
    render(bank, resolved, lang, out)
    return page_count(out), body_size(bank, resolved, lang)
