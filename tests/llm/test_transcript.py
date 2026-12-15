"""Tests for `Transcript`: one JSON line per model call, written as the calls happen."""

import json
from pathlib import Path

from autoresume.llm.client import LLMResult, ToolCall, Transcript


def _lines(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def test_record_writes_messages_reply_and_tool_calls(tmp_path: Path) -> None:
    path = tmp_path / "transcript.jsonl"
    messages = [
        {"role": "system", "content": "SYS"},
        {"role": "tool", "tool_call_id": "c1", "content": "RESULT-TEXT"},
    ]
    reply = LLMResult(
        "REPLY-TEXT",
        1,
        2,
        None,
        0.0,
        tool_calls=[
            ToolCall("c1", "check_drift", {"a": 1}, '{"a": 1}'),
            ToolCall("c2", "submit_decision", None, "{bad", parse_error="invalid JSON"),
        ],
    )
    Transcript(path).record(messages, model="m/x", step="tailor_loop", reply=reply)

    [entry] = _lines(path)
    assert entry["step"] == "tailor_loop"
    assert entry["model"] == "m/x"
    assert entry["messages"] == messages
    assert entry["reply"] == "REPLY-TEXT"
    assert entry["tool_calls"] == [
        {
            "id": "c1",
            "name": "check_drift",
            "arguments": {"a": 1},
            "raw_arguments": '{"a": 1}',
            "parse_error": None,
        },
        {
            "id": "c2",
            "name": "submit_decision",
            "arguments": None,
            "raw_arguments": "{bad",
            "parse_error": "invalid JSON",
        },
    ]


def test_each_record_appends_one_line(tmp_path: Path) -> None:
    path = tmp_path / "transcript.jsonl"
    transcript = Transcript(path)
    transcript.record([], model="m", step="tailor", reply=LLMResult("a", 0, 0, None, 0.0))
    assert len(_lines(path)) == 1  # written before any later call
    transcript.record([], model="m", step="tailor", reply=LLMResult("b", 0, 0, None, 0.0))
    assert [e["reply"] for e in _lines(path)] == ["a", "b"]


def test_non_ascii_text_is_written_unescaped(tmp_path: Path) -> None:
    path = tmp_path / "transcript.jsonl"
    Transcript(path).record(
        [{"role": "user", "content": "Développeur"}],
        model="m",
        step="tailor",
        reply=LLMResult("réponse", 0, 0, None, 0.0),
    )
    assert "Développeur" in path.read_text(encoding="utf-8")
