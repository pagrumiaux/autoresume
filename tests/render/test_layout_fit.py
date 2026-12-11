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
    extra_jobs: int = 0,
    filler: int = 0,
    projects: int = 0,
    skills: int = 1,
    education: int = 0,
    role: str = "Dev",
    groups: list[list[str]] | None = None,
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
        "skills": [
            {"label": label, "category": f"cat{c}"}
            for c, labels in enumerate(
                groups or [[f"Skill {i} with a long label"] for i in range(skills)]
            )
            for label in labels
        ],
        "education": [
            {
                "institution": f"Institution {i}",
                "degree": f"Degree {i}",
                "topic": "Topic",
                "start": 2010,
                "end": 2012,
            }
            for i in range(education)
        ],
        "experiences": [
            {
                "org": "Acme",
                "role": role,
                "start": 2020,
                "end": None,
                "bullets": [f"Bullet {i} {sentence}." for i in range(bullets)],
            },
            *(
                {
                    "org": "Acme",
                    "role": f"Role{j}",
                    "start": 2010,
                    "end": 2012,
                    "bullets": [f"Other {j} bullet {sentence}."],
                }
                for j in range(1, extra_jobs + 1)
            ),
            *(
                [
                    {
                        "org": "Acme",
                        "role": "Filler",
                        "start": 2000,
                        "end": 2002,
                        "bullets": [f"Filler {i} {sentence}." for i in range(filler)],
                    }
                ]
                if filler
                else []
            ),
        ],
        "projects": [
            {"name": f"Proj{j}", "bullets": [f"Proj bullet {i} {sentence}." for i in range(2)]}
            for j in range(projects)
        ],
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
    assert 9 <= _bullet_size(small) <= 11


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
        skills, experience = _y_of(out, "SKILLS"), _y_of(out, "EXPERIENCE")
        assert abs(skills - experience) < 4


def test_bundled_icons_and_notice_exist_next_to_the_template():
    names = {p.stem for p in ICONS.glob("*.svg")}
    assert {"link", "phone", "globe", "linkedin", "github", "googlescholar", "spotify"} <= names
    assert (ICONS / "NOTICE.md").is_file()


def _job_gap_ratio(pdf: Path) -> float:
    """Distance from the first bullet to the next job title, in body-size units."""
    return (_y_of(pdf, "Bullet 0") - _y_of(pdf, "Role1")) / _bullet_size(pdf)


def test_gaps_between_jobs_grow_with_the_left_over_height(tmp_path):
    short = _compile(_data(bullets=1, extra_jobs=1), tmp_path / "short.pdf")
    full = _compile(_data(bullets=1, extra_jobs=1, filler=40), tmp_path / "full.pdf")
    assert page_count(short) == page_count(full) == 1
    assert _job_gap_ratio(short) > _job_gap_ratio(full)


def test_spread_gap_is_capped(tmp_path):
    out = _compile(_data(bullets=1, extra_jobs=1), tmp_path / "r.pdf")
    # Cap: 3 gap units of 0.3cm (25.5pt) on top of a normal gap of a few lines.
    assert (_y_of(out, "Bullet 0") - _y_of(out, "Role1")) < 25.5 + 6 * _bullet_size(out)


def test_content_stays_on_one_page_whatever_the_spreading(tmp_path):
    for jobs in (0, 1, 3):
        out = _compile(_data(bullets=3, extra_jobs=jobs, projects=2), tmp_path / "r.pdf")
        assert page_count(out) == 1


def test_no_projects_frees_height_for_a_bigger_size(tmp_path):
    with_projects = _compile(_data(bullets=30, projects=6), tmp_path / "with.pdf")
    without = _compile(_data(bullets=30, projects=0), tmp_path / "without.pdf")
    assert page_count(with_projects) == page_count(without) == 1
    assert _bullet_size(without) >= _bullet_size(with_projects)
    assert _bullet_size(without) > _bullet_size(with_projects)


def test_size_cap_is_eleven_points(tmp_path):
    out = _compile(_data(bullets=1), tmp_path / "r.pdf")
    assert _bullet_size(out) == 11


def _segments(pdf: Path) -> list[tuple[str, float, float]]:
    """(text, x, y) of every text segment of page 1, y counted up from the page bottom."""
    out: list[tuple[str, float, float]] = []

    def visit(text, cm, tm, font_dict, font_size):
        if text.strip():
            out.append((text, cm[4] + tm[4], cm[5] + tm[5]))

    PdfReader(io.BytesIO(pdf.read_bytes())).pages[0].extract_text(visitor_text=visit)
    return out


SIDEBAR_WIDTH_PT = 6.2 / 2.54 * 72
MIN_BOTTOM_MARGIN_PT = 28  # 1.2cm is 34pt at 9.5pt body size, a bit less at the 9pt minimum


def test_long_sidebar_without_projects_keeps_the_bottom_margin(tmp_path):
    out = _compile(_data(skills=9, education=5, projects=0), tmp_path / "r.pdf")
    assert page_count(out) == 1
    side = [y for _, x, y in _segments(out) if x < SIDEBAR_WIDTH_PT]
    assert min(side) >= MIN_BOTTOM_MARGIN_PT


def test_date_range_never_wraps_when_the_job_title_is_long(tmp_path):
    role = "PhD researcher (industrial CIFRE PhD with a very long title) at a lab"
    out = _compile(_data(bullets=1, role=role), tmp_path / "r.pdf")
    dates = [s for s, _, _ in _segments(out) if "2020" in s]
    assert dates
    assert all("Present" in s for s in dates)


def test_summary_is_one_point_bigger_than_the_body(tmp_path):
    sizes: dict[str, float] = {}

    def visit(text, cm, tm, font_dict, font_size):
        for key in ("Bullet 0", "Summary line"):
            if key in text:
                sizes[key] = font_size

    out = _compile(_data(summary="Summary line"), tmp_path / "r.pdf")
    PdfReader(io.BytesIO(out.read_bytes())).pages[0].extract_text(visitor_text=visit)
    assert sizes["Summary line"] == sizes["Bullet 0"] + 1


def test_only_the_first_skill_label_of_a_group_is_capitalised(tmp_path):
    groups = [["supervised learning", "pyTorch", "PyTorch", "git"], ["deep learning", "Spark"]]
    out = _compile(_data(groups=groups), tmp_path / "r.pdf")
    text = _text(out)
    assert "Supervised learning, pyTorch, PyTorch, git" in text
    assert "Deep learning, Spark" in text
    assert ", Git" not in text
    assert "Supervised Learning" not in text


def test_an_already_capitalised_first_skill_label_is_unchanged(tmp_path):
    out = _compile(_data(groups=[["PyTorch", "numpy"]]), tmp_path / "r.pdf")
    assert "PyTorch, numpy" in _text(out)


def test_content_that_fits_the_page_to_the_last_hundredth_of_a_point_still_compiles(tmp_path):
    """B-calibrate-typst-none: a column filling the page left no gap that fit (none * int)."""
    data = _data(bullets=2, words=15, extra_jobs=4, filler=12, projects=2, skills=1)
    out = _compile(data, tmp_path / "r.pdf")
    assert page_count(out) == 1
