"""Tests for the add-experience interview.

Contract: `next_question(history, bank, client, model)` returns a `Question` or a `ReadyToDraft`;
`draft(history, bank, client, model)` returns a validated `Draft` (a new experience or project, or
new bullets for the existing `parent_id`, plus `new_skills`), retries invalid replies with the
error sent back, and raises `InterviewError` after `MAX_DRAFT_RETRIES` failed retries.
"""

import json
from pathlib import Path
from typing import Any, Literal

import pytest

from autoresume.agents.interview import (
    MAX_DRAFT_RETRIES,
    MAX_ROUNDS,
    Draft,
    InterviewError,
    Question,
    ReadyToDraft,
    draft,
    next_question,
)
from autoresume.bank import Bank, load_bank
from autoresume.llm import FakeLLMClient

BANK_DIR = Path(__file__).parent.parent / "fixtures" / "bank"
SUMMARY = "I spent a year at Globex building a small data pipeline."
HISTORY: list[dict[str, Any]] = [{"role": "user", "content": SUMMARY}]


def _bank() -> Bank:
    return load_bank(BANK_DIR)[0]


def _bullet(id_: str = "globex-pipeline", tags: list[str] | None = None) -> dict[str, Any]:
    return {
        "id": id_,
        "tags": ["python"] if tags is None else tags,
        "text": {"fr": "Construit un pipeline.", "en": "Built a pipeline."},
    }


def _experience(bullets: list[dict[str, Any]] | None = None, id_: str = "globex") -> dict[str, Any]:
    return {
        "id": id_,
        "org": "Globex",
        "role": {"fr": "Développeur", "en": "Developer"},
        "start": "2024-01-01",
        "end": "2024-12-01",
        "bullets": [_bullet()] if bullets is None else bullets,
    }


def _reply(
    entry: Any = None, parent_id: str | None = None, new_skills: list[Any] | None = None
) -> str:
    return json.dumps(
        {
            "entry": _experience() if entry is None else entry,
            "parent_id": parent_id,
            "new_skills": new_skills or [],
        }
    )


def _skill(id_: str = "sql", category: str = "languages") -> dict[str, Any]:
    return {"id": id_, "label": {"fr": "SQL", "en": "SQL"}, "category": category}


def _request_text(request: dict[str, Any]) -> str:
    return " ".join(str(m["content"]) for m in request["messages"])


def _draft(*replies: str, history: list[dict[str, Any]] | None = None) -> tuple[Draft, Any]:
    client = FakeLLMClient(list(replies))
    return draft(history or HISTORY, _bank(), client, "fake-model"), client


# --- next_question ---


def test_next_question_returns_a_question() -> None:
    """A model reply of kind `question` comes back as a `Question`, in one call."""
    client = FakeLLMClient([json.dumps({"kind": "question", "text": "What was the team size?"})])
    result = next_question(HISTORY, _bank(), client, "fake-model")
    assert result == Question("What was the team size?")
    assert len(client.requests) == 1
    assert client.requests[0]["step"] == "interview_question"
    assert SUMMARY in _request_text(client.requests[0])


def test_next_question_returns_ready_to_draft_when_model_has_enough() -> None:
    """A model reply of kind `ready` comes back as a `ReadyToDraft` carrying the reason."""
    client = FakeLLMClient([json.dumps({"kind": "ready", "reason": "I know enough."})])
    result = next_question(HISTORY, _bank(), client, "fake-model")
    assert result == ReadyToDraft("I know enough.")


def test_next_question_rejects_a_ready_reply_without_reason() -> None:
    """A `ready` reply with no `reason` raises `InterviewError`."""
    client = FakeLLMClient([json.dumps({"kind": "ready"})])
    with pytest.raises(InterviewError):
        next_question(HISTORY, _bank(), client, "fake-model")


def test_next_question_stops_at_the_round_cap_without_calling_the_model() -> None:
    """With MAX_ROUNDS rounds already asked, return `ReadyToDraft` and never call the client."""

    class _NoCallClient:
        def complete(self, *args: Any, **kwargs: Any) -> Any:
            raise AssertionError("the model must not be called past the cap")

    history = list(HISTORY)
    for i in range(MAX_ROUNDS):
        history += [
            {"role": "assistant", "content": f"Q{i}?"},
            {"role": "user", "content": f"A{i}"},
        ]
    result = next_question(history, _bank(), _NoCallClient(), "fake-model")
    assert isinstance(result, ReadyToDraft)
    assert "cap" in result.reason


@pytest.mark.parametrize("kind", ["experience", "project"])
def test_next_question_prompt_states_the_entry_type(kind: Literal["experience", "project"]) -> None:
    """`kind` reaches the prompt, with the no-dates rule and the no-re-asking rule."""
    client = FakeLLMClient([json.dumps({"kind": "question", "text": "Q?"})])
    next_question(HISTORY, _bank(), client, "fake-model", kind=kind)
    text = " ".join(_request_text(client.requests[0]).split())
    assert f"The entry type is: {kind}" in text
    assert "never ask dates" in text
    assert "Never re-ask a topic" in text


# --- draft: valid ---


def test_draft_returns_a_valid_draft() -> None:
    """A valid new experience comes back as a `Draft` without parent, in one call."""
    result, client = _draft(_reply())
    assert isinstance(result, Draft)
    assert result.parent_id is None
    assert len(client.requests) == 1
    assert client.requests[0]["step"] == "interview_draft"
    assert client.requests[0]["json_schema"] == Draft.model_json_schema()
    assert SUMMARY in _request_text(client.requests[0])


def test_draft_accepts_new_bullets_for_an_existing_parent() -> None:
    """A list of new bullets with `parent_id` naming a bank experience is accepted."""
    result, _ = _draft(_reply(entry=[_bullet()], parent_id="acme-widgets"))
    assert result.parent_id == "acme-widgets"


def test_draft_accepts_a_new_skill_in_an_existing_category() -> None:
    """A new skill in a category used by a bank skill is accepted when a bullet tags it."""
    reply = _reply(
        entry=_experience([_bullet(tags=["sql"])]),
        new_skills=[_skill("sql", "languages")],
    )
    result, _ = _draft(reply)
    assert [s.id for s in result.new_skills] == ["sql"]


# --- draft: invalid ---

NO_FR = {"en": "Built a pipeline."}
BAD_REPLIES = {
    "entry id in bank": _reply(entry=_experience(id_="acme-widgets")),
    "bullet id in bank": _reply(entry=_experience([_bullet("acme-script")])),
    "skill id in bank": _reply(new_skills=[_skill("python", "languages")]),
    "duplicate id in draft": _reply(entry=_experience([_bullet("dup"), _bullet("dup")])),
    "missing FR text": _reply(entry=_experience([{**_bullet(), "text": NO_FR}])),
    "unknown skill tag": _reply(entry=_experience([_bullet(tags=["rust"])])),
    "unknown skill category": _reply(
        entry=_experience([_bullet(tags=["sql"])]), new_skills=[_skill("sql", "databases")]
    ),
    "unknown parent": _reply(entry=[_bullet()], parent_id="ghost-job"),
}


@pytest.mark.parametrize("name", BAD_REPLIES)
def test_invalid_draft_is_rejected(name: str) -> None:
    """Each kind of invalid draft, repeated on every attempt, ends in `InterviewError`."""
    client = FakeLLMClient([BAD_REPLIES[name]] * (MAX_DRAFT_RETRIES + 1))
    with pytest.raises(InterviewError):
        draft(HISTORY, _bank(), client, "fake-model")


def test_invalid_draft_is_retried_with_the_error_sent_back() -> None:
    """The retry request repeats the bad reply and the error; the first request has neither."""
    bad = _reply(entry=_experience([_bullet("dup-id"), _bullet("dup-id")]))
    result, client = _draft(bad, _reply())
    assert isinstance(result, Draft)
    assert len(client.requests) == 2
    assert "dup-id" not in _request_text(client.requests[0])
    # the retry holds the bad reply (id twice) and an error text naming the id
    assert _request_text(client.requests[1]).count("dup-id") >= 3


def test_malformed_json_is_retried() -> None:
    """A reply that is not JSON is handled like any invalid draft."""
    result, client = _draft("not json", _reply())
    assert isinstance(result, Draft)
    assert len(client.requests) == 2


def test_gives_up_after_two_failed_retries() -> None:
    """Three invalid replies mean exactly 3 calls, then `InterviewError` naming the last error."""
    replies = [
        _reply(entry=_experience([_bullet("acme-script")])),
        _reply(entry=_experience([_bullet("acme-script")])),
        _reply(entry=_experience([_bullet("acme-team")])),
    ]
    client = FakeLLMClient(replies)
    with pytest.raises(InterviewError, match="acme-team"):
        draft(HISTORY, _bank(), client, "fake-model")
    assert len(client.requests) == MAX_DRAFT_RETRIES + 1


# --- draft: revising from feedback ---


def test_feedback_on_a_previous_draft_is_sent_and_a_new_draft_returned() -> None:
    """Feedback ending the history reaches the model; the revised draft is returned."""
    feedback = "Mention that the pipeline ran nightly."
    history = [
        *HISTORY,
        {"role": "assistant", "content": _reply()},
        {"role": "user", "content": feedback},
    ]
    revised = _experience([_bullet("globex-nightly")])
    result, client = _draft(_reply(entry=revised), history=history)
    assert feedback in _request_text(client.requests[0])
    assert result.entry.bullets[0].id == "globex-nightly"  # type: ignore[union-attr]
