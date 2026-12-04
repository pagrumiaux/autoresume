"""Tests for the resume header: the bank's `profile` reaches the PDF (B-resume-missing-header)."""

import json
from pathlib import Path

import pytest
import typst
from pypdf import PdfReader

from autoresume.bank.loader import load_bank
from autoresume.bank.schema import Bank
from autoresume.render import render

FIXTURES = Path(__file__).parent.parent / "fixtures"

PROFILE = {
    "name": "Jane Doe",
    "title": {"fr": "Ingénieure données", "en": "Data Engineer"},
    "phone": "+33 6 00 00 00 00",
    "website": "janedoe.example.org",
    "github": "github.com/janedoe",
}


def _bank_with_profile(bank: Bank) -> Bank:
    return Bank.model_validate({**bank.model_dump(mode="json"), "profile": PROFILE})


def _text(pdf: Path) -> str:
    return " ".join(" ".join(p.extract_text() for p in PdfReader(pdf).pages).split())


@pytest.mark.xfail(strict=True, reason="Bank has no profile yet")
def test_bank_accepts_a_profile():
    """A bank with a `profile` validates; unset links are None."""
    bank, _ = load_bank(FIXTURES / "bank")
    profile = _bank_with_profile(bank).profile  # type: ignore[attr-defined]
    assert profile.name == "Jane Doe"
    assert profile.scholar is None


@pytest.mark.xfail(strict=True, reason="render blanks the identity")
@pytest.mark.parametrize("lang", ["fr", "en"])
def test_render_prints_name_title_and_links(lang, tmp_path):
    """The PDF header shows the profile's name, title in `lang`, phone and links."""
    bank, archetypes = load_bank(FIXTURES / "bank")
    out = tmp_path / "r.pdf"
    render(_bank_with_profile(bank), archetypes["developer"], lang, out)
    text = _text(out)
    for value in (
        "Jane Doe",
        PROFILE["title"][lang],
        *(PROFILE[k] for k in ("phone", "website", "github")),
    ):
        assert value in text, value


@pytest.mark.xfail(strict=True, reason="render blanks the identity")
def test_render_data_has_no_blank_identity(monkeypatch, tmp_path):
    """The JSON given to Typst carries the profile, not empty strings."""
    bank, archetypes = load_bank(FIXTURES / "bank")
    seen: dict = {}
    real = typst.compile

    def spy(*args, **kwargs):
        seen.update(json.loads(kwargs["sys_inputs"]["data"]))
        return real(*args, **kwargs)

    monkeypatch.setattr(typst, "compile", spy)
    render(_bank_with_profile(bank), archetypes["developer"], "en", tmp_path / "r.pdf")
    assert seen["name"] == "Jane Doe"
    assert seen["title"] == "Data Engineer"
