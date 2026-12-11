"""Tests for prompt caching of the tailoring loop requests (P2.S9, written by you in P2.S10).

Goal: every request of `tailor_loop` marks the bank as a cache breakpoint, so the turns of one run
pay the cached rate for the bank instead of its full price.

The tests read the requests recorded by `FakeLLMClient`, not your code. A breakpoint is a content
block of a message that carries a `cache_control` key (OpenRouter's format, see
docs/learning/P2.S10.md). The first breakpoint of a request is the one under test: the "prefix" is
every content block up to and including it. How the messages are laid out is up to you. The
loop is scripted like in `test_loop.py`; until `tailor_loop` exists the tests fail with
`NotImplementedError`, which is what the xfail marker expects.

Assumption: the loop lists the whole bank in its prompt, as the P2.S6 stub suggests. If you build
a search-only loop, there is no bank prefix: drop the "all bank ids" test and cache the stable
system prompt and the tools instead. `test_the_tool_list_is_the_same_on_every_request` may pass
as soon as your loop exists; being strict, it then fails as XPASS, so remove its marker.
"""

import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from autoresume.agents.loop import LoopLimits, tailor_loop
from autoresume.bank import Bank, load_bank
from autoresume.llm.client import FakeLLMClient, LLMResult, ToolCall

FIXTURES = Path(__file__).parent.parent / "fixtures"
XFAIL = pytest.mark.xfail(strict=True, reason="TODO(PA): prompt caching is written in P2.S10")
JD = "JD-MARKER: we hire a data engineer to build batch pipelines."
DECISION = {"id": "d", "extends": "developer"}
GOOD = {"pages": 1, "body_size": 10.5, "blank_main": 0.02, "blank_side": 0.03}


@pytest.fixture(autouse=True)
def render(monkeypatch):
    """Replace the Typst render of the tools by a report that fits."""
    monkeypatch.setattr(
        "autoresume.agents.tools.render_decision_report",
        lambda *args, **kwargs: SimpleNamespace(**GOOD),
    )


def prefix(request: dict[str, Any]) -> list[tuple[str, str]] | None:
    """The (role, text) of every content block up to the first `cache_control`, or None."""
    blocks: list[tuple[str, str]] = []
    for message in request["messages"]:
        content = message["content"]
        if isinstance(content, str):
            blocks.append((message["role"], content))
            continue
        for block in content or []:
            blocks.append((message["role"], block.get("text", "")))
            if "cache_control" in block:
                return blocks
    return None


def prefix_text(request: dict[str, Any]) -> str:
    """The prefix as one string; fails the test when the request has no breakpoint."""
    found = prefix(request)
    assert found is not None, "no content block carries a cache_control breakpoint"
    return "\n".join(text for _, text in found)


def run_two_turns() -> tuple[Bank, FakeLLMClient]:
    """Run a loop of two turns (a search, then an accepted submit) and return the client."""
    bank, archetypes = load_bank(FIXTURES / "render" / "bank")
    search = ToolCall("c1", "search_bank", {"query": "python"}, '{"query": "python"}')
    raw = json.dumps({"decision": DECISION})
    submit = ToolCall("c2", "submit_decision", {"decision": DECISION}, raw)
    client = FakeLLMClient(
        [
            LLMResult("", 10, 5, 0.01, 0.1, tool_calls=(search,), finish_reason="tool_calls"),
            LLMResult("", 10, 5, 0.01, 0.1, tool_calls=(submit,), finish_reason="tool_calls"),
        ]
    )
    tailor_loop(JD, bank, archetypes["developer"], client, "m", LoopLimits())
    return bank, client


@XFAIL
def test_the_first_request_has_a_breakpoint_after_the_bank_and_before_the_jd() -> None:
    """The first breakpoint follows every bank bullet id and precedes the job description."""
    bank, client = run_two_turns()
    text = prefix_text(client.requests[0])
    for bullet in bank.bullets():
        assert bullet.id in text, f"bullet {bullet.id!r} is after the breakpoint"
    assert JD not in text


@XFAIL
def test_every_request_has_the_same_prefix() -> None:
    """Turn 2 sends the prefix of turn 1 unchanged, so it can read the cache turn 1 wrote."""
    _, client = run_two_turns()
    prefixes = [prefix(r) for r in client.requests]
    assert len(prefixes) == 2
    assert prefixes[0] is not None
    assert prefixes[0] == prefixes[1]


@XFAIL
def test_the_prefix_holds_no_model_reply_and_no_tool_result() -> None:
    """On turn 2 nothing before the breakpoint is a tool message or an assistant message."""
    _, client = run_two_turns()
    found = prefix(client.requests[1])
    assert found is not None
    assert {role for role, _ in found}.isdisjoint({"assistant", "tool"})


@XFAIL
def test_the_tool_list_is_the_same_on_every_request() -> None:
    """The tools are part of the cached prefix, so every request sends the same list."""
    _, client = run_two_turns()
    tools = [r["tools"] for r in client.requests]
    assert tools[0]
    assert tools[0] == tools[1]
