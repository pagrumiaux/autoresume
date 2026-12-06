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
    "phone": "+33 6 00 00 00 00",
    "website": "janedoe.example.org",
    "github": "github.example.org/janedoe",
    "linkedin": "linkedin.example.org/janedoe",
    "spotify": "spotify.example.org/janedoe",
}


def _bank_with_profile(bank: Bank) -> Bank:
    return Bank.model_validate({**bank.model_dump(mode="json"), "profile": PROFILE})


def _text(pdf: Path) -> str:
    return " ".join(" ".join(p.extract_text() for p in PdfReader(pdf).pages).split())


def _link_targets(pdf: Path) -> set[str]:
    return {
        annot.get_object()["/A"]["/URI"]
        for page in PdfReader(pdf).pages
        for annot in page.get("/Annots", [])
        if "/URI" in annot.get_object().get("/A", {})
    }


def _link(label: str, key: str) -> dict:
    return {"label": label, "url": PROFILE[key]}


def test_bank_accepts_a_profile():
    """A bank with a `profile` validates; unset links are None."""
    bank, _ = load_bank(FIXTURES / "bank")
    profile = _bank_with_profile(bank).profile
    assert profile.name == "Jane Doe"
    assert profile.scholar is None


@pytest.mark.parametrize("lang", ["fr", "en"])
def test_render_prints_name_phone_and_link_labels(lang, tmp_path):
    """The PDF header shows the profile's name, phone and link labels; URLs are click targets."""
    bank, archetypes = load_bank(FIXTURES / "bank")
    out = tmp_path / "r.pdf"
    render(_bank_with_profile(bank), archetypes["developer"], lang, out)
    text = _text(out)
    for value in ("Jane Doe", PROFILE["phone"], "Website", "GitHub"):
        assert value in text, value
    assert PROFILE["github"] not in text
    assert f"https://{PROFILE['github']}" in _link_targets(out)


def _links_for(profile_links: list[str], monkeypatch, tmp_path) -> list[str]:
    bank, archetypes = load_bank(FIXTURES / "bank")
    seen: dict = {}
    real = typst.compile

    def spy(*args, **kwargs):
        seen.update(json.loads(kwargs["sys_inputs"]["data"]))
        return real(*args, **kwargs)

    monkeypatch.setattr(typst, "compile", spy)
    archetype = archetypes["developer"].model_copy(update={"profile_links": profile_links})
    render(_bank_with_profile(bank), archetype, "en", tmp_path / "r.pdf")
    return seen["links"]


def test_only_the_archetype_links_are_passed_in_its_order(monkeypatch, tmp_path):
    """`profile_links` filters and orders the links given to the template."""
    links = _links_for(["linkedin", "github"], monkeypatch, tmp_path)
    assert links == [_link("LinkedIn", "linkedin"), _link("GitHub", "github")]


def test_a_listed_link_missing_from_the_profile_is_skipped(monkeypatch, tmp_path):
    """A link named by the archetype but unset in the profile (scholar) is left out."""
    links = _links_for(["scholar", "website"], monkeypatch, tmp_path)
    assert links == [_link("Website", "website")]


def test_unlisted_links_are_not_in_the_pdf(tmp_path):
    """A link the archetype does not list never reaches the PDF."""
    bank, archetypes = load_bank(FIXTURES / "bank")
    archetype = archetypes["developer"].model_copy(update={"profile_links": ["github"]})
    out = tmp_path / "r.pdf"
    render(_bank_with_profile(bank), archetype, "en", out)
    targets = _link_targets(out)
    assert f"https://{PROFILE['github']}" in targets
    assert f"https://{PROFILE['website']}" not in targets
    assert f"https://{PROFILE['spotify']}" not in targets
    assert "Website" not in _text(out)


def test_variant_inherits_profile_links_and_root_must_set_them():
    """A root without `profile_links` is rejected; a variant takes its parent's."""
    from pydantic import ValidationError

    from autoresume.bank.loader import merge_archetype
    from autoresume.bank.schema import Archetype

    root = {
        "id": "r",
        "description": "d",
        "headline": {"fr": "a", "en": "a"},
        "skills_order": [],
        "bullets": [],
        "projects": [],
        "signals": [],
    }
    with pytest.raises(ValidationError, match="profile_links"):
        Archetype.model_validate(root)
    parent = Archetype.model_validate({**root, "profile_links": ["github"]})
    child = Archetype(id="c", extends="r")
    assert merge_archetype(child, parent).profile_links == ["github"]


def test_every_profile_link_has_a_label():
    """Each link the schema accepts has a display label in the identity card."""
    from autoresume.bank.schema import PROFILE_LINKS
    from autoresume.render.render import LINK_LABELS

    assert set(LINK_LABELS) == set(PROFILE_LINKS)


def test_unknown_profile_link_is_rejected():
    """`check_archetype` names a profile link that is not a Profile link field."""
    bank, archetypes = load_bank(FIXTURES / "bank")
    bad = archetypes["developer"].model_copy(update={"profile_links": ["myspace"]})
    with pytest.raises(ValueError, match="myspace"):
        bank.check_archetype(bad)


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
