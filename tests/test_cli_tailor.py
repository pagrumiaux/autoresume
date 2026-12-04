"""Tests for the `tailor` command (P1.S10): `tailor` and the LLM client are faked."""

import json
from datetime import date
from pathlib import Path

import pytest
from typer.testing import CliRunner

from autoresume import cli
from autoresume.agents.decision import TailoringDecision
from autoresume.agents.tailor import TailoringError
from autoresume.bank import load_bank
from autoresume.llm import FakeLLMClient
from autoresume.llm.client import LLMResult
from autoresume.render import page_count

runner = CliRunner()
FIXTURES = Path(__file__).parent / "fixtures"
BANK_DIR = FIXTURES / "bank"
RESPONSE = FIXTURES / "jds" / "backend-python.response.json"


class _CostClient(FakeLLMClient):
    def complete(self, messages, **kwargs):
        super().complete(messages, **kwargs)
        return LLMResult("{}", 100, 20, 0.0123, 0.1)


@pytest.fixture
def env(tmp_path, monkeypatch):
    data = tmp_path / "data"
    data.mkdir()
    for item in BANK_DIR.iterdir():
        (data / item.name).symlink_to(item)
    monkeypatch.setenv("AUTORESUME_DATA_DIR", str(data))
    monkeypatch.setattr(cli, "_make_client", lambda: _CostClient(["{}"]))
    jd = tmp_path / "jd.md"
    jd.write_text("We need a Python backend developer.", encoding="utf-8")
    calls = []

    def fake_tailor(jd_text, bank, archetype, client, model):
        calls.append(model)
        client.complete([], model=model, step="tailor")
        _, archetypes = load_bank(BANK_DIR)
        return TailoringDecision.model_validate_json(
            RESPONSE.read_text(encoding="utf-8"),
            context={"bank": bank, "archetypes": archetypes},
        )

    monkeypatch.setattr(cli, "tailor", fake_tailor)
    return data, jd, calls


def _run(jd, *extra, name="acme"):
    return runner.invoke(
        cli.app,
        ["tailor", "--jd", str(jd), "--archetype", "developer", "--name", name, *extra],
    )


def _folder(data, name="acme"):
    return data / "applications" / f"{date.today().isoformat()}_{name}"


def test_creates_application_folder_and_prints_usage(env):
    data, jd, calls = env
    result = _run(jd, "--model", "some/model")
    assert result.exit_code == 0, result.output
    folder = _folder(data)
    assert (folder / "job_description.md").read_text(encoding="utf-8").startswith("We need")
    assert json.loads((folder / "decision.json").read_text(encoding="utf-8"))["extends"]
    assert page_count(folder / "resume.pdf") == 1
    assert calls == ["some/model"]
    assert "some/model" in result.output
    assert "100 input tokens" in result.output
    assert "20 output tokens" in result.output
    assert "0.0123" in result.output


def test_default_model_is_used(env):
    _, jd, calls = env
    assert _run(jd).exit_code == 0
    assert calls == [cli.DEFAULT_MODEL]


def test_existing_folder_is_not_overwritten(env):
    data, jd, calls = env
    folder = _folder(data)
    folder.mkdir(parents=True)
    (folder / "job_description.md").write_text("keep", encoding="utf-8")
    result = _run(jd)
    assert result.exit_code != 0
    assert "already exists" in result.output
    assert (folder / "job_description.md").read_text(encoding="utf-8") == "keep"
    assert calls == []


def test_overflowing_resume_exits_nonzero_but_keeps_folder(env, monkeypatch):
    data, jd, _ = env
    monkeypatch.setattr(cli, "render_decision", lambda *a, **k: 2)
    result = _run(jd)
    assert result.exit_code != 0
    assert "2 pages" in result.output
    assert (_folder(data) / "decision.json").is_file()


def test_tailoring_error_exits_nonzero(env, monkeypatch):
    data, jd, _ = env

    def boom(*a, **k):
        raise TailoringError("nope")

    monkeypatch.setattr(cli, "tailor", boom)
    result = _run(jd)
    assert result.exit_code != 0
    assert "nope" in result.output
    assert not _folder(data).exists()


def test_unknown_archetype_exits_nonzero(env):
    _, jd, _ = env
    result = runner.invoke(
        cli.app, ["tailor", "--jd", str(jd), "--archetype", "zzz", "--name", "x"]
    )
    assert result.exit_code != 0
    assert "zzz" in result.output
