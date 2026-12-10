"""Spec for cached tokens in the call log (P2.S8).

Goal: The call log records cached and cache-write prompt tokens when the provider's usage reports
them (null otherwise), and messages carrying `cache_control` blocks reach the API unchanged, so
prompt caching can be added and measured.
"""

import json
from pathlib import Path
from typing import Any

import httpx2 as httpx
import pytest

from autoresume.llm import LLMClient

CACHED_MESSAGES: list[dict[str, Any]] = [
    {
        "role": "system",
        "content": [
            {
                "type": "text",
                "text": "SECRET-PROMPT-TEXT",
                "cache_control": {"type": "ephemeral"},
            }
        ],
    },
    {"role": "user", "content": "question"},
]


def _client(tmp_path: Path, usage: dict | None, requests: list[dict]) -> LLMClient:
    body: dict[str, Any] = {
        "id": "g",
        "object": "chat.completion",
        "created": 0,
        "model": "m",
        "choices": [
            {
                "index": 0,
                "finish_reason": "stop",
                "message": {"role": "assistant", "content": "ok"},
            }
        ],
    }
    if usage is not None:
        body["usage"] = usage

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


def _usage(**details: int) -> dict:
    usage: dict[str, Any] = {"prompt_tokens": 100, "completion_tokens": 5, "total_tokens": 105}
    if details:
        usage["prompt_tokens_details"] = details
    return usage


def test_cached_and_cache_write_tokens_are_returned_and_logged(tmp_path: Path) -> None:
    usage = _usage(cached_tokens=80, cache_write_tokens=20)
    result = _client(tmp_path, usage, []).complete(CACHED_MESSAGES, model="m", step="s")
    assert (result.cached_tokens, result.cache_write_tokens) == (80, 20)
    entry = json.loads((tmp_path / "llm.jsonl").read_text())
    assert (entry["cached_tokens"], entry["cache_write_tokens"]) == (80, 20)


def test_cached_tokens_only_leaves_cache_write_null(tmp_path: Path) -> None:
    usage = _usage(cached_tokens=0)
    result = _client(tmp_path, usage, []).complete(CACHED_MESSAGES, model="m", step="s")
    assert (result.cached_tokens, result.cache_write_tokens) == (0, None)


def test_cache_fields_are_null_without_prompt_token_details(tmp_path: Path) -> None:
    result = _client(tmp_path, _usage(), []).complete(CACHED_MESSAGES, model="m", step="s")
    assert (result.cached_tokens, result.cache_write_tokens) == (None, None)
    entry = json.loads((tmp_path / "llm.jsonl").read_text())
    assert entry["cached_tokens"] is None
    assert entry["cache_write_tokens"] is None


def test_cache_fields_are_null_without_usage(tmp_path: Path) -> None:
    result = _client(tmp_path, None, []).complete(CACHED_MESSAGES, model="m", step="s")
    assert (result.cached_tokens, result.cache_write_tokens) == (None, None)
    entry = json.loads((tmp_path / "llm.jsonl").read_text())
    assert entry["cached_tokens"] is None
    assert entry["cache_write_tokens"] is None


def test_cache_control_blocks_reach_the_api_unchanged(tmp_path: Path) -> None:
    requests: list[dict] = []
    _client(tmp_path, None, requests).complete(CACHED_MESSAGES, model="m", step="s")
    assert requests[0]["messages"] == CACHED_MESSAGES


def test_cache_control_blocks_are_not_logged(tmp_path: Path) -> None:
    _client(tmp_path, _usage(cached_tokens=1), []).complete(CACHED_MESSAGES, model="m", step="s")
    assert "SECRET-PROMPT-TEXT" not in (tmp_path / "llm.jsonl").read_text()
