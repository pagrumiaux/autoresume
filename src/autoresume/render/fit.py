"""How well a rendered decision fills its page."""

from typing import NamedTuple


class FitReport(NamedTuple):
    """Page count, body size (points) and the blank left in each column of page 1.

    A blank is the empty height of the column, gaps at their cap, as a fraction (0 to 1) of the
    page's content height.
    """

    pages: int
    body_size: float
    blank_main: float
    blank_side: float


class FitVerdict(NamedTuple):
    """Status of a page ("ok", "cramped" or "too_empty") and the column it names, or None."""

    status: str
    column: str | None


class FitRange:
    """The limits of a good page. Stub: P2.S16 implements it."""

    def __init__(self, min_body_size=10.0, max_blank_main=0.10, max_blank_side=0.10):
        self.min_body_size = min_body_size
        self.max_blank_main = max_blank_main
        self.max_blank_side = max_blank_side

    def check(self, report: FitReport) -> FitVerdict:
        """Judge a one-page report."""
        raise NotImplementedError
