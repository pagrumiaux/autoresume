"""Tests for `add experience` and `add project` (P1.S15): model steps and writer are faked."""

from datetime import date
from pathlib import Path

import pytest
from typer.testing import CliRunner

from autoresume import cli
from autoresume.agents.interview import MAX_ROUNDS, Draft, Question, ReadyToDraft
from autoresume.bank.schema import Bullet, Experience, Project, Text

runner = CliRunner()
BANK_DIR = Path(__file__).parent / "fixtures" / "bank"


def _text(s: str) -> Text:
    return Text(fr=s + " fr", en=s + " en")


def _bullet(i: str) -> Bullet:
    return Bullet(id=i, tags=[], text=_text(i))


EXP = Draft(
    entry=Experience(
        id="e1", org="Acme", role=_text("Dev"), start=date(2020, 1, 1), bullets=[_bullet("b1")]
    )
)
PROJ = Draft(entry=Project(id="p1", name="Proj", bullets=[_bullet("b2")]))
BULLETS = Draft(entry=[_bullet("b3")], parent_id="x")


@pytest.fixture
def fakes(monkeypatch):
    monkeypatch.setenv("AUTORESUME_DATA_DIR", str(BANK_DIR))
    monkeypatch.setattr(cli, "_make_client", lambda: object())
    state = {"steps": [], "drafts": [], "histories": [], "saved": [], "save_error": None}

    def fake_next(history, bank, client, model, *, areas=None, kind=None):
        state.setdefault("kinds", []).append(kind)
        return state["steps"].pop(0)

    def fake_draft(history, bank, client, model):
        state["histories"].append([dict(m) for m in history])
        return state["drafts"].pop(0)

    def fake_write(bank_dir, d):
        if state["save_error"]:
            raise state["save_error"]
        state["saved"].append(d)

    monkeypatch.setattr(cli, "next_question", fake_next)
    monkeypatch.setattr(cli, "draft", fake_draft)
    monkeypatch.setattr(cli, "write_draft", fake_write)
    return state


def _run(cmd, text):
    return runner.invoke(cli.app, ["add", cmd], input=text)


def test_add_passes_kind(fakes):
    fakes["steps"] = [ReadyToDraft("enough")]
    fakes["drafts"] = [PROJ]
    _run("project", "summary\n\ny\ny\n")
    assert fakes["kinds"] == ["project"]


def test_cap_drafts_without_asking(fakes):
    fakes["steps"] = [Question(f"Q{i}?") for i in range(MAX_ROUNDS)] + [ReadyToDraft("cap")]
    fakes["drafts"] = [PROJ]
    result = _run("project", "sum\n\n" + "a\n\n" * MAX_ROUNDS + "s\n")
    assert result.exit_code == 0, result.output
    assert "Draft now?" not in result.output
    assert "Round cap reached" in result.output
    assert len(fakes["saved"]) == 1


def test_help_lists_both():
    result = runner.invoke(cli.app, ["add", "--help"])
    assert "experience" in result.output and "project" in result.output


def test_add_experience_save(fakes):
    fakes["steps"] = [ReadyToDraft("enough"), Question("Q1?")]
    fakes["drafts"] = [EXP]
    # "n" goes back to the questions; "done" ends them
    result = _run("experience", "my summary\n\nn\ndone\n\ns\n")
    assert result.exit_code == 0, result.output
    assert "Q1?" in result.output and "Draft now? [y/n]" in result.output
    assert fakes["saved"] == [EXP]
    assert "Experience" in fakes["histories"][0][-1]["content"]
    assert fakes["histories"][0][0] == {"role": "user", "content": "my summary"}
    assert "Dev fr" in result.output and "Dev en" in result.output


def test_add_project_revise_then_save(fakes):
    fakes["steps"] = [ReadyToDraft("ok")]
    fakes["drafts"] = [PROJ, PROJ]
    result = _run("project", "sum\n\ny\nr\nshorter\n\ns\n")
    assert result.exit_code == 0, result.output
    assert fakes["histories"][1][-1] == {"role": "user", "content": "shorter"}
    assert "Project" in fakes["histories"][0][-1]["content"]
    assert len(fakes["saved"]) == 1


def test_cancel_writes_nothing(fakes):
    fakes["steps"] = [ReadyToDraft("ok")]
    fakes["drafts"] = [PROJ]
    result = _run("project", "sum\n\ny\nc\n")
    assert result.exit_code == 0
    assert fakes["saved"] == []


def test_type_mismatch_retry(fakes):
    fakes["steps"] = [ReadyToDraft("ok")]
    fakes["drafts"] = [EXP, PROJ]
    result = _run("project", "sum\n\ny\ns\n")
    assert result.exit_code == 0, result.output
    assert "Wrong entry type" in fakes["histories"][1][-1]["content"]
    assert fakes["saved"] == [PROJ]


def test_type_mismatch_cap(fakes):
    fakes["steps"] = [ReadyToDraft("ok")]
    fakes["drafts"] = [EXP, EXP, PROJ]
    result = _run("project", "sum\n\ny\ns\n")
    assert result.exit_code != 0
    assert fakes["saved"] == []


def test_bullets_only_always_accepted(fakes):
    fakes["steps"] = [ReadyToDraft("ok")]
    fakes["drafts"] = [BULLETS]
    result = _run("project", "sum\n\ny\ns\n")
    assert result.exit_code == 0, result.output
    assert fakes["saved"] == [BULLETS]


def test_writer_error_exits_nonzero(fakes):
    fakes["steps"] = [ReadyToDraft("ok")]
    fakes["drafts"] = [PROJ]
    fakes["save_error"] = ValueError("boom")
    result = _run("project", "sum\n\ny\ns\n")
    assert result.exit_code != 0
    assert "boom" in result.output


def test_multiline_answer_summary_and_feedback(fakes):
    fakes["steps"] = [Question("1. a? 2. b?"), ReadyToDraft("ok")]
    fakes["drafts"] = [PROJ, PROJ]
    text = "line1\nline2\n\nans1\nans2\n\ny\nr\nfb1\nfb2\n\ns\n"
    result = _run("project", text)
    assert result.exit_code == 0, result.output
    first = fakes["histories"][0]
    assert first[0]["content"] == "line1\nline2"
    assert first[2] == {"role": "user", "content": "ans1\nans2"}
    assert fakes["histories"][1][-1]["content"] == "fb1\nfb2"


def test_done_alone_ends_questions(fakes):
    fakes["steps"] = [Question("Q?")]
    fakes["drafts"] = [PROJ]
    result = _run("project", "sum\n\ndone\n\ns\n")
    assert result.exit_code == 0, result.output
    assert [m["role"] for m in fakes["histories"][0]] == ["user", "system"]


def test_done_inside_longer_answer_is_not_done(fakes):
    fakes["steps"] = [Question("Q?"), ReadyToDraft("ok")]
    fakes["drafts"] = [PROJ]
    result = _run("project", "sum\n\ndone\nit works\n\ny\ns\n")
    assert result.exit_code == 0, result.output
    assert fakes["histories"][0][2]["content"] == "done\nit works"


def test_empty_input_asks_again(fakes):
    fakes["steps"] = [Question("Q?"), ReadyToDraft("ok")]
    fakes["drafts"] = [PROJ]
    result = _run("project", "\n\nsum\n\n\n\nans\n\ny\ns\n")
    assert result.exit_code == 0, result.output
    assert fakes["histories"][0][0]["content"] == "sum"
    assert fakes["histories"][0][2]["content"] == "ans"
