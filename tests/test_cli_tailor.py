"""Tests for the `tailor` command: `tailor` and the LLM client are faked."""

import json
from datetime import date
from pathlib import Path

import pytest
from typer.testing import CliRunner

from autoresume import cli
from autoresume.agents.decision import TailoringDecision
from autoresume.agents.loop import LoopLimitError, LoopLimits, LoopTrace, TailorResult
from autoresume.agents.tailor import TailoringError
from autoresume.bank import load_bank
from autoresume.llm import FakeLLMClient
from autoresume.llm.client import LLMResult
from autoresume.render import page_count
from autoresume.render.fit import FitRange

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
    result = _run(jd, "--single", "--model", "some/model")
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
    assert _run(jd, "--single").exit_code == 0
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
    result = _run(jd, "--single")
    assert result.exit_code != 0
    assert "2 pages" in result.output
    assert (_folder(data) / "decision.json").is_file()


def test_tailoring_error_exits_nonzero(env, monkeypatch):
    data, jd, _ = env

    def boom(*a, **k):
        raise TailoringError("nope")

    monkeypatch.setattr(cli, "tailor", boom)
    result = _run(jd, "--single")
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


# --- `tailor --loop` ---------------------------------------------------------------
#
# Goal: `autoresume tailor --loop` runs the tailoring loop instead of the single call and saves
# its trace in the application folder, so both can be compared on the same job descriptions.
#
# Assumed interface: `--loop` flag; `--max-turns`, `--max-cost`, `--min-size`, `--max-refusals`;
# `cli.tailor_loop` (imported into the cli module) is called as
# `tailor_loop(jd, bank, archetype, client, model, limits, lang)` (lang positional or keyword);
# `--min-size` sets `limits.fit_range.min_body_size`; `trace.json` keys: turns, tool_calls (the
# ordered list of tool names), total_cost, final_pages, body_size, blank_main, blank_side,
# fit_flag (null when not set). A LoopLimitError exits with code 1 and prints its message.

TRACE = LoopTrace(
    turns=3,
    tool_calls=["check_drift", "check_drift", "submit_decision"],
    total_cost=0.0421,
    final_pages=1,
    body_size=10.5,
    blank_main=0.04,
    blank_side=0.07,
    fit_flag="cramped",
)


@pytest.fixture
def loop_env(env, monkeypatch):
    data, jd, calls = env
    loop_calls = []

    def fake_tailor_loop(jd_text, bank, archetype, client, model, limits, lang="en"):
        loop_calls.append(
            {"jd": jd_text, "model": model, "limits": limits, "lang": lang, "client": client}
        )
        _, archetypes = load_bank(BANK_DIR)
        decision = TailoringDecision.model_validate_json(
            RESPONSE.read_text(encoding="utf-8"),
            context={"bank": bank, "archetypes": archetypes},
        )
        return TailorResult(decision, TRACE)

    monkeypatch.setattr(cli, "tailor_loop", fake_tailor_loop)
    return data, jd, calls, loop_calls


def _trace(data, name="acme"):
    return json.loads((_folder(data, name) / "trace.json").read_text(encoding="utf-8"))


def test_loop_runs_tailor_loop_instead_of_single_call(loop_env):
    """With --loop the loop runs with the JD text and the --model, and `tailor` is not called."""
    data, jd, calls, loop_calls = loop_env
    result = _run(jd, "--loop", "--model", "some/model")
    assert result.exit_code == 0, result.output
    assert calls == []
    assert [c["model"] for c in loop_calls] == ["some/model"]
    assert loop_calls[0]["jd"].startswith("We need")


def test_loop_limit_options_and_lang_reach_tailor_loop(loop_env):
    """The limit options and --lang are passed on to `tailor_loop`."""
    _, jd, _, loop_calls = loop_env
    result = _run(
        jd,
        "--loop",
        "--lang",
        "fr",
        "--max-turns",
        "5",
        "--max-cost",
        "0.25",
        "--min-size",
        "9.5",
        "--max-refusals",
        "4",
    )
    assert result.exit_code == 0, result.output
    limits = loop_calls[0]["limits"]
    assert limits.max_turns == 5
    assert limits.max_cost == 0.25
    assert limits.fit_range.min_body_size == 9.5
    assert limits.max_refusals == 4
    assert loop_calls[0]["lang"] == "fr"


def test_loop_without_limit_options_uses_loop_limits_defaults(loop_env):
    """Without the limit options the loop gets the `LoopLimits` defaults and lang 'en'."""
    _, jd, _, loop_calls = loop_env
    assert _run(jd, "--loop").exit_code == 0
    limits, defaults = loop_calls[0]["limits"], LoopLimits()
    assert limits.max_turns == defaults.max_turns
    assert limits.max_cost == defaults.max_cost
    assert limits.max_refusals == defaults.max_refusals
    fit, fit_defaults = limits.fit_range, FitRange()
    assert fit.min_body_size == fit_defaults.min_body_size
    assert fit.max_blank_main == fit_defaults.max_blank_main
    assert fit.max_blank_side == fit_defaults.max_blank_side
    assert loop_calls[0]["lang"] == "en"


def test_loop_folder_has_single_call_files_plus_trace(loop_env):
    """With --loop the folder holds the usual files plus trace.json, and the PDF is one page."""
    data, jd, _, _ = loop_env
    assert _run(jd, "--loop").exit_code == 0
    folder = _folder(data)
    assert {p.name for p in folder.iterdir()} == {
        "job_description.md",
        "decision.json",
        "resume.pdf",
        "trace.json",
    }
    assert json.loads((folder / "decision.json").read_text(encoding="utf-8"))["extends"]
    assert page_count(folder / "resume.pdf") == 1


def test_loop_trace_json_records_the_run(loop_env):
    """trace.json holds turns, tool calls by name, cost, pages, body size, blanks and fit flag."""
    data, jd, _, _ = loop_env
    assert _run(jd, "--loop").exit_code == 0
    trace = _trace(data)
    assert trace["turns"] == 3
    assert trace["tool_calls"] == ["check_drift", "check_drift", "submit_decision"]
    assert trace["total_cost"] == pytest.approx(0.0421)
    assert trace["final_pages"] == 1
    assert trace["body_size"] == 10.5
    assert trace["blank_main"] == 0.04
    assert trace["blank_side"] == 0.07
    assert trace["fit_flag"] == "cramped"


def test_loop_limit_error_exits_nonzero_and_writes_trace(loop_env, monkeypatch):
    """A LoopLimitError exits non-zero with its message and still writes trace.json."""
    data, jd, _, _ = loop_env
    partial = LoopTrace(turns=12, tool_calls=["check_drift"] * 11, total_cost=0.31)

    def boom(*a, **k):
        raise LoopLimitError("turn limit reached", partial)

    monkeypatch.setattr(cli, "tailor_loop", boom)
    result = _run(jd, "--loop")
    assert result.exit_code != 0
    assert "turn limit reached" in result.output
    trace = _trace(data)
    assert trace["turns"] == 12
    assert trace["tool_calls"] == ["check_drift"] * 11
    assert trace["total_cost"] == pytest.approx(0.31)
    assert trace["final_pages"] is None
    assert trace["fit_flag"] is None
    assert not (_folder(data) / "resume.pdf").exists()


def test_default_runs_the_loop_and_single_runs_the_single_call(loop_env):
    """Without options the loop runs; `--single` runs the single call and no trace is written."""
    data, jd, calls, loop_calls = loop_env
    assert _run(jd).exit_code == 0
    assert calls == []
    assert [c["model"] for c in loop_calls] == [cli.DEFAULT_MODEL]
    assert _trace(data)["turns"] == 3

    assert _run(jd, "--single", name="single").exit_code == 0
    assert calls == [cli.DEFAULT_MODEL]
    assert len(loop_calls) == 1
    assert not (_folder(data, "single") / "trace.json").exists()


def test_loop_option_is_still_accepted(loop_env):
    """`--loop` is accepted and runs the loop, as the default does."""
    _, jd, calls, loop_calls = loop_env
    assert _run(jd, "--loop").exit_code == 0
    assert calls == []
    assert len(loop_calls) == 1


def test_loop_and_single_together_exit_nonzero(loop_env):
    """`--loop` and `--single` are exclusive: nothing runs."""
    _, jd, calls, loop_calls = loop_env
    result = _run(jd, "--loop", "--single")
    assert result.exit_code != 0
    assert "exclusive" in result.output
    assert calls == [] and loop_calls == []


@pytest.mark.parametrize(
    "option",
    [
        ["--max-turns", "5"],
        ["--max-cost", "0.2"],
        ["--min-size", "9"],
        ["--max-refusals", "1"],
    ],
)
def test_loop_limit_option_with_single_exits_nonzero_before_any_call(loop_env, option):
    """A loop limit option with `--single` exits non-zero, names the option, and makes no folder."""
    data, jd, calls, loop_calls = loop_env
    result = _run(jd, "--single", *option)
    assert result.exit_code != 0
    assert option[0] in result.output
    assert calls == [] and loop_calls == []
    assert not (data / "applications").exists() or not any((data / "applications").iterdir())
