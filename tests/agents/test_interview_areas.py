"""Tests for the optional interview areas file."""

from pathlib import Path

import pytest

from autoresume.agents.interview_areas import InterviewAreasError, load_interview_areas

EXAMPLE = Path(__file__).parents[2] / "examples" / "interview_areas.yaml"


def _write(tmp_path: Path, text: str) -> None:
    (tmp_path / "interview_areas.yaml").write_text(text, encoding="utf-8")


def test_missing_file_returns_none(tmp_path: Path) -> None:
    assert load_interview_areas(tmp_path) is None


def test_valid_file_returns_stripped_list(tmp_path: Path) -> None:
    _write(tmp_path, "- data (volume)\n- '  method  '\n")
    assert load_interview_areas(tmp_path) == ["data (volume)", "method"]


@pytest.mark.parametrize(
    "text",
    [
        "key: value\n",
        "just a string\n",
        "[]\n",
        "",
        "- ok\n- 3\n",
        "- ok\n- null\n",
        "- ok\n- '   '\n",
        "- ok\n- [nested]\n",
        "- [unclosed\n",
    ],
)
def test_malformed_file_raises(tmp_path: Path, text: str) -> None:
    _write(tmp_path, text)
    with pytest.raises(InterviewAreasError, match="interview_areas.yaml"):
        load_interview_areas(tmp_path)


def test_example_file_loads(tmp_path: Path) -> None:
    (tmp_path / "interview_areas.yaml").write_text(EXAMPLE.read_text(encoding="utf-8"))
    areas = load_interview_areas(tmp_path)
    assert areas is not None
    assert len(areas) == 12
