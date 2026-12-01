"""Tests for the add-experience interview step.

Contract: `next_turn(history, bank, client, model)` returns a `Question` while information is
missing, or a `Draft` validated against the bank schema. An invalid draft is retried with the
validation error in the conversation; it is never returned.
"""

import json
from pathlib import Path
from typing import Any

import pytest

from autoresume.agents.interview import (
    MAX_DRAFT_RETRIES,
    Draft,
    InterviewError,
    Question,
    next_turn,
)
from autoresume.bank import Bank, Bullet, Experience, Project, load_bank
from autoresume.llm import FakeLLMClient

FIXTURES = Path(__file__).parent.parent / "fixtures" / "bank"
HISTORY = [{"role": "user", "content": "I want to add my time at Globex."}]


def _bank() -> Bank:
    bank, _ = load_bank(FIXTURES)
    return bank


def _ask(text: str = "What did you do there?") -> str:
    return json.dumps({"action": "ask", "question": text})


def _bullet(**overrides: Any) -> dict[str, Any]:
    entry = {
        "id": "acme-docs",
        "tags": ["python"],
        "text": {"fr": "Rédigé la documentation.", "en": "Wrote the documentation."},
    }
    return entry | overrides


def _draft(kind: str, entry: dict[str, Any], parent_id: str | None = None) -> str:
    return json.dumps({"action": "draft", "kind": kind, "parent_id": parent_id, "entry": entry})


def _run(responses: list[str]) -> tuple[Question | Draft, FakeLLMClient]:
    client = FakeLLMClient(responses)
    return next_turn(HISTORY, _bank(), client, "fake-model"), client


@pytest.mark.xfail(strict=True)
def test_question_is_returned_while_information_is_missing() -> None:
    """An "ask" reply gives a Question carrying the model's text."""
    result, client = _run([_ask("What was your role?")])
    assert result == Question("What was your role?")
    assert len(client.requests) == 1


@pytest.mark.xfail(strict=True)
def test_valid_bullet_draft_is_returned() -> None:
    """A complete bullet draft gives a Draft with a Bullet and its parent id."""
    result, _ = _run([_draft("bullet", _bullet(), "acme-widgets")])
    assert isinstance(result, Draft)
    assert isinstance(result.entry, Bullet)
    assert result.entry.id == "acme-docs"
    assert result.parent_id == "acme-widgets"


@pytest.mark.xfail(strict=True)
def test_valid_experience_draft_is_returned() -> None:
    """A complete experience draft gives a Draft with an Experience and no parent."""
    entry = {
        "id": "globex",
        "org": "Globex",
        "role": {"fr": "Analyste", "en": "Analyst"},
        "start": "2024-01-01",
        "bullets": [_bullet(id="globex-report")],
    }
    result, _ = _run([_draft("experience", entry)])
    assert isinstance(result, Draft)
    assert isinstance(result.entry, Experience)
    assert result.parent_id is None


@pytest.mark.xfail(strict=True)
def test_valid_project_draft_is_returned() -> None:
    """A complete project draft gives a Draft with a Project."""
    entry = {"id": "side-game", "name": "Side Game", "bullets": [_bullet(id="side-game-1")]}
    result, _ = _run([_draft("project", entry)])
    assert isinstance(result, Draft)
    assert isinstance(result.entry, Project)


@pytest.mark.xfail(strict=True)
def test_invalid_draft_is_retried_with_the_validation_error() -> None:
    """A draft missing `tags` is not returned; the second request carries the error naming it."""
    broken = {k: v for k, v in _bullet().items() if k != "tags"}
    result, client = _run(
        [_draft("bullet", broken, "acme-widgets"), _draft("bullet", _bullet(), "acme-widgets")]
    )
    assert isinstance(result, Draft)
    assert len(client.requests) == 2
    assert "tags" in client.requests[1]["messages"][-1]["content"]


@pytest.mark.xfail(strict=True)
def test_draft_reusing_an_existing_id_is_rejected() -> None:
    """A bullet id already in the bank is rejected, and the retry message names the id."""
    result, client = _run(
        [
            _draft("bullet", _bullet(id="acme-script"), "acme-widgets"),
            _draft("bullet", _bullet(), "acme-widgets"),
        ]
    )
    assert isinstance(result, Draft)
    assert result.entry.id == "acme-docs"
    assert "acme-script" in client.requests[1]["messages"][-1]["content"]


@pytest.mark.xfail(strict=True)
def test_draft_missing_french_text_is_rejected() -> None:
    """A bullet with only an English text is rejected, and the retry message names `text.fr`."""
    english_only = _bullet(text={"en": "Wrote the documentation."})
    result, client = _run(
        [
            _draft("bullet", english_only, "acme-widgets"),
            _draft("bullet", _bullet(), "acme-widgets"),
        ]
    )
    assert isinstance(result, Draft)
    assert "text.fr" in client.requests[1]["messages"][-1]["content"]


@pytest.mark.xfail(strict=True)
def test_draft_missing_english_text_is_rejected() -> None:
    """A bullet with only a French text is rejected, and the retry message names `text.en`."""
    french_only = _bullet(text={"fr": "Rédigé la documentation."})
    result, client = _run(
        [
            _draft("bullet", french_only, "acme-widgets"),
            _draft("bullet", _bullet(), "acme-widgets"),
        ]
    )
    assert isinstance(result, Draft)
    assert "text.en" in client.requests[1]["messages"][-1]["content"]


@pytest.mark.xfail(strict=True)
def test_gives_up_after_the_retry_budget() -> None:
    """Invalid drafts on every attempt raise InterviewError after MAX_DRAFT_RETRIES retries."""
    bad = _draft("bullet", _bullet(id="acme-script"), "acme-widgets")
    client = FakeLLMClient([bad] * (MAX_DRAFT_RETRIES + 1))
    with pytest.raises(InterviewError):
        next_turn(HISTORY, _bank(), client, "fake-model")
    assert len(client.requests) == MAX_DRAFT_RETRIES + 1


@pytest.mark.xfail(strict=True)
def test_history_is_not_mutated() -> None:
    """next_turn leaves the caller's history untouched."""
    history = [dict(m) for m in HISTORY]
    next_turn(history, _bank(), FakeLLMClient([_ask()]), "fake-model")
    assert history == HISTORY
