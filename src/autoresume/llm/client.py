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


@dataclass(frozen=True)
class LLMResult:
    """Text of a completion with its usage."""

    text: str
    input_tokens: int
    output_tokens: int
    cost_usd: float | None
    latency_s: float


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
    ) -> LLMResult:
        """Send one chat request; append one line to the call log."""
        kwargs: dict[str, Any] = {}
        if json_schema is not None:
            kwargs["response_format"] = {
                "type": "json_schema",
                "json_schema": {"name": step, "strict": True, "schema": json_schema},
            }
        start = time.perf_counter()
        response = self._client.chat.completions.create(
            model=model,
            messages=list(messages),  # type: ignore[arg-type]
            **kwargs,
        )
        latency = time.perf_counter() - start
        usage = response.usage
        extra = (usage.model_extra or {}) if usage else {}
        cost = extra.get("cost")
        result = LLMResult(
            text=response.choices[0].message.content or "",
            input_tokens=usage.prompt_tokens if usage else 0,
            output_tokens=usage.completion_tokens if usage else 0,
            cost_usd=float(cost) if cost is not None else None,
            latency_s=latency,
        )
        self._log(model, step, result)
        return result

    def _log(self, model: str, step: str, result: LLMResult) -> None:
        entry = {
            "provider": PROVIDER,
            "model": model,
            "input_tokens": result.input_tokens,
            "output_tokens": result.output_tokens,
            "cost": result.cost_usd,
            "latency": result.latency_s,
            "step": step,
        }
        self._log_path.parent.mkdir(parents=True, exist_ok=True)
        with self._log_path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(entry) + "\n")


@dataclass
class FakeLLMClient:
    """Returns queued responses in order and records the requests."""

    responses: list[str]
    requests: list[dict[str, Any]] = field(default_factory=list)

    def complete(
        self,
        messages: Sequence[dict[str, Any]],
        *,
        model: str,
        step: str,
        json_schema: dict[str, Any] | None = None,
    ) -> LLMResult:
        """Record the request and return the next queued text."""
        self.requests.append(
            {"messages": list(messages), "model": model, "step": step, "json_schema": json_schema}
        )
        if not self.responses:
            raise RuntimeError("FakeLLMClient has no queued response left")
        return LLMResult(self.responses.pop(0), 0, 0, None, 0.0)
