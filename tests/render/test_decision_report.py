"""Tests for render_decision_report (P2.S2).

Goal: Rendering a decision can also report the body text size the template chose, so the loop
can tell a comfortable one-page fit from a cramped one at the 9pt minimum.

Fixtures: tests/fixtures/render/ (the unit-test bank plus long bullets, and three decisions).
"""

import json
from pathlib import Path

import pytest
from pypdf import PdfReader

from autoresume.agents.decision import TailoringDecision
from autoresume.bank.loader import load_bank
from autoresume.render.tailored import render_decision, render_decision_report

FIXTURES = Path(__file__).parent.parent / "fixtures" / "render"


@pytest.fixture
def loaded():
    return load_bank(FIXTURES / "bank")


def _decision(name: str, bank, archetypes) -> TailoringDecision:
    data = json.loads((FIXTURES / f"{name}.json").read_text())
    return TailoringDecision.model_validate(data, context={"bank": bank, "archetypes": archetypes})


def _report(loaded, name: str, out: Path, lang: str = "en"):
    bank, archetypes = loaded
    decision = _decision(name, bank, archetypes)
    return render_decision_report(bank, archetypes["developer"], decision, lang, out)


def test_short_decision_reports_11pt_and_one_page(loaded, tmp_path):
    report = _report(loaded, "short", tmp_path / "r.pdf")
    assert report.pages == 1
    assert report.body_size == 11


def test_medium_decision_reports_a_size_strictly_between_9_and_11_on_one_page(loaded, tmp_path):
    report = _report(loaded, "medium", tmp_path / "r.pdf")
    assert report.pages == 1
    assert 9 < report.body_size < 11


def test_overflow_decision_reports_9pt_and_two_or_more_pages(loaded, tmp_path):
    report = _report(loaded, "overflow", tmp_path / "r.pdf")
    assert report.pages >= 2
    assert report.body_size == 9


def test_report_writes_the_pdf_with_the_reported_page_count(loaded, tmp_path):
    out = tmp_path / "r.pdf"
    report = _report(loaded, "overflow", out)
    assert out.exists()
    assert len(PdfReader(out).pages) == report.pages


@pytest.mark.parametrize("lang", ["fr", "en"])
def test_report_works_in_both_languages(loaded, lang, tmp_path):
    report = _report(loaded, "short", tmp_path / "r.pdf", lang)
    assert (report.pages, report.body_size) == (1, 11)


def test_reported_size_is_the_size_of_the_text_in_the_pdf(loaded, tmp_path):
    out = tmp_path / "r.pdf"
    size = _report(loaded, "medium", out).body_size
    seen: set[float] = set()

    def visit(text, cm, tm, font_dict, font_size):
        if "word" in text:
            seen.add(round(font_size * abs(tm[0]), 2))

    PdfReader(out).pages[0].extract_text(visitor_text=visit)
    assert seen == {round(size, 2)}


@pytest.mark.parametrize("name", ["short", "medium", "overflow"])
def test_render_decision_keeps_returning_the_page_count(loaded, name, tmp_path):
    bank, archetypes = loaded
    decision = _decision(name, bank, archetypes)
    out = tmp_path / "r.pdf"
    result = render_decision(bank, archetypes["developer"], decision, "en", out)
    assert isinstance(result, int)
    assert result == len(PdfReader(out).pages)


# P2.S12
# Goal: Rendering a decision also reports how much of the page each column leaves empty once the
# gaps are at their cap, so the loop can tell a too-empty page from a well-filled one at 11pt.


@pytest.mark.parametrize("name", ["short", "sparse", "medium", "overflow"])
def test_blanks_are_fractions_between_0_and_1(loaded, name, tmp_path):
    report = _report(loaded, name, tmp_path / "r.pdf")
    assert 0 <= report.blank_main <= 1
    assert 0 <= report.blank_side <= 1


def test_sparse_decision_reports_one_page_11pt_and_an_empty_main_column(loaded, tmp_path):
    report = _report(loaded, "sparse", tmp_path / "r.pdf")
    assert report.pages == 1
    assert report.body_size == 11
    assert report.blank_main > 0.2


def test_medium_decision_leaves_both_columns_nearly_full(loaded, tmp_path):
    report = _report(loaded, "medium", tmp_path / "r.pdf")
    # Bound raised from 0.05 to 0.10 for the 0.2cm gap cap: the sidebar blank at the cap is 0.092
    # (it was 0.040 at 0.3cm), so the old bound would fail without the page being emptier.
    assert report.blank_main < 0.10
    assert report.blank_side < 0.10


def test_overflow_decision_reports_no_blank_on_page_1(loaded, tmp_path):
    report = _report(loaded, "overflow", tmp_path / "r.pdf")
    assert report.blank_main == 0
    assert report.blank_side == 0


def test_sparse_main_column_is_emptier_than_short(loaded, tmp_path):
    sparse = _report(loaded, "sparse", tmp_path / "a.pdf")
    short = _report(loaded, "short", tmp_path / "b.pdf")
    assert sparse.blank_main > short.blank_main
