"""The add-experience interview: ask questions until a valid bank entry can be proposed."""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from autoresume.bank.schema import Bank, Bullet, Experience, Project
from autoresume.llm import FakeLLMClient, LLMClient

# Starting value, to tune. Number of corrective retries after an invalid draft.
MAX_DRAFT_RETRIES = 2


class InterviewError(RuntimeError):
    """The model kept returning unusable answers after `MAX_DRAFT_RETRIES` retries."""


@dataclass(frozen=True)
class Question:
    """The next question to put to the user."""

    text: str


@dataclass(frozen=True)
class Draft:
    """A proposed bank entry, already validated.

    `parent_id` is the id of the experience or project a bullet belongs to; it is None for an
    experience or a project.
    """

    entry: Bullet | Experience | Project
    parent_id: str | None = None


def next_turn(
    history: Sequence[dict[str, Any]],
    bank: Bank,
    client: LLMClient | FakeLLMClient,
    model: str,
) -> Question | Draft:
    """Run one turn of the interview and return a question or a validated draft.

    TODO(PA): implement. Expected behaviour:

    - `history` is the chat so far (`{"role": ..., "content": ...}` dicts, the user's answers
      included). Do not mutate it; the caller appends the question and the next answer.
    - Call `client.complete(...)` with a system prompt, the history and a JSON schema, using
      `step="interview"`. The model answers with JSON, either
      `{"action": "ask", "question": "..."}` or
      `{"action": "draft", "kind": "bullet" | "experience" | "project",
      "parent_id": ..., "entry": {...}}`.
    - "ask" -> return `Question(text)`. The model asks while information is missing.
    - "draft" -> validate `entry` against the bank schema (`Bullet`, `Experience` or `Project`,
      by `kind`) and return `Draft(entry, parent_id)`.
    - A draft is invalid, and rejected, when: it fails schema validation (for example its
      `text` lacks the `fr` or the `en` string); its id (or a nested bullet id) already exists in
      `bank`; a bullet tag is not a skill id of `bank`; a bullet's `parent_id` names no
      experience or project of `bank`.
    - On an invalid draft, or on a reply that is not valid JSON, call the model again with the
      validation error appended to the conversation, at most `MAX_DRAFT_RETRIES` times; then
      raise `InterviewError`. The returned draft is never an invalid one.
    """
    raise NotImplementedError("TODO(PA)")
