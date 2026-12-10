"""Tests for scripts/calibrate_fit.py (P2.S13).

Goal: A script renders a series of resumes from your real bank, from dense to sparse, and writes a
table of their fit numbers with an empty label column, so you can label them and we read the good
range from your labels.

Extra criterion agreed with the user: the calibration PDFs show a thin red line at the measured
bottom of each column, so the blank numbers can be checked by eye. It is a template option set
only by the script (off by default): normal renders stay byte-for-byte as before.

Fixture bank (tests/fixtures/render/bank) in bank order: acme-script, acme-team, medium-a,
medium-b, huge-a, huge-b (experience), toy-bullet (project). Archetypes in the temporary data dir:
- developer: [acme-script, acme-team]  (5 unselected bullets, 2 removable)
- analyst:   [acme-script, toy-bullet, acme-team]  (4 unselected bullets, 3 removable)
"""

import csv
import os
import re
import shutil
import subprocess
import sys
from datetime import date
from pathlib import Path

import pytest
from pypdf import PdfReader

from autoresume.bank.loader import load_bank
from autoresume.render.render import body_size, column_blanks, render

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "scripts" / "calibrate_fit.py"
FIXTURE_BANK = ROOT / "tests" / "fixtures" / "render" / "bank"

COLUMNS = [
    "file",
    "archetype",
    "lang",
    "variant",
    "pages",
    "body_size",
    "blank_main",
    "blank_side",
    "label",
]
EXPECTED = {
    "developer": ["base", "add1", "add2", "add3", "add4", "remove1", "remove2"],
    "analyst": ["base", "add1", "add2", "add3", "add4", "remove1", "remove2", "remove3"],
}
# Typst writes a red stroke colour as "1 0 0 SCN" (checked on a bare red line).
RED_LINE = re.compile(rb"\b1 0 0 SCN\b")

ANALYST = """\
id: analyst
description: Second archetype for the calibration tests.
headline:
  fr: Analyste
  en: Analyst
summary:
  fr: Analyste de données.
  en: Data analyst.
skills_order: [python, teamwork]
bullets: [acme-script, toy-bullet, acme-team]
projects: [toy-project]
profile_links: [github]
signals:
  - python
"""


def _run(data_dir: Path | None, cwd: Path) -> subprocess.CompletedProcess[str]:
    assert SCRIPT.exists(), "scripts/calibrate_fit.py is missing"
    env = {k: v for k, v in os.environ.items() if k != "AUTORESUME_DATA_DIR"}
    if data_dir is not None:
        env["AUTORESUME_DATA_DIR"] = str(data_dir)
    return subprocess.run(
        [sys.executable, str(SCRIPT)], capture_output=True, text=True, env=env, cwd=cwd
    )


def _repo_state() -> str:
    return subprocess.run(
        ["git", "status", "--porcelain", "--ignored"], capture_output=True, text=True, cwd=ROOT
    ).stdout


def _pdf_text(path: Path) -> str:
    return " ".join(" ".join(p.extract_text().split()) for p in PdfReader(path).pages)


def _red_lines(path: Path) -> int:
    page = PdfReader(path).pages[0]
    return len(RED_LINE.findall(page.get_contents().get_data()))


@pytest.fixture(scope="module")
def run(tmp_path_factory):
    """Run the script once on the fake bank: (data_dir, outcome, repo before, repo after, cwd)."""
    base = tmp_path_factory.mktemp("calib")
    data_dir = base / "data"
    shutil.copytree(FIXTURE_BANK, data_dir)
    (data_dir / "archetypes" / "analyst.yaml").write_text(ANALYST)
    cwd = base / "cwd"
    cwd.mkdir()
    before = _repo_state()
    outcome = _run(data_dir, cwd)
    return data_dir, outcome, before, _repo_state(), cwd


@pytest.fixture(scope="module")
def out_dir(run):
    data_dir, outcome, *_ = run
    assert outcome.returncode == 0, outcome.stderr
    return data_dir / "calibration" / date.today().isoformat()


@pytest.fixture(scope="module")
def rows(out_dir):
    with (out_dir / "fit.csv").open(newline="") as f:
        return list(csv.DictReader(f))


def _expected_names() -> set[str]:
    return {
        f"{arch}-{lang}-{variant}.pdf"
        for arch, variants in EXPECTED.items()
        for lang in ("fr", "en")
        for variant in variants
    }


# --- environment and where files go ---


def test_unset_data_dir_exits_non_zero_with_a_message(tmp_path):
    outcome = _run(None, tmp_path)
    assert outcome.returncode != 0
    assert "AUTORESUME_DATA_DIR" in outcome.stderr + outcome.stdout
    assert list(tmp_path.iterdir()) == []


def test_writes_only_under_calibration_dated_folder(run):
    data_dir, outcome, *_ = run
    assert outcome.returncode == 0, outcome.stderr
    known = {p.relative_to(FIXTURE_BANK) for p in FIXTURE_BANK.rglob("*")}
    known.add(Path("archetypes/analyst.yaml"))
    dated = Path("calibration") / date.today().isoformat()
    for path in data_dir.rglob("*"):
        rel = path.relative_to(data_dir)
        assert rel in known or rel == Path("calibration") or rel == dated or dated in rel.parents, (
            rel
        )


def test_writes_nothing_inside_the_repo_or_the_working_directory(run):
    _, outcome, before, after, cwd = run
    assert outcome.returncode == 0, outcome.stderr
    assert after == before
    assert list(cwd.iterdir()) == []


def test_the_bank_files_are_left_untouched(run):
    data_dir, outcome, *_ = run
    assert outcome.returncode == 0, outcome.stderr
    assert (data_dir / "bank.yaml").read_bytes() == (FIXTURE_BANK / "bank.yaml").read_bytes()


# --- the variants ---


def test_pdf_names_cover_each_archetype_language_and_variant(out_dir):
    assert {p.name for p in out_dir.glob("*.pdf")} == _expected_names()


def test_adds_stop_at_4_and_removes_at_the_selection_size(out_dir):
    names = {p.name for p in out_dir.glob("*.pdf")}
    assert "developer-en-add5.pdf" not in names
    assert "developer-en-remove3.pdf" not in names
    assert "analyst-en-remove4.pdf" not in names


def test_each_add_variant_puts_one_more_unselected_bullet_in_bank_order(out_dir):
    # developer: the first unselected bullet in bank order is medium-a (words "word0 ...").
    base = _pdf_text(out_dir / "developer-en-base.pdf")
    add1 = _pdf_text(out_dir / "developer-en-add1.pdf")
    assert "word0" not in base
    assert "word0" in add1
    # toy-bullet is the 5th unselected bullet: add4 must not reach it.
    assert "Wrote a small demo game" not in _pdf_text(out_dir / "developer-en-add4.pdf")


def test_add_variants_of_analyst_add_bullets_beyond_the_selection(out_dir):
    base = _pdf_text(out_dir / "analyst-en-base.pdf")
    add1 = _pdf_text(out_dir / "analyst-en-add1.pdf")
    assert "Automated a weekly report" in base
    assert "Wrote a small demo game" in base
    assert "word0" not in base
    assert "word0" in add1


def test_remove_variants_drop_bullets_from_the_end_of_the_selection(out_dir):
    base = _pdf_text(out_dir / "analyst-en-base.pdf")
    r1 = _pdf_text(out_dir / "analyst-en-remove1.pdf")
    r2 = _pdf_text(out_dir / "analyst-en-remove2.pdf")
    assert "internal redesign" in base
    assert "internal redesign" not in r1 and "demo game" in r1
    assert "demo game" not in r2 and "weekly report" in r2


def test_remove_variants_work_in_french(out_dir):
    base = _pdf_text(out_dir / "developer-fr-base.pdf")
    r1 = _pdf_text(out_dir / "developer-fr-remove1.pdf")
    assert "refonte interne" in base
    assert "refonte interne" not in r1
    assert "rapport hebdomadaire" in r1


def test_base_is_the_archetypes_own_selection_in_both_languages(out_dir):
    assert "Automated a weekly report" in _pdf_text(out_dir / "developer-en-base.pdf")
    assert "Automatisé un rapport hebdomadaire" in _pdf_text(out_dir / "developer-fr-base.pdf")


# --- fit.csv ---


def test_csv_has_the_columns_in_order(out_dir):
    header = (out_dir / "fit.csv").read_text().splitlines()[0]
    assert header.split(",") == COLUMNS


def test_csv_has_one_row_per_pdf(rows, out_dir):
    assert {r["file"] for r in rows} == {p.name for p in out_dir.glob("*.pdf")}
    assert len(rows) == len(_expected_names())


def test_csv_label_is_empty_everywhere(rows):
    assert all(r["label"] == "" for r in rows)


def test_csv_identifies_archetype_language_and_variant(rows):
    for r in rows:
        assert r["file"] == f"{r['archetype']}-{r['lang']}-{r['variant']}.pdf"
    assert {(r["archetype"], r["lang"]) for r in rows} == {
        (a, lang) for a in EXPECTED for lang in ("fr", "en")
    }


def test_csv_pages_match_the_pdfs(rows, out_dir):
    for r in rows:
        assert int(r["pages"]) == len(PdfReader(out_dir / r["file"]).pages)
    assert any(int(r["pages"]) >= 2 for r in rows), "the dense end should overflow"
    assert any(int(r["pages"]) == 1 for r in rows)


def test_csv_numbers_are_the_template_fit_numbers(rows):
    bank, archetypes = load_bank(FIXTURE_BANK)
    row = next(r for r in rows if r["file"] == "developer-en-base.pdf")
    archetype = archetypes["developer"]
    main, side = column_blanks(bank, archetype, "en")
    assert float(row["body_size"]) == pytest.approx(body_size(bank, archetype, "en"))
    assert float(row["blank_main"]) == pytest.approx(main)
    assert float(row["blank_side"]) == pytest.approx(side)


def test_csv_blanks_are_fractions(rows):
    for r in rows:
        assert 0 <= float(r["blank_main"]) <= 1
        assert 0 <= float(r["blank_side"]) <= 1


def test_adding_bullets_never_leaves_more_blank_in_the_main_column(rows):
    by = {r["file"]: float(r["blank_main"]) for r in rows}
    chain = [by[f"developer-en-{v}.pdf"] for v in ("base", "add1", "add2", "add3", "add4")]
    assert chain == sorted(chain, reverse=True)


# --- red line option ---


def test_calibration_pdf_shows_a_red_line_at_the_bottom_of_each_column(out_dir):
    assert _red_lines(out_dir / "developer-en-base.pdf") == 2


def test_every_calibration_pdf_has_a_red_line_on_page_1(out_dir):
    for pdf in out_dir.glob("*.pdf"):
        assert _red_lines(pdf) >= 1, pdf.name


def test_normal_render_has_no_red_line(tmp_path):
    bank, archetypes = load_bank(FIXTURE_BANK)
    out = tmp_path / "n.pdf"
    render(bank, archetypes["developer"], "en", out)
    assert _red_lines(out) == 0


def test_normal_render_is_plain_and_has_the_same_text_twice(tmp_path):
    bank, archetypes = load_bank(FIXTURE_BANK)
    a, b = tmp_path / "a.pdf", tmp_path / "b.pdf"
    render(bank, archetypes["developer"], "en", a)
    render(bank, archetypes["developer"], "en", b)
    assert _red_lines(a) == 0
    assert _pdf_text(a) == _pdf_text(b)


def test_red_lines_sit_at_blank_times_page_height_from_the_bottom(out_dir, rows):
    row = next(r for r in rows if r["file"] == "developer-en-base.pdf")
    page = PdfReader(out_dir / row["file"]).pages[0]
    height = float(page.mediabox.height)
    content = page.get_contents().get_data()
    # Each red line is drawn after "q 1 0 0 -1 x y cm" (y counted up from the bottom of the page).
    ys = sorted(
        float(m) for m in re.findall(rb"1 0 0 -1 [-\d.]+ ([-\d.]+) cm/c0 CS 1 0 0 SCN", content)
    )
    expected = sorted(height * float(row[k]) for k in ("blank_main", "blank_side"))
    assert ys == pytest.approx(expected, abs=1.5)


def test_normal_render_has_the_same_text_as_the_calibration_pdf_but_differs_in_bytes(
    out_dir, tmp_path
):
    bank, archetypes = load_bank(FIXTURE_BANK)
    plain = tmp_path / "p.pdf"
    render(bank, archetypes["developer"], "en", plain)
    marked = out_dir / "developer-en-base.pdf"
    assert _pdf_text(plain) == _pdf_text(marked)
    assert plain.read_bytes() != marked.read_bytes()
