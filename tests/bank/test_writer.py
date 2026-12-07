"""Tests for the bank writer, on a copy of the fake bank."""

import shutil
from datetime import date
from pathlib import Path

import pytest

from autoresume.agents.interview import Draft
from autoresume.bank import Bullet, Experience, Project, Skill, Text, load_bank
from autoresume.bank.loader import BankLoadError
from autoresume.bank.writer import write_draft

FIXTURE = Path(__file__).parent.parent / "fixtures" / "bank"


def _text(s: str) -> Text:
    return Text(fr=s, en=s)


@pytest.fixture
def bank_dir(tmp_path: Path) -> Path:
    dest = tmp_path / "bank"
    shutil.copytree(FIXTURE, dest)
    return dest


def test_new_experience_appended(bank_dir: Path) -> None:
    exp = Experience(
        id="new-job",
        org="New Org",
        role=_text("Dev"),
        start=date(2024, 1, 1),
        bullets=[Bullet(id="nj-1", tags=["python"], text=_text("Did things."))],
    )
    write_draft(bank_dir, Draft(entry=exp))
    bank, _ = load_bank(bank_dir)
    assert [e.id for e in bank.experiences] == ["acme-widgets", "new-job"]
    assert bank.experiences[1].start == date(2024, 1, 1)
    assert bank.experiences[1].bullets[0].id == "nj-1"
    assert "start: 2024-01-01" in (bank_dir / "bank.yaml").read_text()


def test_new_project_appended(bank_dir: Path) -> None:
    proj = Project(
        id="p2",
        name="P2",
        bullets=[Bullet(id="p2-1", tags=[], text=_text("Built."))],
    )
    write_draft(bank_dir, Draft(entry=proj))
    bank, _ = load_bank(bank_dir)
    assert [p.id for p in bank.projects] == ["toy-project", "p2"]


@pytest.mark.parametrize("parent", ["acme-widgets", "toy-project"])
def test_bullets_go_under_parent(bank_dir: Path, parent: str) -> None:
    bullet = Bullet(id="extra", tags=["python"], text=_text("Extra."))
    write_draft(bank_dir, Draft(entry=[bullet], parent_id=parent))
    bank, _ = load_bank(bank_dir)
    entry = next(e for e in bank.experiences + bank.projects if e.id == parent)
    assert entry.bullets[-1].id == "extra"
    assert sum(len(e.bullets) for e in bank.experiences + bank.projects) == 4


def test_new_skills_appended(bank_dir: Path) -> None:
    skill = Skill(id="rust", label=_text("Rust"), category="languages")
    bullet = Bullet(id="r1", tags=["rust"], text=_text("Used Rust."))
    write_draft(bank_dir, Draft(entry=[bullet], parent_id="toy-project", new_skills=[skill]))
    bank, _ = load_bank(bank_dir)
    assert [s.id for s in bank.skills] == ["python", "teamwork", "rust"]


def test_comments_and_entries_kept(bank_dir: Path) -> None:
    bank_file = bank_dir / "bank.yaml"
    bank_file.write_text(
        bank_file.read_text().replace("projects:\n", "projects:\n  # my project note\n")
    )
    before = bank_file.read_text()
    bullet = Bullet(id="extra", tags=[], text=_text("Extra."))
    write_draft(bank_dir, Draft(entry=[bullet], parent_id="toy-project"))
    after = (bank_dir / "bank.yaml").read_text()
    assert "# Small fictional bank for unit tests." in after
    assert "id: acme-script" in after
    assert "label: {fr: Python, en: Python}" in after
    assert "# my project note" in after
    assert after.startswith(before.split("  - id: toy-project")[0])
    assert after.startswith(before.rstrip("\n").rsplit("\n", 5)[0])


def test_restores_file_when_bank_no_longer_loads(bank_dir: Path) -> None:
    (bank_dir / "archetypes" / "broken.yaml").write_text("id: broken\nbullets: [nope]\n")
    original = (bank_dir / "bank.yaml").read_bytes()
    bullet = Bullet(id="extra", tags=[], text=_text("Extra."))
    with pytest.raises(BankLoadError):
        write_draft(bank_dir, Draft(entry=[bullet], parent_id="toy-project"))
    assert (bank_dir / "bank.yaml").read_bytes() == original
