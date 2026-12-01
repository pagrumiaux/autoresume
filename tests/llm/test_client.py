"""Spec for the OpenRouter client and call log (P1.S2).

Goal: A thin client over the `openai` SDK pointed at OpenRouter, which sends a chat request,
returns the text with its usage, and logs every call as one JSONL line, so later tasks call one
interface and every call is costed.

Assumed interface (not in the task): `LLMClient(http_client=httpx.Client, log_path=Path | None)`;
result attributes `text`, `input_tokens`, `output_tokens`, `cost_usd`, `latency_s`.
"""

import json
from pathlib import Path

import httpx2 as httpx
import pytest

from autoresume.llm import FakeLLMClient, LLMClient
from autoresume.llm.client import LLMError

MESSAGES = [{"role": "user", "content": "SECRET-PROMPT-TEXT"}]
REPLY = "SECRET-REPLY-TEXT"


def _transport(requests: list[dict], usage: dict | None = None) -> httpx.MockTransport:
    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(json.loads(request.content))
        body = {
            "id": "gen-1",
            "object": "chat.completion",
            "created": 0,
            "model": "test/model",
            "choices": [
                {
                    "index": 0,
                    "finish_reason": "stop",
                    "message": {"role": "assistant", "content": REPLY},
                }
            ],
            "usage": usage
            if usage is not None
            else {"prompt_tokens": 12, "completion_tokens": 7, "total_tokens": 19, "cost": 0.0042},
        }
        return httpx.Response(200, json=body)

    return httpx.MockTransport(handler)


@pytest.fixture(autouse=True)
def _env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-key")
    monkeypatch.delenv("AUTORESUME_DATA_DIR", raising=False)


def _client(tmp_path: Path, requests: list[dict], usage: dict | None = None) -> LLMClient:
    return LLMClient(
        http_client=httpx.Client(transport=_transport(requests, usage)),
        log_path=tmp_path / "llm.jsonl",
    )


def _walk(value: object) -> list[object]:
    found = [value]
    if isinstance(value, dict):
        for v in value.values():
            found += _walk(v)
    return found


def test_complete_returns_text_tokens_cost_and_latency(tmp_path: Path) -> None:
    result = _client(tmp_path, []).complete(MESSAGES, model="test/model", step="select")
    assert result.text == REPLY
    assert result.input_tokens == 12
    assert result.output_tokens == 7
    assert result.cost_usd == pytest.approx(0.0042)
    assert result.latency_s >= 0


def test_cost_is_none_when_response_has_none(tmp_path: Path) -> None:
    usage = {"prompt_tokens": 1, "completion_tokens": 2, "total_tokens": 3}
    result = _client(tmp_path, [], usage).complete(MESSAGES, model="m", step="s")
    assert result.cost_usd is None


def test_json_schema_is_sent_as_response_format(tmp_path: Path) -> None:
    requests: list[dict] = []
    schema = {"type": "object", "properties": {"ids": {"type": "array"}}, "required": ["ids"]}
    _client(tmp_path, requests).complete(MESSAGES, model="m", step="s", json_schema=schema)
    assert "response_format" in requests[0]
    assert schema in _walk(requests[0]["response_format"])


def test_no_response_format_without_json_schema(tmp_path: Path) -> None:
    requests: list[dict] = []
    _client(tmp_path, requests).complete(MESSAGES, model="m", step="s")
    assert "response_format" not in requests[0]


def test_each_call_appends_one_jsonl_line_without_text(tmp_path: Path) -> None:
    client = _client(tmp_path, [])
    client.complete(MESSAGES, model="test/model", step="select")
    client.complete(MESSAGES, model="test/model", step="order")
    raw = (tmp_path / "llm.jsonl").read_text()
    lines = raw.splitlines()
    assert len(lines) == 2
    entry = json.loads(lines[0])
    assert entry["provider"] == "openrouter"
    assert entry["model"] == "test/model"
    assert entry["input_tokens"] == 12
    assert entry["output_tokens"] == 7
    assert entry["cost"] == pytest.approx(0.0042)
    assert entry["latency"] >= 0
    assert entry["step"] == "select"
    assert json.loads(lines[1])["step"] == "order"
    assert "SECRET-PROMPT-TEXT" not in raw
    assert REPLY not in raw


def test_log_defaults_to_data_dir_logs_llm_jsonl(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("AUTORESUME_DATA_DIR", str(tmp_path))
    client = LLMClient(http_client=httpx.Client(transport=_transport([])))
    client.complete(MESSAGES, model="m", step="s")
    assert len((tmp_path / "logs" / "llm.jsonl").read_text().splitlines()) == 1


def test_unset_data_dir_without_log_path_errors_naming_variable() -> None:
    with pytest.raises(Exception, match="AUTORESUME_DATA_DIR"):
        client = LLMClient(http_client=httpx.Client(transport=_transport([])))
        client.complete(MESSAGES, model="m", step="s")


def test_missing_api_key_errors_naming_variable(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("OPENROUTER_API_KEY")
    with pytest.raises(Exception, match="OPENROUTER_API_KEY"):
        client = LLMClient(
            http_client=httpx.Client(transport=_transport([])), log_path=tmp_path / "l.jsonl"
        )
        client.complete(MESSAGES, model="m", step="s")


def test_fake_client_returns_queued_responses_and_records_requests() -> None:
    fake = FakeLLMClient(["first", "second"])
    a = fake.complete(MESSAGES, model="m1", step="a")
    b = fake.complete(MESSAGES, model="m2", step="b", json_schema={"type": "object"})
    assert (a.text, b.text) == ("first", "second")
    assert len(fake.requests) == 2
    assert fake.requests[1]["model"] == "m2"
    assert fake.requests[1]["step"] == "b"
    assert fake.requests[1]["json_schema"] == {"type": "object"}


def _static_transport(body: dict, status: int = 200) -> httpx.MockTransport:
    return httpx.MockTransport(lambda request: httpx.Response(status, json=body))


def _lines(tmp_path: Path) -> list[dict]:
    return [json.loads(x) for x in (tmp_path / "llm.jsonl").read_text().splitlines()]


def test_failed_call_is_logged_with_error_marker_and_reraised(tmp_path: Path) -> None:
    client = LLMClient(
        http_client=httpx.Client(transport=_static_transport({"error": "boom"}, 400)),
        log_path=tmp_path / "llm.jsonl",
    )
    with pytest.raises(Exception):  # noqa: B017
        client.complete(MESSAGES, model="m", step="select")
    (entry,) = _lines(tmp_path)
    assert (entry["provider"], entry["model"], entry["step"]) == ("openrouter", "m", "select")
    assert entry["latency"] >= 0
    assert entry["error"]
    assert "SECRET-PROMPT-TEXT" not in (tmp_path / "llm.jsonl").read_text()


def test_response_without_choices_raises_clear_error(tmp_path: Path) -> None:
    body = {"id": "g", "object": "chat.completion", "created": 0, "model": "m", "choices": []}
    client = LLMClient(
        http_client=httpx.Client(transport=_static_transport(body)),
        log_path=tmp_path / "llm.jsonl",
    )
    with pytest.raises(LLMError, match="no choices"):
        client.complete(MESSAGES, model="m", step="s")
    assert _lines(tmp_path)[0]["error"] == "LLMError"


def test_response_without_usage_gives_none_tokens(tmp_path: Path) -> None:
    message = {"role": "assistant", "content": "x"}
    body = {
        "id": "g",
        "object": "chat.completion",
        "created": 0,
        "model": "m",
        "choices": [{"index": 0, "finish_reason": "stop", "message": message}],
    }
    client = LLMClient(
        http_client=httpx.Client(transport=_static_transport(body)),
        log_path=tmp_path / "llm.jsonl",
    )
    result = client.complete(MESSAGES, model="m", step="s")
    assert (result.input_tokens, result.output_tokens, result.cost_usd) == (None, None, None)
    entry = _lines(tmp_path)[0]
    assert entry["input_tokens"] is None
    assert entry["output_tokens"] is None
    assert entry["cost"] is None
