"""How well a rendered decision fills its page."""

from typing import Literal, NamedTuple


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
    """Status of a page and the column it names, or None when the status names no column."""

    status: Literal["ok", "cramped", "too_empty"]
    column: Literal["main", "side"] | None


class FitRange:
    """The limits of a good page: a minimum body size and a maximum blank per column.

    The defaults are read from the labelled calibration resumes: 9pt is the template floor, and
    the main column may stay blank for at most 5% of the page, the sidebar for 15%. A page is
    judged with `check`, which returns the verdict the tailoring loop and the tools share.
    """

    def __init__(
        self,
        min_body_size: float = 9.0,
        max_blank_main: float = 0.05,
        max_blank_side: float = 0.15,
    ) -> None:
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
