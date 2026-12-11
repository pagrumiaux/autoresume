"""Tests for prompt caching of the interview requests (P2.S9, written by you in P2.S10).

Goal: `next_question` and `draft` mark the bank as a cache breakpoint, so the rounds of one
interview pay the cached rate for the bank instead of its full price.

The tests read the request recorded by `FakeLLMClient`, not your code. A breakpoint is a content
block of a message that carries a `cache_control` key (OpenRouter's format, see
docs/learning/P2.S10.md). The first breakpoint of a request is the one under test: the "prefix" is
every content block up to and including it. How the messages are laid out is up to you.
"""

import json
from pathlib import Path
from typing import Any

import pytest

from autoresume.agents.interview import MAX_DRAFT_RETRIES, InterviewError, draft, next_question
from autoresume.bank import Bank, load_bank
from autoresume.llm import FakeLLMClient

BANK_DIR = Path(__file__).parent.parent / "fixtures" / "bank"
SUMMARY = "SUMMARY-MARKER: I spent a year at Globex building a small data pipeline."
ANSWER = "ANSWER-MARKER: about five people, mostly batch jobs."
XFAIL = pytest.mark.xfail(strict=True, reason="TODO(PA): prompt caching is written in P2.S10")
QUESTION = json.dumps({"kind": "question", "text": "What was the team size?"})


def _bank() -> Bank:
    return load_bank(BANK_DIR)[0]


def prefix(request: dict[str, Any]) -> list[tuple[str, str]] | None:
    """The (role, text) of every content block up to the first `cache_control`, or None."""
    blocks: list[tuple[str, str]] = []
    for message in request["messages"]:
        content = message["content"]
        if isinstance(content, str):
            blocks.append((message["role"], content))
            continue
        for block in content:
            blocks.append((message["role"], block.get("text", "")))
            if "cache_control" in block:
                return blocks
    return None


def prefix_text(request: dict[str, Any]) -> str:
    """The prefix as one string; fails the test when the request has no breakpoint."""
    found = prefix(request)
    assert found is not None, "no content block carries a cache_control breakpoint"
    return "\n".join(text for _, text in found)


def assert_after_the_bank_only(request: dict[str, Any], bank: Bank, *variable: str) -> None:
    """The prefix holds every bank bullet id and none of the `variable` texts."""
    text = prefix_text(request)
    for bullet in bank.bullets():
        assert bullet.id in text, f"bullet {bullet.id!r} is after the breakpoint"
    for part in variable:
        assert part not in text, f"{part[:20]!r} is before the breakpoint"


def _history(rounds: int) -> list[dict[str, Any]]:
    history: list[dict[str, Any]] = [{"role": "user", "content": SUMMARY}]
    for i in range(rounds):
        history.append({"role": "assistant", "content": f"QUESTION-MARKER-{i}?"})
        history.append({"role": "user", "content": ANSWER})
    return history


def _failed_draft(client: FakeLLMClient, bank: Bank) -> None:
    """Run `draft` on replies that never validate, so it sends all its retries."""
    with pytest.raises(InterviewError):
        draft(_history(2), bank, client, "m")


@XFAIL
def test_next_question_puts_a_breakpoint_after_the_bank_and_before_the_history() -> None:
    """The first breakpoint follows the whole bank and precedes the summary and the answers."""
    bank = _bank()
    client = FakeLLMClient([QUESTION])
    next_question(_history(1), bank, client, "m")
    assert_after_the_bank_only(client.requests[0], bank, SUMMARY, ANSWER, "QUESTION-MARKER-0")


@XFAIL
def test_next_question_prefix_is_identical_from_one_round_to_the_next() -> None:
    """Two rounds with different histories send the same prefix, so round 2 can read the cache."""
    client = FakeLLMClient([QUESTION, QUESTION])
    next_question(_history(1), _bank(), client, "m")
    next_question(_history(2), _bank(), client, "m")
    first, second = (prefix(r) for r in client.requests)
    assert first is not None
    assert first == second


@XFAIL
def test_next_question_for_a_project_has_the_breakpoint_after_the_bank_too() -> None:
    """A project interview (`kind="project"`) also puts the bank before its breakpoint."""
    bank = _bank()
    client = FakeLLMClient([QUESTION])
    next_question(_history(1), bank, client, "m", kind="project")
    assert_after_the_bank_only(client.requests[0], bank, SUMMARY, ANSWER)


@XFAIL
def test_draft_puts_a_breakpoint_after_the_bank_and_before_the_history() -> None:
    """The draft request's first breakpoint follows the bank and precedes the interview."""
    bank = _bank()
    client = FakeLLMClient(["not json"] * (MAX_DRAFT_RETRIES + 1))
    _failed_draft(client, bank)
    assert_after_the_bank_only(client.requests[0], bank, SUMMARY, ANSWER, "QUESTION-MARKER-0")


@XFAIL
def test_draft_retries_keep_the_same_prefix() -> None:
    """The retry requests, which append the bad reply and the error, keep the first prefix."""
    client = FakeLLMClient(["not json"] * (MAX_DRAFT_RETRIES + 1))
    _failed_draft(client, _bank())
    prefixes = [prefix(r) for r in client.requests]
    assert len(prefixes) == MAX_DRAFT_RETRIES + 1
    assert prefixes[0] is not None
    assert all(p == prefixes[0] for p in prefixes)
