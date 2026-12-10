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
        """Judge a one-page report.

        Cramped (body text below the minimum) wins over too empty. A cramped verdict names the
        column with the smaller blank (the fuller one); a tie names the main column. Too empty
        names the main column first when both are over their limit.

        Raises:
            ValueError: if the report is not exactly one page.
        """
        if report.pages != 1:
            raise ValueError(f"only one-page reports can be judged, got {report.pages} pages")

        if report.body_size < self.min_body_size:
            column = "main" if report.blank_main <= report.blank_side else "side"
            return FitVerdict("cramped", column)
        if report.blank_main > self.max_blank_main:
            return FitVerdict("too_empty", "main")
        if report.blank_side > self.max_blank_side:
            return FitVerdict("too_empty", "side")
        return FitVerdict("ok", None)
