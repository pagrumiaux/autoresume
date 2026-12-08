"""Tests for the resume template layout (Q-resume-layout-fit): size, top band, link icons.

Fixtures and synthetic data only. Template data is built by hand (the shape in resume.typ).
"""

import io
import json
from pathlib import Path

import typst
from pypdf import PdfReader

from autoresume.render import page_count
from autoresume.render.render import TEMPLATE

ICONS = TEMPLATE.parent / "icons"
LINKS = ["LinkedIn", "GitHub", "Scholar", "Google Scholar", "Spotify", "Website"]


def _data(
    bullets: int = 2,
    words: int = 10,
    links: list[str] | None = None,
    phone: str | None = "+00 0 00 00 00 00",
    summary: str | None = None,
) -> dict:
    sentence = " ".join(["word"] * words)
    return {
        "lang": "en",
        "name": "Jane Doe",
        "phone": phone,
        "links": [
            {"label": label, "url": f"{label.lower().replace(' ', '')}.example.org"}
            for label in (LINKS if links is None else links)
        ],
        "headline": "Headline",
        "summary": summary,
        "skills": [{"label": "Python", "category": "languages"}],
        "education": [],
        "experiences": [
            {
                "org": "Acme",
                "role": "Dev",
                "start": 2020,
                "end": None,
                "bullets": [f"Bullet {i} {sentence}." for i in range(bullets)],
            }
        ],
        "projects": [],
    }


def _compile(data: dict, out: Path) -> Path:
    typst.compile(
        str(TEMPLATE),
        output=str(out),
        root=str(TEMPLATE.parent),
        sys_inputs={"data": json.dumps(data)},
    )
    return out


def _text(pdf: Path) -> str:
    pages = PdfReader(io.BytesIO(pdf.read_bytes())).pages
    return " ".join(" ".join(p.extract_text() for p in pages).split())


def _bullet_size(pdf: Path) -> float:
    """Font size of the first printed bullet (the body size the template picked)."""
    sizes: list[float] = []

    def visit(text, cm, tm, font_dict, font_size):
        if "Bullet 0" in text:
            sizes.append(round(font_size * abs(tm[3]) if abs(tm[3]) != 1 else font_size, 2))

    PdfReader(io.BytesIO(pdf.read_bytes())).pages[0].extract_text(visitor_text=visit)
    assert sizes
    return sizes[0]


def _y_of(pdf: Path, needle: str) -> float:
    ys: list[float] = []

    def visit(text, cm, tm, font_dict, font_size):
        if needle in text:
            ys.append(cm[5] + tm[5])

    PdfReader(io.BytesIO(pdf.read_bytes())).pages[0].extract_text(visitor_text=visit)
    assert ys
    return ys[0]


def test_short_content_gets_a_bigger_size_than_long_content_that_still_fits(tmp_path):
    short = _compile(_data(bullets=2), tmp_path / "short.pdf")
    long = _compile(_data(bullets=36, words=14), tmp_path / "long.pdf")
    assert page_count(short) == 1
    assert page_count(long) == 1
    assert _bullet_size(short) > _bullet_size(long)


def test_text_size_stays_in_the_bounded_range(tmp_path):
    small = _compile(_data(bullets=1), tmp_path / "small.pdf")
    assert 9 <= _bullet_size(small) <= 10.5


def test_content_too_long_for_the_minimum_size_overflows_to_two_pages(tmp_path):
    out = _compile(_data(bullets=120), tmp_path / "huge.pdf")
    assert page_count(out) == 2


def test_unknown_link_label_falls_back_to_the_generic_icon(tmp_path):
    out = _compile(_data(links=["Mastodon"]), tmp_path / "r.pdf")
    assert page_count(out) == 1
    assert "Mastodon" in _text(out)


def test_every_known_link_label_renders_with_and_without_phone(tmp_path):
    for phone in ("+00 0 00 00 00 00", None):
        out = _compile(_data(phone=phone), tmp_path / "r.pdf")
        text = _text(out)
        assert all(label in text for label in LINKS)


def test_no_links_and_summary_null_still_render(tmp_path):
    out = _compile(_data(links=[], summary=None), tmp_path / "r.pdf")
    assert page_count(out) == 1


def test_first_sections_of_both_columns_start_at_the_same_height(tmp_path):
    for summary in (None, "A short summary. " * 8, "A long summary sentence. " * 40):
        out = _compile(_data(summary=summary), tmp_path / "r.pdf")
        skills, experience = _y_of(out, "SKILLS"), _y_of(out, "Experience")
        assert abs(skills - experience) < 4


def test_bundled_icons_and_notice_exist_next_to_the_template():
    names = {p.stem for p in ICONS.glob("*.svg")}
    assert {"link", "phone", "globe", "linkedin", "github", "googlescholar", "spotify"} <= names
    assert (ICONS / "NOTICE.md").is_file()
