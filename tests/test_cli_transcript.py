"""Tests for `tailor --transcript`: `transcript.jsonl` in the application folder, call by call.

The LLM client is faked; the loop and the single call are replaced by fakes that make calls
through the client handed to them, so the transcript is written by the CLI wrapper.
"""

import json
from datetime import date
from pathlib import Path

import httpx2 as httpx
import pytest
from typer.testing import CliRunner

from autoresume import cli
from autoresume.agents.decision import TailoringDecision
from autoresume.agents.loop import LoopLimitError, LoopTrace, TailorResult
from autoresume.agents.tailor import TailoringError
from autoresume.bank import load_bank
from autoresume.llm import FakeLLMClient, LLMClient
from autoresume.llm.client import LLMResult, ToolCall

runner = CliRunner()
FIXTURES = Path(__file__).parent / "fixtures"
BANK_DIR = FIXTURES / "bank"
RESPONSE = FIXTURES / "jds" / "backend-python.response.json"


def _decision(bank) -> TailoringDecision:
    _, archetypes = load_bank(BANK_DIR)
    return TailoringDecision.model_validate_json(
        RESPONSE.read_text(encoding="utf-8"),
        context={"bank": bank, "archetypes": archetypes},
    )


@pytest.fixture
def env(tmp_path, monkeypatch):
    data = tmp_path / "data"
    data.mkdir()
    for item in BANK_DIR.iterdir():
        (data / item.name).symlink_to(item)
    monkeypatch.setenv("AUTORESUME_DATA_DIR", str(data))
    jd = tmp_path / "jd.md"
    jd.write_text("We need a Python backend developer.", encoding="utf-8")
    fake = FakeLLMClient(["{}", "{}"])
    monkeypatch.setattr(cli, "_make_client", lambda: fake)
    return data, jd, fake


def _run(jd, *extra):
    return runner.invoke(
        cli.app,
        ["tailor", "--jd", str(jd), "--archetype", "developer", "--name", "acme", *extra],
    )


def _folder(data):
    return data / "applications" / f"{date.today().isoformat()}_acme"


def _lines(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def _single_call(monkeypatch, *, calls: int = 1):
    def fake_tailor(jd_text, bank, archetype, client, model):
        for _ in range(calls):
            client.complete([{"role": "user", "content": "PROMPT"}], model=model, step="tailor")
        return _decision(bank)

    monkeypatch.setattr(cli, "tailor", fake_tailor)


def _fake_loop(monkeypatch, *, calls: int, limit_error: bool = False):
    trace = LoopTrace(turns=calls)

    def fake_loop(jd_text, bank, archetype, client, model, limits, lang="en"):
        messages = [{"role": "system", "content": "SYS"}]
        for _ in range(calls):
            client.complete(messages, model=model, step="tailor_loop", tools=[])
        if limit_error:
            raise LoopLimitError("turn limit reached", trace)
        return TailorResult(_decision(bank), trace)

    monkeypatch.setattr(cli, "tailor_loop", fake_loop)


def test_transcript_flag_writes_one_line_per_single_call(env, monkeypatch):
    data, jd, fake = env
    _single_call(monkeypatch)
    fake.responses[:] = [LLMResult("REPLY", 3, 4, 0.01, 0.0)]
    result = _run(jd, "--single", "--transcript")
    assert result.exit_code == 0, result.output
    [entry] = _lines(_folder(data) / "transcript.jsonl")
    assert entry["step"] == "tailor"
    assert entry["messages"] == [{"role": "user", "content": "PROMPT"}]
    assert entry["reply"] == "REPLY"
    assert entry["tool_calls"] == []


def test_transcript_records_tool_calls_and_loop_messages(env, monkeypatch):
    data, jd, fake = env
    tool_call = ToolCall("c1", "check_drift", {"x": 1}, '{"x": 1}')
    fake.responses[:] = [LLMResult("", 0, 0, None, 0.0, tool_calls=[tool_call])]
    _fake_loop(monkeypatch, calls=1)
    result = _run(jd, "--loop", "--transcript")
    assert result.exit_code == 0, result.output
    [entry] = _lines(_folder(data) / "transcript.jsonl")
    assert entry["step"] == "tailor_loop"
    assert entry["messages"] == [{"role": "system", "content": "SYS"}]
    assert entry["tool_calls"][0]["name"] == "check_drift"
    assert entry["tool_calls"][0]["arguments"] == {"x": 1}


def test_no_transcript_file_without_flag(env, monkeypatch):
    data, jd, _ = env
    _single_call(monkeypatch)
    assert _run(jd, "--single").exit_code == 0
    assert not (_folder(data) / "transcript.jsonl").exists()


def test_transcript_path_is_inside_data_dir(env, monkeypatch):
    data, jd, _ = env
    _single_call(monkeypatch)
    assert _run(jd, "--single", "--transcript").exit_code == 0
    path = (_folder(data) / "transcript.jsonl").resolve()
    assert path.is_file()
    assert path.is_relative_to(data.resolve())


def test_loop_limit_keeps_transcript_next_to_trace(env, monkeypatch):
    data, jd, fake = env
    _fake_loop(monkeypatch, calls=2, limit_error=True)
    result = _run(jd, "--loop", "--transcript")
    assert result.exit_code != 0
    folder = _folder(data)
    assert (folder / "trace.json").is_file()
    assert len(_lines(folder / "transcript.jsonl")) == 2


def test_llm_call_log_is_unchanged_by_transcript(tmp_path, monkeypatch):
    """`llm.jsonl` keeps its fields with `--transcript`: the transcript only adds a file."""
    data = tmp_path / "data"
    data.mkdir()
    for item in BANK_DIR.iterdir():
        (data / item.name).symlink_to(item)
    jd = tmp_path / "jd.md"
    jd.write_text("We need a Python backend developer.", encoding="utf-8")
    monkeypatch.setenv("AUTORESUME_DATA_DIR", str(data))
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-key")

    body = {
        "id": "gen-1",
        "object": "chat.completion",
        "created": 0,
        "model": "test/model",
        "choices": [
            {"index": 0, "finish_reason": "stop", "message": {"role": "assistant", "content": "{}"}}
        ],
        "usage": {"prompt_tokens": 5, "completion_tokens": 2, "total_tokens": 7},
    }
    transport = httpx.MockTransport(lambda request: httpx.Response(200, json=body))
    real = LLMClient(
        http_client=httpx.Client(transport=transport), log_path=data / "logs" / "llm.jsonl"
    )
    monkeypatch.setattr(cli, "_make_client", lambda: real)
    _single_call(monkeypatch)

    assert _run(jd, "--single", "--transcript").exit_code == 0
    [line] = _lines(data / "logs" / "llm.jsonl")
    assert set(line) == {
        "provider",
        "model",
        "input_tokens",
        "output_tokens",
        "cost",
        "latency",
        "step",
        "cached_tokens",
        "cache_write_tokens",
    }
    assert line["step"] == "tailor"


def _failing_single_call(monkeypatch):
    def fake_tailor(jd_text, bank, archetype, client, model):
        client.complete([{"role": "user", "content": "PROMPT"}], model=model, step="tailor")
        raise TailoringError("bad decision")

    monkeypatch.setattr(cli, "tailor", fake_tailor)


def test_failed_single_call_keeps_folder_and_transcript_with_flag(env, monkeypatch):
    data, jd, _ = env
    _failing_single_call(monkeypatch)
    result = _run(jd, "--single", "--transcript")
    assert result.exit_code != 0
    assert "bad decision" in result.output
    folder = _folder(data)
    assert (folder / "job_description.md").is_file()
    assert len(_lines(folder / "transcript.jsonl")) == 1
    assert str(folder) in result.output


def test_failed_single_call_removes_folder_without_flag(env, monkeypatch):
    data, jd, _ = env
    _failing_single_call(monkeypatch)
    result = _run(jd, "--single")
    assert result.exit_code != 0
    assert not _folder(data).exists()


def test_real_loop_tool_result_reaches_next_transcript_line(env, monkeypatch):
    """The real `tailor_loop` on a fake client: turn 1 tool result is in the turn 2 line."""
    data, jd, fake = env
    bad_tool_call = ToolCall("c1", "check_drift", None, "{}")
    fake.responses[:] = [
        LLMResult("", 0, 0, None, 0.0, tool_calls=[bad_tool_call]),
        LLMResult("thinking", 0, 0, None, 0.0),
    ]
    result = _run(jd, "--loop", "--transcript", "--max-turns", "2")
    assert result.exit_code != 0  # the limit is reached before any submission
    lines = _lines(_folder(data) / "transcript.jsonl")
    assert len(lines) == 2
    tool_messages = [m for m in lines[1]["messages"] if m["role"] == "tool"]
    assert len(tool_messages) == 1
    assert tool_messages[0]["tool_call_id"] == "c1"
    assert "error" in json.loads(tool_messages[0]["content"])
