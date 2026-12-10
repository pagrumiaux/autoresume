"""Render a bank and an archetype to a PDF through the Typst template."""

import json
from pathlib import Path

import typst
from pypdf import PdfReader

from autoresume.bank.schema import Archetype, Bank
from autoresume.render.headings import category_heading

TEMPLATE = Path(__file__).resolve().parent / "templates" / "resume.typ"
ROOT = TEMPLATE.parent

# Skills of this category only tag bullets: never printed
# (docs/decisions/2026-11-24-soft-skills-not-rendered.md).
HIDDEN_CATEGORY = "soft"

# Text shown for each profile link in the identity card (the URL is the click target).
LINK_LABELS = {
    "github": "GitHub",
    "linkedin": "LinkedIn",
    "scholar": "Scholar",
    "spotify": "Spotify",
    "website": "Website",
}


def sorted_bullets(bullets: list, chosen: list[str]) -> list:
    """Keep the bullets whose id is in `chosen`, in the order of `chosen`."""
    rank = {id_: i for i, id_ in enumerate(chosen)}
    return sorted((b for b in bullets if b.id in rank), key=lambda b: rank[b.id])


def _build_data(bank: Bank, archetype: Archetype, lang: str) -> dict:
    """Resolve the bank and archetype to the one-language data the template reads."""
    chosen = archetype.bullets if isinstance(archetype.bullets, list) else []
    by_id = {s.id: s for s in bank.skills}
    skills = [
        by_id[i] for i in archetype.skills_order or [] if by_id[i].category != HIDDEN_CATEGORY
    ]
    experiences = []
    for exp in bank.experiences:
        bullets = [getattr(b.text, lang) for b in sorted_bullets(exp.bullets, chosen)]
        if bullets:
            experiences.append(
                {
                    "org": exp.org,
                    "role": getattr(exp.role, lang),
                    "start": exp.start.year,
                    "end": exp.end.year if exp.end else None,
                    "bullets": bullets,
                }
            )
    projects = [
        {
            "name": p.name,
            "bullets": [getattr(b.text, lang) for b in sorted_bullets(p.bullets, chosen)],
        }
        for p in bank.projects
        if p.id in (archetype.projects or [])
    ]
    links = [
        {"label": LINK_LABELS[key], "url": value}
        for key in archetype.profile_links or []
        if (value := getattr(bank.profile, key, None))
    ]
    categories = dict.fromkeys(s.category for s in skills)
    return {
        "lang": lang,
        "name": bank.profile.name,
        "phone": bank.profile.phone,
        "links": links,
        "headline": getattr(archetype.headline, lang) if archetype.headline else "",
        "summary": getattr(archetype.summary, lang) if archetype.summary else None,
        "skills": [{"label": getattr(s.label, lang), "category": s.category} for s in skills],
        "category_titles": {c: category_heading(c, lang) for c in categories},
        "education": [
            {
                "institution": e.institution,
                "degree": getattr(e.degree, lang),
                "topic": getattr(e.topic, lang) if e.topic else None,
                "start": e.start,
                "end": e.end,
            }
            for e in bank.education
        ],
        "experiences": experiences,
        "projects": projects,
    }


def render(
    bank: Bank, archetype: Archetype, lang: str, out: Path, *, mark_columns: bool = False
) -> None:
    """Write the resume PDF of `archetype` in `lang` ("fr" or "en") to `out`.

    `mark_columns` (calibration only, off by default) draws a thin red line at the measured bottom
    of each column on page 1; the layout is unchanged.
    """
    data = _build_data(bank, archetype, lang)
    inputs = {"data": json.dumps(data)}
    if mark_columns:
        inputs["calibrate"] = "1"
    typst.compile(str(TEMPLATE), output=str(out), root=str(ROOT), sys_inputs=inputs)


def _query(bank: Bank, archetype: Archetype, lang: str, label: str):
    """Return the value of the metadata `label` of the compiled document."""
    data = _build_data(bank, archetype, lang)
    value = typst.query(
        str(TEMPLATE),
        label,
        field="value",
        one=True,
        root=str(ROOT),
        sys_inputs={"data": json.dumps(data)},
    )
    return json.loads(value)


def body_size(bank: Bank, archetype: Archetype, lang: str) -> float:
    """Return the body size (points) the template settles on, read from the compiled document."""
    return float(_query(bank, archetype, lang, "<body-size>"))


def column_blanks(bank: Bank, archetype: Archetype, lang: str) -> tuple[float, float]:
    """Return the (main, sidebar) blank of page 1 as fractions of the page height.

    Read from the compiled document: the empty height of each column once its gaps are at their
    cap. 0 when page 1 is full.
    """
    blanks = _query(bank, archetype, lang, "<blanks>")
    return float(blanks["main"]), float(blanks["side"])


def page_count(pdf: Path) -> int:
    """Return the number of pages of the PDF at `pdf`."""
    return len(PdfReader(pdf).pages)
