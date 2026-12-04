"""Tests for render_decision (P1.S9)."""

import json
from pathlib import Path

import pytest
from pypdf import PdfReader

from autoresume.agents.decision import TailoringDecision
from autoresume.bank.loader import load_bank
from autoresume.render.tailored import render_decision

FIXTURES = Path(__file__).parent.parent / "fixtures"


@pytest.fixture
def loaded():
    return load_bank(FIXTURES / "bank")


def _decision(data: dict, bank, archetypes) -> TailoringDecision:
    return TailoringDecision.model_validate(data, context={"bank": bank, "archetypes": archetypes})


def _text(pdf: Path) -> str:
    return "\n".join(p.extract_text() for p in PdfReader(pdf).pages)


@pytest.mark.parametrize("file", sorted((FIXTURES / "jds").glob("*.response.json")))
@pytest.mark.parametrize("lang", ["fr", "en"])
def test_renders_each_fixture_response(loaded, file, lang, tmp_path):
    bank, archetypes = loaded
    decision = _decision(json.loads(file.read_text()), bank, archetypes)
    out = tmp_path / "r.pdf"
    pages = render_decision(bank, archetypes["developer"], decision, lang, out)
    assert out.exists()
    assert pages == 1


def test_bullets_follow_the_decision_order(loaded, tmp_path):
    bank, archetypes = loaded
    decision = _decision(
        {"id": "x", "extends": "developer", "bullets": ["acme-team", "acme-script"]},
        bank,
        archetypes,
    )
    out = tmp_path / "r.pdf"
    render_decision(bank, archetypes["developer"], decision, "en", out)
    text = _text(out)
    assert text.index("three colleagues") < text.index("weekly report")


def test_overflow_returns_two_and_still_writes_the_pdf(loaded, tmp_path):
    bank, archetypes = loaded
    bank.experiences[0].bullets[0].text.en = " ".join(["word"] * 950)
    decision = _decision({"id": "x", "extends": "developer"}, bank, archetypes)
    out = tmp_path / "r.pdf"
    assert render_decision(bank, archetypes["developer"], decision, "en", out) == 2
    assert out.exists()
