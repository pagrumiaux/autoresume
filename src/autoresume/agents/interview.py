"""The add-experience interview: ask questions, then draft a bank entry (user-owned core)."""

from dataclasses import dataclass
from textwrap import dedent
from typing import Any, Literal

from pydantic import BaseModel

from autoresume.agents.tailor import _format_bank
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
    formatted_bank = _format_bank(bank)
    messages = [
        {"role": "system", "content": _SYSTEM_PROMPT},
        {"role": "user", "content": f"<bank>\n{formatted_bank}\n</bank>"},
    ]
    messages += history # add the chat history to the messages

    response = client.complete(
                messages,
                model=model,
                step="interview_question",
                json_schema=_NextQuestionSchema.model_json_schema(),
            )

    try:
        next_question = _NextQuestionSchema.model_validate_json(response.text)
        if next_question.kind == "question":
            return Question(text=next_question.text)
        elif next_question.kind == "ready":
            return ReadyToDraft(reason=next_question.reason)
        else:
            raise InterviewError(f"model returned unknown kind: {next_question.kind}")
    except Exception as exc:
        raise InterviewError(f"model never produced a valid question: {exc}") from exc
    

_SYSTEM_PROMPT = dedent(
    """\
    You are interviewing the user about a past job experience or a personal project in order to gather information to generate 
    a new bank entry and corresponding bullets.

    The first message holds bank> (existing job experiences, projects and skills); then come the user's summary and the interview so far (your questions, their answers).

    Rules:
    - The goal is to gather enough information to draft a new bank entry about the job experience or project.
    - You must ask one question at a time, about the job experience or project, to get more information to draft a new bank entry.
    - The questions can be about the job's context, responsibilities, achievements, or any other relevant details.
    - You can ask questions about topics that are not in the summary, if you think they are relevant to the job experience or project.
    - When you think you have enough information about the job, and that no important area around the job experience or project is missing, you answer ready with a reason why you think you have enough information to draft a new bank entry.
    - If the summary is about an experience or project already in the bank, its existing bullets count as
    known. Ask only about achievements those bullets don't cover.
    - If it's unclear whether it's the same job, the first question confirms which one.
    - No leading questions: never suggest a figure or a result for you to confirm ("did it cut latency by
    30%?"). Bullets must be verified, so the facts have to come from you.
    - Scope of the step: this call only asks or proposes to stop. It never drafts bullets, since that's another step job.

    Output, a JSON object that follows the provided JSON schema, with these meanings:
    - `kind`: must be `question` or `ready`;
    - `text`: the question to ask the user if `kind` is `question`;
    - `reason`: why you think you know enough if `kind` is `ready`.

    Answer with the JSON object only.
    """
)

class _NextQuestionSchema(BaseModel):
    kind: Literal["question", "ready"]
    text: str | None = None
    reason: str | None = None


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
