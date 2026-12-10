"""Spec for tool calls in the LLM client (P2.S1).

Goal: `LLMClient.complete` can send tool definitions and return the model's tool calls next to
its text, and `FakeLLMClient` can replay scripted tool calls, so the tailoring loop can be written
and tested without real calls.

Assumed interface (not in the task):
- `ToolCall` dataclass in `autoresume.llm.client` with `id`, `name`, `arguments` (parsed dict,
  None when unparsable), `raw_arguments` (str), `parse_error` (str | None, None when it parsed).
- `LLMResult.tool_calls` (sequence, empty by default) and `LLMResult.finish_reason`
  (str | None, defaults to None so existing constructions keep working).
- `FakeLLMClient.responses` may hold `str` or `LLMResult` items; requests record a `tools` key.
"""

import json
from pathlib import Path

import httpx2 as httpx
import pytest

from autoresume.llm import FakeLLMClient, LLMClient, LLMResult
from autoresume.llm.client import ToolCall

MESSAGES = [{"role": "user", "content": "SECRET-PROMPT-TEXT"}]
TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "add_item",
            "description": "Add an item",
            "parameters": {"type": "object", "properties": {"id": {"type": "string"}}},
        },
    }
]


def _call(call_id: str, name: str, arguments: str) -> dict:
    return {"id": call_id, "type": "function", "function": {"name": name, "arguments": arguments}}


def _client(
    tmp_path: Path, tool_calls: list[dict] | None, requests: list[dict], finish: str = "tool_calls"
) -> LLMClient:
    message: dict = {"role": "assistant", "content": "SECRET-REPLY-TEXT"}
    if tool_calls is not None:
        message["tool_calls"] = tool_calls
    body = {
        "id": "g",
        "object": "chat.completion",
        "created": 0,
        "model": "m",
        "choices": [{"index": 0, "finish_reason": finish, "message": message}],
        "usage": {"prompt_tokens": 1, "completion_tokens": 2, "total_tokens": 3},
    }

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(json.loads(request.content))
        return httpx.Response(200, json=body)

    return LLMClient(
        http_client=httpx.Client(transport=httpx.MockTransport(handler)),
        log_path=tmp_path / "llm.jsonl",
    )


@pytest.fixture(autouse=True)
def _env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-key")
    monkeypatch.delenv("AUTORESUME_DATA_DIR", raising=False)


def test_tools_are_sent_in_openai_format(tmp_path: Path) -> None:
    requests: list[dict] = []
    _client(tmp_path, None, requests, "stop").complete(MESSAGES, model="m", step="s", tools=TOOLS)
    assert requests[0]["tools"] == TOOLS


def test_no_tools_key_without_tools(tmp_path: Path) -> None:
    requests: list[dict] = []
    result = _client(tmp_path, None, requests, "stop").complete(MESSAGES, model="m", step="s")
    assert "tools" not in requests[0]
    assert result.text == "SECRET-REPLY-TEXT"
    assert list(result.tool_calls) == []


def test_tool_calls_are_returned_with_id_name_and_parsed_arguments(tmp_path: Path) -> None:
    calls = [
        _call("call_1", "add_item", '{"id": "exp-1"}'),
        _call("call_2", "add_item", '{"id": "exp-2"}'),
    ]
    result = _client(tmp_path, calls, []).complete(MESSAGES, model="m", step="s", tools=TOOLS)
    assert [(c.id, c.name, c.arguments) for c in result.tool_calls] == [
        ("call_1", "add_item", {"id": "exp-1"}),
        ("call_2", "add_item", {"id": "exp-2"}),
    ]
    assert all(c.parse_error is None for c in result.tool_calls)


def test_finish_reason_is_returned(tmp_path: Path) -> None:
    calls = [_call("c", "add_item", "{}")]
    result = _client(tmp_path, calls, []).complete(MESSAGES, model="m", step="s", tools=TOOLS)
    assert result.finish_reason == "tool_calls"
    stop = _client(tmp_path, None, [], "stop").complete(MESSAGES, model="m", step="s")
    assert stop.finish_reason == "stop"


def test_malformed_arguments_are_returned_with_raw_text_and_parse_error(tmp_path: Path) -> None:
    calls = [_call("c1", "add_item", '{"id": '), _call("c2", "add_item", '{"id": "ok"}')]
    result = _client(tmp_path, calls, []).complete(MESSAGES, model="m", step="s", tools=TOOLS)
    bad, good = result.tool_calls
    assert bad.id == "c1"
    assert bad.raw_arguments == '{"id": '
    assert bad.parse_error
    assert bad.arguments is None
    assert good.arguments == {"id": "ok"}


def test_log_line_records_tool_call_names_without_arguments(tmp_path: Path) -> None:
    calls = [_call("c1", "add_item", '{"id": "SECRET-ARG"}'), _call("c2", "finish", "{}")]
    _client(tmp_path, calls, []).complete(MESSAGES, model="m", step="s", tools=TOOLS)
    raw = (tmp_path / "llm.jsonl").read_text()
    (line,) = raw.splitlines()
    assert json.loads(line)["tool_calls"] == ["add_item", "finish"]
    assert "SECRET-ARG" not in raw
    assert "SECRET-REPLY-TEXT" not in raw


def test_fake_replays_text_reply_and_records_messages_and_tools() -> None:
    fake = FakeLLMClient(["hello"])
    result = fake.complete(MESSAGES, model="m", step="s", tools=TOOLS)
    assert result.text == "hello"
    assert list(result.tool_calls) == []
    assert fake.requests[0]["messages"] == MESSAGES
    assert fake.requests[0]["tools"] == TOOLS


def test_fake_replays_a_reply_with_two_tool_calls() -> None:
    calls = [
        ToolCall(id="a", name="add_item", arguments={"id": "x"}, raw_arguments='{"id": "x"}'),
        ToolCall(id="b", name="finish", arguments={}, raw_arguments="{}"),
    ]
    scripted = LLMResult(
        text="",
        input_tokens=0,
        output_tokens=0,
        cost_usd=None,
        latency_s=0.0,
        tool_calls=calls,
        finish_reason="tool_calls",
    )
    fake = FakeLLMClient([scripted, "done"])
    first = fake.complete(MESSAGES, model="m", step="s", tools=TOOLS)
    assert [c.name for c in first.tool_calls] == ["add_item", "finish"]
    assert first.tool_calls[0].arguments == {"id": "x"}
    assert first.finish_reason == "tool_calls"
    assert fake.complete(MESSAGES, model="m", step="s").text == "done"
    assert len(fake.requests) == 2


def test_fake_replays_malformed_arguments() -> None:
    bad = ToolCall(
        id="a", name="add_item", arguments=None, raw_arguments="{oops", parse_error="bad json"
    )
    scripted = LLMResult("", 0, 0, None, 0.0, tool_calls=[bad], finish_reason="tool_calls")
    (call,) = FakeLLMClient([scripted]).complete(MESSAGES, model="m", step="s").tool_calls
    assert call.arguments is None
    assert call.raw_arguments == "{oops"
    assert call.parse_error == "bad json"
