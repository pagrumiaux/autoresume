"""Render a tailoring decision: resolve it against its base archetype, then render the PDF."""

from pathlib import Path

from autoresume.agents.decision import TailoringDecision
from autoresume.bank.schema import Archetype, Bank
from autoresume.render.fit import FitReport
from autoresume.render.render import body_size, column_blanks, page_count, render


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
) -> FitReport:
    """Write the PDF like `render_decision`; return its `FitReport`."""
    resolved = decision.resolved({archetype.id: archetype})
    render(bank, resolved, lang, out)
    blank_main, blank_side = column_blanks(bank, resolved, lang)
    return FitReport(
        pages=page_count(out),
        body_size=body_size(bank, resolved, lang),
        blank_main=blank_main,
        blank_side=blank_side,
    )
