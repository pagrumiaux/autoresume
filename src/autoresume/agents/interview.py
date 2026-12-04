"""The add-experience interview: ask questions, then draft a bank entry (user-owned core)."""

from dataclasses import dataclass
from typing import Any

from pydantic import BaseModel

from autoresume.bank import Bank
from autoresume.bank.schema import Bullet, Experience, Project, Skill

MAX_DRAFT_RETRIES = 2  # retries after the first attempt: 3 calls at most


class InterviewError(RuntimeError):
    """The model never produced a valid draft; the message carries the last errors."""


@dataclass(frozen=True)
class Question:
    """The next question to put to the user."""

    text: str


@dataclass(frozen=True)
class ReadyToDraft:
    """The model thinks it knows enough; the user decides whether to stop asking."""

    reason: str


class Draft(BaseModel):
    """A proposed addition to the bank, not yet saved.

    - `entry`: a new `Experience` or `Project` with its bullets (then `parent_id` is None), or a
      list of new `Bullet`s for an existing experience or project (then `parent_id` names it);
    - `parent_id`: id of the existing experience or project that receives the bullets;
    - `new_skills`: skills the bullets need that are not in the bank yet, each in a category
      already used by a bank skill.
    """

    entry: Experience | Project | list[Bullet]
    parent_id: str | None = None
    new_skills: list[Skill] = []


def next_question(
    history: list[dict[str, Any]],
    bank: Bank,
    client: Any,
    model: str,
) -> Question | ReadyToDraft:
    """Ask the next question about the job being discussed, or say it has enough.

    Expected behaviour:

    - `history` is the chat so far, as `{"role": "user" | "assistant", "content": str}` dicts; it
      always starts with the user's summary, then alternates (question, answer);
    - one request: `client.complete(messages, model=model, step="interview_question",
      json_schema=...)`; the messages hold the instructions, the bank (so the model does not ask
      what it already knows) and `history`;
    - the model answers JSON: `{"kind": "question", "text": "..."}` gives `Question(text)`;
      `{"kind": "ready", "reason": "..."}` gives `ReadyToDraft(reason)`;
    - the model only proposes to stop; the caller (the CLI) lets the user decide.
    """
    # TODO(PA): implement
    raise NotImplementedError


def draft(
    history: list[dict[str, Any]],
    bank: Bank,
    client: Any,
    model: str,
) -> Draft:
    """Propose, or revise, one bank entry about the job being discussed.

    Expected behaviour:

    - one request per attempt: `client.complete(messages, model=model, step="interview_draft",
      json_schema=Draft.model_json_schema())`; the messages hold the instructions, the bank and
      `history`. If `history` ends with the user's feedback on a previous draft, that feedback
      goes to the model as is and the reply is the revised draft;
    - parse the reply as a `Draft`, then check it against `bank`; a valid draft is returned at
      once. It is invalid when:
        - an id (entry, bullet or new skill) is already in the bank, or two items of the draft
          share an id;
        - a text lacks its FR or EN version;
        - a bullet tags a skill that is neither in the bank nor in `new_skills`;
        - a new skill has a category no bank skill uses;
        - `parent_id` is set and names no experience or project of the bank;
    - an invalid reply (bad JSON or failed check) is retried: the next request repeats the
      conversation and adds the model's reply and the error text;
    - after `MAX_DRAFT_RETRIES` retries (3 calls in all) still invalid: raise `InterviewError`
      whose message contains the last errors.
    """
    # TODO(PA): implement
    raise NotImplementedError
