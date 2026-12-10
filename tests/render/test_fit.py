"""Tests for FitRange and its verdict (P2.S16).

Goal: A `FitRange` holds the limits of a good page and judges a `FitReport` as ok, cramped or
too empty, so the tools and the stop rule share one verdict.
"""

import pytest

from autoresume.render.fit import FitRange, FitReport, FitVerdict


def _r(size=11.0, main=0.05, side=0.05, pages=1) -> FitReport:
    return FitReport(pages=pages, body_size=size, blank_main=main, blank_side=side)


def test_defaults_are_10pt_and_ten_percent_blank():
    r = FitRange()
    assert (r.min_body_size, r.max_blank_main, r.max_blank_side) == (10.0, 0.10, 0.10)


def test_limits_can_be_set():
    r = FitRange(min_body_size=9.5, max_blank_main=0.2, max_blank_side=0.3)
    assert (r.min_body_size, r.max_blank_main, r.max_blank_side) == (9.5, 0.2, 0.3)


def test_page_inside_the_range_is_ok_with_no_column():
    assert FitRange().check(_r()) == FitVerdict("ok", None)


def test_values_exactly_at_the_limits_are_ok():
    assert FitRange().check(_r(size=10.0, main=0.10, side=0.10)).status == "ok"


def test_body_size_below_minimum_is_cramped():
    assert FitRange().check(_r(size=9.0, main=0.05, side=0.05)).status == "cramped"


def test_cramped_names_the_column_with_the_smallest_blank_main():
    v = FitRange().check(_r(size=9.0, main=0.0, side=0.05))
    assert v == FitVerdict("cramped", "main")


def test_cramped_names_the_full_column_side_when_main_is_25_percent_empty():
    v = FitRange().check(_r(size=9.0, main=0.25, side=0.0))
    assert v == FitVerdict("cramped", "side")


def test_main_blank_above_limit_is_too_empty_main():
    assert FitRange().check(_r(main=0.25)) == FitVerdict("too_empty", "main")


def test_side_blank_above_limit_is_too_empty_side():
    assert FitRange().check(_r(side=0.25)) == FitVerdict("too_empty", "side")


def test_main_wins_over_side_when_both_columns_are_too_empty():
    assert FitRange().check(_r(main=0.15, side=0.40)) == FitVerdict("too_empty", "main")


def test_cramped_wins_over_too_empty():
    v = FitRange().check(_r(size=9.0, main=0.40, side=0.40))
    assert v.status == "cramped"


def test_custom_limits_are_used_for_each_check():
    r = FitRange(min_body_size=9.0, max_blank_main=0.3, max_blank_side=0.05)
    assert r.check(_r(size=9.0, main=0.25, side=0.04)).status == "ok"
    assert r.check(_r(size=9.0, main=0.25, side=0.10)) == FitVerdict("too_empty", "side")
    assert r.check(_r(size=8.9)).status == "cramped"


def test_tie_on_blank_names_main_when_cramped():
    assert FitRange().check(_r(size=9.0, main=0.05, side=0.05)) == FitVerdict("cramped", "main")


@pytest.mark.parametrize("pages", [0, 2, 3])
def test_more_than_one_page_is_not_judged(pages):
    with pytest.raises(ValueError):
        FitRange().check(_r(pages=pages))
