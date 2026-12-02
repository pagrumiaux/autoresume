"""The tailoring call: turn a job description into a checked decision (user-owned core)."""

from typing import Any

from autoresume.agents.decision import TailoringDecision
from autoresume.bank import Archetype, Bank

MAX_RETRIES = 2  # retries after the first attempt: 3 calls at most


class TailoringError(RuntimeError):
    """The model never produced a valid decision; the message carries the last errors."""


def tailor(
    jd: str,
    bank: Bank,
    archetype: Archetype,
    client: Any,
    model: str,
) -> TailoringDecision:
    """Ask the model for a variant of `archetype` fitted to the job description `jd`.

    TODO(PA): implement. Expected behaviour:

    - one request per attempt: `client.complete(messages, model=model, step="tailor",
      json_schema=TailoringDecision.model_json_schema())`; the messages hold the instructions,
      the bank's bullets, skills and projects, the base archetype and the job description;
    - parse the reply with `TailoringDecision.model_validate_json(text,
      context={"bank": bank, "archetypes": {archetype.id: archetype}})`;
    - a valid reply is returned at once;
    - an invalid reply (bad JSON or failed validation) is retried: the next request repeats the
      conversation and adds the model's reply and the validation error text, so it can fix itself;
    - after `MAX_RETRIES` retries (3 calls in all) still invalid: raise `TailoringError`
      whose message contains the last validation errors.
    """
    raise NotImplementedError("TODO(PA)")
