"""Thin OpenRouter client over the `openai` SDK, with a JSONL call log."""

import json
import os
import time
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import openai

BASE_URL = "https://openrouter.ai/api/v1"
PROVIDER = "openrouter"


class LLMError(RuntimeError):
    """The provider answered with something unusable."""


@dataclass(frozen=True)
class ToolCall:
    """One tool call of a reply; `arguments` is None when `parse_error` is set."""

    id: str
    name: str
    arguments: dict[str, Any] | None
    raw_arguments: str
    parse_error: str | None = None


@dataclass(frozen=True)
class LLMResult:
    """Text of a completion with its usage (tokens are None when the response has no usage)."""

    text: str
    input_tokens: int | None
    output_tokens: int | None
    cost_usd: float | None
    latency_s: float
    tool_calls: Sequence[ToolCall] = ()
    finish_reason: str | None = None
    cached_tokens: int | None = None
    cache_write_tokens: int | None = None


def _parse_tool_call(call: Any) -> ToolCall:
    raw = call.function.arguments or ""
    arguments: dict[str, Any] | None = None
    error: str | None = None
    try:
        parsed = json.loads(raw)
        if isinstance(parsed, dict):
            arguments = parsed
        else:
            error = f"arguments are not a JSON object: {type(parsed).__name__}"
    except json.JSONDecodeError as exc:
        error = f"invalid JSON: {exc}"
    return ToolCall(
        id=call.id,
        name=call.function.name,
        arguments=arguments,
        raw_arguments=raw,
        parse_error=error,
    )


def _prompt_detail(usage: Any, name: str) -> int | None:
    """Read a prompt-token detail (e.g. `cached_tokens`) when the provider reports it."""
    details = getattr(usage, "prompt_tokens_details", None) if usage else None
    if details is None:
        return None
    value = getattr(details, name, None)
    # The openai SDK keeps fields it does not model (e.g. `cache_write_tokens`) as extra fields.
    if value is None:
        value = (getattr(details, "model_extra", None) or {}).get(name)
    return int(value) if value is not None else None


def _default_log_path() -> Path:
    data_dir = os.environ.get("AUTORESUME_DATA_DIR")
    if not data_dir:
        raise RuntimeError("AUTORESUME_DATA_DIR is not set: cannot locate the LLM call log")
    return Path(data_dir) / "logs" / "llm.jsonl"


class LLMClient:
    """Sends chat requests to OpenRouter and logs every call (without any text)."""

    def __init__(
        self,
        *,
        http_client: Any = None,
        log_path: Path | None = None,
    ) -> None:
        api_key = os.environ.get("OPENROUTER_API_KEY")
        if not api_key:
            raise RuntimeError("OPENROUTER_API_KEY is not set")
        self._log_path = log_path if log_path is not None else _default_log_path()
        self._client = openai.OpenAI(api_key=api_key, base_url=BASE_URL, http_client=http_client)

    def complete(
        self,
        messages: Sequence[dict[str, Any]],
        *,
        model: str,
        step: str,
        json_schema: dict[str, Any] | None = None,
        tools: Sequence[dict[str, Any]] | None = None,
    ) -> LLMResult:
        """Send one chat request; append one line to the call log."""
        kwargs: dict[str, Any] = {}
        if tools:
            kwargs["tools"] = list(tools)
        if json_schema is not None:
            kwargs["response_format"] = {
                "type": "json_schema",
                "json_schema": {"name": step, "strict": True, "schema": json_schema},
            }
        start = time.perf_counter()
        try:
            response = self._client.chat.completions.create(
                model=model,
                messages=list(messages),  # type: ignore[arg-type]
                **kwargs,
            )
            if not response.choices:
                raise LLMError(f"response from {model} has no choices")
        except Exception as exc:
            self._write(
                {
                    "provider": PROVIDER,
                    "model": model,
                    "step": step,
                    "latency": time.perf_counter() - start,
                    "error": type(exc).__name__,
                }
            )
            raise
        latency = time.perf_counter() - start
        usage = response.usage
        cost = (usage.model_extra or {}).get("cost") if usage else None
        choice = response.choices[0]
        tool_calls = [
            _parse_tool_call(c)
            for c in (choice.message.tool_calls or [])
            if getattr(c, "function", None) is not None
        ]
        result = LLMResult(
            text=choice.message.content or "",
            input_tokens=usage.prompt_tokens if usage else None,
            output_tokens=usage.completion_tokens if usage else None,
            cost_usd=float(cost) if cost is not None else None,
            latency_s=latency,
            tool_calls=tool_calls,
            finish_reason=choice.finish_reason,
            cached_tokens=_prompt_detail(usage, "cached_tokens"),
            cache_write_tokens=_prompt_detail(usage, "cache_write_tokens"),
        )
        entry: dict[str, Any] = {
            "provider": PROVIDER,
            "model": model,
            "input_tokens": result.input_tokens,
            "output_tokens": result.output_tokens,
            "cost": result.cost_usd,
            "latency": result.latency_s,
            "step": step,
            "cached_tokens": result.cached_tokens,
            "cache_write_tokens": result.cache_write_tokens,
        }
        if tool_calls:
            entry["tool_calls"] = [c.name for c in tool_calls]
        self._write(entry)
        return result

    def _write(self, entry: dict[str, Any]) -> None:
        self._log_path.parent.mkdir(parents=True, exist_ok=True)
        with self._log_path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(entry) + "\n")


class Transcript:
    """Appends one JSON line per model call: the messages sent, the reply and its tool calls.

    Each line is written as soon as its call returns, so a run stopped later keeps its lines.
    """

    def __init__(self, path: Path) -> None:
        self._path = path

    def record(
        self, messages: Sequence[dict[str, Any]], *, model: str, step: str, reply: LLMResult
    ) -> None:
        """Append the exchange of one call to the transcript file."""
        entry: dict[str, Any] = {
            "step": step,
            "model": model,
            "messages": list(messages),
            "reply": reply.text,
            "tool_calls": [
                {
                    "id": call.id,
                    "name": call.name,
                    "arguments": call.arguments,
                    "raw_arguments": call.raw_arguments,
                    "parse_error": call.parse_error,
                }
                for call in reply.tool_calls
            ],
        }
        with self._path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")


@dataclass
class FakeLLMClient:
    """Returns queued responses in order and records the requests."""

    responses: list[str | LLMResult]
    requests: list[dict[str, Any]] = field(default_factory=list)

    def complete(
        self,
        messages: Sequence[dict[str, Any]],
        *,
        model: str,
        step: str,
        json_schema: dict[str, Any] | None = None,
        tools: Sequence[dict[str, Any]] | None = None,
    ) -> LLMResult:
        """Record the request and return the next queued reply (text or full result)."""
        self.requests.append(
            {
                "messages": list(messages),
                "model": model,
                "step": step,
                "json_schema": json_schema,
                "tools": list(tools) if tools is not None else None,
            }
        )
        if not self.responses:
            raise RuntimeError("FakeLLMClient has no queued response left")
        reply = self.responses.pop(0)
        if isinstance(reply, LLMResult):
            return reply
        return LLMResult(reply, 0, 0, None, 0.0)
