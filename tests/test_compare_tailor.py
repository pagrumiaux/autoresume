"""Tests for scripts/compare_tailor.py.

`tailor`, `tailor_loop` and the LLM client are faked: no model is called.
"""

import importlib.util
from datetime import date
from pathlib import Path

import pytest

from autoresume import cli
from autoresume.agents.decision import TailoringDecision
from autoresume.agents.loop import LoopLimitError, LoopTrace, TailorResult
from autoresume.agents.tailor import TailoringError
from autoresume.bank import load_bank
from autoresume.llm import FakeLLMClient
from autoresume.llm.client import LLMResult
from autoresume.render.fit import FitRange
from autoresume.render.tailored import render_decision_report

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "scripts" / "compare_tailor.py"
FIXTURES = Path(__file__).parent / "fixtures"
BANK_DIR = FIXTURES / "bank"
RESPONSE = FIXTURES / "jds" / "backend-python.response.json"
JD_TEXT = "Quokka-secret-phrase: we need a Python backend developer."


@pytest.fixture(scope="module")
def compare_tailor():
    spec = importlib.util.spec_from_file_location("compare_tailor", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class _CostClient(FakeLLMClient):
    def complete(self, messages, **kwargs):
        super().complete(messages, **kwargs)
        return LLMResult("{}", 100, 20, 0.0123, 0.1)


@pytest.fixture
def known_decision():
    bank, archetypes = load_bank(BANK_DIR)
    return TailoringDecision.model_validate_json(
        RESPONSE.read_text(encoding="utf-8"),
        context={"bank": bank, "archetypes": archetypes},
    )


@pytest.fixture
def env(tmp_path, monkeypatch, compare_tailor, known_decision):
    data = tmp_path / "data"
    data.mkdir()
    for item in BANK_DIR.iterdir():
        (data / item.name).symlink_to(item)
    monkeypatch.setenv("AUTORESUME_DATA_DIR", str(data))
    monkeypatch.setattr(cli, "_make_client", lambda: _CostClient(["{}"]))
    calls = []

    def fake_tailor(jd_text, bank, archetype, client, model):
        calls.append("single")
        client.complete([], model=model, step="tailor")
        return known_decision

    def fake_loop(jd_text, bank, archetype, client, model, limits, lang="en"):
        calls.append("loop")
        client.complete([], model=model, step="tailor_loop")
        return TailorResult(known_decision, LoopTrace(turns=3, total_cost=0.05))

    monkeypatch.setattr(compare_tailor, "tailor", fake_tailor)
    monkeypatch.setattr(compare_tailor, "tailor_loop", fake_loop)
    jd = tmp_path / "backend-python.md"
    jd.write_text(JD_TEXT, encoding="utf-8")
    return data, jd, calls


def _folder(data, mode, stem="backend-python"):
    return data / "applications" / f"{date.today().isoformat()}_compare-{mode}-{stem}"


def test_writes_two_folders_and_prints_one_row_per_run(env, compare_tailor, capsys):
    data, jd, calls = env
    code = compare_tailor.main(["--archetype", "developer", "--jd", str(jd)])
    assert code == 0
    assert calls == ["single", "loop"]
    for mode in ("single", "loop"):
        folder = _folder(data, mode)
        assert (folder / "transcript.jsonl").exists()
        assert (folder / "decision.json").exists()
        assert (folder / "resume.pdf").exists()
    assert (_folder(data, "loop") / "trace.json").exists()
    out_lines = capsys.readouterr().out.splitlines()
    assert len(out_lines) == 3  # header and two rows
    assert out_lines[1].split()[1] == "single"
    assert out_lines[2].split()[1] == "loop"


def test_table_holds_numbers_and_folder_names_only(env, compare_tailor, capsys):
    _, jd, _ = env
    compare_tailor.main(["--archetype", "developer", "--jd", str(jd)])
    assert "Quokka" not in capsys.readouterr().out


def test_single_row_status_matches_fit_range_on_the_report(env, compare_tailor, known_decision):
    data, jd, _ = env
    rows = compare_tailor.compare(data, "developer", [jd], cli.DEFAULT_MODEL)
    bank, archetypes = load_bank(BANK_DIR)
    report = render_decision_report(
        bank, archetypes["developer"], known_decision, "en", data / "expected.pdf"
    )
    single = next(row for row in rows if row.mode == "single")
    assert single.status == FitRange().check(report).status
    assert single.pages == report.pages
    assert single.body_size == report.body_size


def test_loop_limit_gives_a_no_decision_row_and_keeps_the_trace(env, compare_tailor, monkeypatch):
    data, jd, _ = env

    def stopped(*args, **kwargs):
        raise LoopLimitError("limit reached", LoopTrace(turns=12, total_cost=0.5))

    monkeypatch.setattr(compare_tailor, "tailor_loop", stopped)
    rows = compare_tailor.compare(data, "developer", [jd], cli.DEFAULT_MODEL)
    loop = next(row for row in rows if row.mode == "loop")
    assert loop.status == compare_tailor.NO_DECISION
    assert loop.turns == 12
    assert (_folder(data, "loop") / "trace.json").exists()


def test_tailoring_error_gives_a_no_decision_row(env, compare_tailor, monkeypatch):
    data, jd, _ = env

    def broken(*args, **kwargs):
        raise TailoringError("invalid")

    monkeypatch.setattr(compare_tailor, "tailor", broken)
    rows = compare_tailor.compare(data, "developer", [jd], cli.DEFAULT_MODEL)
    single = next(row for row in rows if row.mode == "single")
    assert single.status == compare_tailor.NO_DECISION
    assert single.pages is None


def test_existing_folder_stops_before_any_call(env, compare_tailor, capsys):
    data, jd, calls = env
    _folder(data, "loop").mkdir(parents=True)
    code = compare_tailor.main(["--archetype", "developer", "--jd", str(jd)])
    assert code == 1
    assert calls == []
    assert "already exists" in capsys.readouterr().err


def test_unknown_archetype_exits_with_one(env, compare_tailor, capsys):
    _, jd, calls = env
    code = compare_tailor.main(["--archetype", "nobody", "--jd", str(jd)])
    assert code == 1
    assert calls == []
    assert "Unknown archetype" in capsys.readouterr().err


def test_missing_data_dir_exits_with_one(env, compare_tailor, monkeypatch, capsys):
    _, jd, _ = env
    monkeypatch.delenv("AUTORESUME_DATA_DIR")
    assert compare_tailor.main(["--archetype", "developer", "--jd", str(jd)]) == 1
    assert "AUTORESUME_DATA_DIR is not set" in capsys.readouterr().err
