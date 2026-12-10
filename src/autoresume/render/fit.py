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
