"""Tests for scripts/compare_tailor.py.

`tailor`, `tailor_loop` and the LLM client are faked: no model is called.
"""

import importlib.util
import re
from datetime import date
from pathlib import Path

import pytest

from autoresume import cli
from autoresume.agents.decision import TailoringDecision
from autoresume.agents.loop import LoopLimitError, LoopLimits, LoopTrace, TailorResult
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
TAG = "1200"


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
    monkeypatch.setattr(cli, "_make_client", lambda: _CostClient(["{}"] * 10))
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


def _folder(data, mode, stem="backend-python", tag=TAG):
    return data / "applications" / f"{date.today().isoformat()}_compare-{mode}-{stem}-{tag}"


def _main(compare_tailor, jd, *extra):
    return compare_tailor.main(["--archetype", "developer", "--jd", str(jd), "--tag", TAG, *extra])


def test_writes_two_folders_and_prints_one_row_per_run(env, compare_tailor, capsys):
    data, jd, calls = env
    code = _main(compare_tailor, jd)
    assert code == 0
    assert calls == ["single", "loop"]
    for mode in ("single", "loop"):
        folder = _folder(data, mode)
        assert (folder / "transcript.jsonl").exists()
        assert (folder / "decision.json").exists()
        assert (folder / "resume.pdf").exists()
    assert (_folder(data, "loop") / "trace.json").exists()
    out_lines = capsys.readouterr().out.splitlines()
    assert len(out_lines) == 4  # the loop limits, the header and two rows
    assert out_lines[2].split()[1] == "single"
    assert out_lines[3].split()[1] == "loop"


def test_table_holds_numbers_and_folder_names_only(env, compare_tailor, capsys):
    _, jd, _ = env
    _main(compare_tailor, jd)
    assert "Quokka" not in capsys.readouterr().out


def test_single_row_status_matches_fit_range_on_the_report(env, compare_tailor, known_decision):
    data, jd, _ = env
    rows = compare_tailor.compare(data, "developer", [jd], cli.DEFAULT_MODEL, tag=TAG)
    bank, archetypes = load_bank(BANK_DIR)
    report = render_decision_report(
        bank, archetypes["developer"], known_decision, "en", data / "expected.pdf"
    )
    single = next(row for row in rows if row.mode == "single")
    assert single.status == FitRange().check(report).status
    assert single.pages == report.pages
    assert single.body_size == report.body_size


def test_stricter_fit_range_gives_cramped_from_check(env, compare_tailor, known_decision):
    data, jd, _ = env
    strict = FitRange(min_body_size=1000.0)  # every page is below this: cramped
    rows = compare_tailor.compare(data, "developer", [jd], cli.DEFAULT_MODEL, fit=strict, tag=TAG)
    bank, archetypes = load_bank(BANK_DIR)
    report = render_decision_report(
        bank, archetypes["developer"], known_decision, "en", data / "expected.pdf"
    )
    single = next(row for row in rows if row.mode == "single")
    assert single.status == "cramped"
    assert single.status == strict.check(report).status


def test_loop_limit_gives_a_no_decision_row_and_keeps_the_trace(env, compare_tailor, monkeypatch):
    data, jd, _ = env

    def stopped(*args, **kwargs):
        raise LoopLimitError("limit reached", LoopTrace(turns=12, total_cost=0.5))

    monkeypatch.setattr(compare_tailor, "tailor_loop", stopped)
    rows = compare_tailor.compare(data, "developer", [jd], cli.DEFAULT_MODEL, tag=TAG)
    loop = next(row for row in rows if row.mode == "loop")
    assert loop.status == compare_tailor.NO_DECISION
    assert loop.turns == 12
    assert (_folder(data, "loop") / "trace.json").exists()


def test_tailoring_error_gives_a_no_decision_row(env, compare_tailor, monkeypatch):
    data, jd, _ = env

    def broken(*args, **kwargs):
        raise TailoringError("invalid")

    monkeypatch.setattr(compare_tailor, "tailor", broken)
    rows = compare_tailor.compare(data, "developer", [jd], cli.DEFAULT_MODEL, tag=TAG)
    single = next(row for row in rows if row.mode == "single")
    assert single.status == compare_tailor.NO_DECISION
    assert single.pages is None


def test_unexpected_error_is_a_failed_row_and_the_other_run_goes_on(
    env, compare_tailor, monkeypatch, capsys
):
    data, jd, calls = env

    def network_down(*args, **kwargs):
        raise ConnectionError("no route")

    monkeypatch.setattr(compare_tailor, "tailor", network_down)
    rows = compare_tailor.compare(data, "developer", [jd], cli.DEFAULT_MODEL, tag=TAG)
    single = next(row for row in rows if row.mode == "single")
    loop = next(row for row in rows if row.mode == "loop")
    assert single.status == compare_tailor.FAILED
    assert loop.status in ("ok", "cramped", "too_empty")
    assert calls == ["loop"]
    assert "ConnectionError" in capsys.readouterr().err


def test_each_row_is_emitted_before_the_next_run_starts(
    env, compare_tailor, monkeypatch, known_decision
):
    data, jd, _ = env
    emitted = []
    seen_at_loop_start = []

    def fake_loop(jd_text, bank, archetype, client, model, limits, lang="en"):
        seen_at_loop_start.append(len(emitted))
        return TailorResult(known_decision, LoopTrace(turns=1, total_cost=0.0))

    monkeypatch.setattr(compare_tailor, "tailor_loop", fake_loop)
    compare_tailor.compare(data, "developer", [jd], cli.DEFAULT_MODEL, tag=TAG, emit=emitted.append)
    assert seen_at_loop_start == [1]  # the single row was emitted before the loop ran
    assert [row.mode for row in emitted] == ["single", "loop"]


def test_missing_key_stops_before_any_folder_is_created(env, compare_tailor, monkeypatch):
    data, jd, calls = env

    def no_key():
        raise RuntimeError("no API key")

    monkeypatch.setattr(cli, "_make_client", no_key)
    with pytest.raises(RuntimeError, match="no API key"):
        compare_tailor.compare(data, "developer", [jd], cli.DEFAULT_MODEL, tag=TAG)
    assert not (data / "applications").exists()
    assert calls == []


def test_repeat_run_with_another_tag_does_not_collide(env, compare_tailor):
    data, jd, _ = env
    assert _main(compare_tailor, jd) == 0
    rows = compare_tailor.compare(data, "developer", [jd], cli.DEFAULT_MODEL, tag="1300")
    assert len(rows) == 2
    assert all(row.folder.endswith("-1300") for row in rows)
    assert len(list((data / "applications").iterdir())) == 4


def test_default_tag_is_the_time_and_shared_by_every_run(env, compare_tailor):
    data, jd, _ = env
    rows = compare_tailor.compare(data, "developer", [jd], cli.DEFAULT_MODEL)
    tags = {re.search(r"-(\d{4})$", row.folder).group(1) for row in rows}
    assert len(tags) == 1


def test_existing_folder_stops_before_any_call(env, compare_tailor, capsys):
    data, jd, calls = env
    _folder(data, "loop").mkdir(parents=True)
    code = _main(compare_tailor, jd)
    assert code == 1
    assert calls == []
    assert "already exists" in capsys.readouterr().err


def test_unknown_archetype_exits_with_one(env, compare_tailor, capsys):
    _, jd, calls = env
    code = compare_tailor.main(["--archetype", "nobody", "--jd", str(jd), "--tag", TAG])
    assert code == 1
    assert calls == []
    assert "Unknown archetype" in capsys.readouterr().err


def test_missing_data_dir_exits_with_one(env, compare_tailor, monkeypatch, capsys):
    _, jd, _ = env
    monkeypatch.delenv("AUTORESUME_DATA_DIR")
    assert _main(compare_tailor, jd) == 1
    assert "AUTORESUME_DATA_DIR is not set" in capsys.readouterr().err


def _capture_limits(monkeypatch, compare_tailor, known_decision):
    seen = []

    def fake_loop(jd_text, bank, archetype, client, model, limits, lang="en"):
        seen.append(limits)
        return TailorResult(known_decision, LoopTrace(turns=1, total_cost=0.0))

    monkeypatch.setattr(compare_tailor, "tailor_loop", fake_loop)
    return seen


def test_limits_given_to_compare_reach_the_loop(env, compare_tailor, monkeypatch, known_decision):
    data, jd, _ = env
    seen = _capture_limits(monkeypatch, compare_tailor, known_decision)
    compare_tailor.compare(
        data, "developer", [jd], cli.DEFAULT_MODEL, tag=TAG, max_turns=7, max_cost=0.2
    )
    assert [(limits.max_turns, limits.max_cost) for limits in seen] == [(7, 0.2)]


def test_unset_limits_keep_the_loop_defaults(env, compare_tailor, monkeypatch, known_decision):
    data, jd, _ = env
    seen = _capture_limits(monkeypatch, compare_tailor, known_decision)
    compare_tailor.compare(data, "developer", [jd], cli.DEFAULT_MODEL, tag=TAG)
    default = LoopLimits()
    assert [(limits.max_turns, limits.max_cost) for limits in seen] == [
        (default.max_turns, default.max_cost)
    ]


def test_main_passes_the_options_and_prints_the_limits_once(
    env, compare_tailor, monkeypatch, known_decision, capsys
):
    _, jd, _ = env
    seen = _capture_limits(monkeypatch, compare_tailor, known_decision)
    code = _main(compare_tailor, jd, "--max-turns", "4", "--max-cost", "0.1")
    assert code == 0
    assert [(limits.max_turns, limits.max_cost) for limits in seen] == [(4, 0.1)]
    lines = capsys.readouterr().out.splitlines()
    assert lines[0] == "Loop limits: max_turns=4, max_cost=$0.10"
    assert sum(line.startswith("Loop limits:") for line in lines) == 1
    assert lines[1].startswith("folder")  # the limits come before the table
