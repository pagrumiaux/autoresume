"""Tests for the tailoring call.

Contract: `tailor(jd, bank, archetype, client, model)` asks the model (through `client`) for a
`TailoringDecision`, retries invalid replies with the error sent back, and raises
`TailoringError` after `MAX_RETRIES` failed retries.
"""

import json
from pathlib import Path
from typing import Any

import pytest

from autoresume.agents.decision import TailoringDecision
from autoresume.agents.tailor import MAX_RETRIES, TailoringError, tailor
from autoresume.bank import load_bank
from autoresume.llm import FakeLLMClient

BANK_DIR = Path(__file__).parent.parent / "fixtures" / "bank"
JDS = Path(__file__).parent.parent / "fixtures" / "jds"
NAMES = ["backend-python", "team-lead", "junior-games"]
GHOST = json.dumps({"id": "bad", "extends": "developer", "bullets": {"add": ["ghost-bullet"]}})


# Text only a pydantic ValidationError message contains (never the model's own reply).
ERROR_MARKER = "validation error"


def _ghost(n: int) -> str:
    return json.dumps({"id": "bad", "extends": "developer", "bullets": {"add": [f"ghost-{n}"]}})


def _jd(name: str) -> str:
    return (JDS / f"{name}.txt").read_text(encoding="utf-8")


def _response(name: str) -> str:
    return (JDS / f"{name}.response.json").read_text(encoding="utf-8")


def _run(client: FakeLLMClient, jd: str = "A job.") -> TailoringDecision:
    bank, archetypes = load_bank(BANK_DIR)
    return tailor(jd, bank, archetypes["developer"], client, "fake-model")


def _text(request: dict[str, Any]) -> str:
    return " ".join(str(m["content"]) for m in request["messages"])


@pytest.mark.xfail(strict=True)
@pytest.mark.parametrize("name", NAMES)
def test_valid_response_returns_a_decision(name: str) -> None:
    """A valid reply to each fixture job description comes back as a decision, in one call."""
    client = FakeLLMClient([_response(name)])
    decision = _run(client, _jd(name))
    assert isinstance(decision, TailoringDecision)
    assert decision.extends == "developer"
    assert len(client.requests) == 1
    assert _jd(name).strip() in _text(client.requests[0])


@pytest.mark.xfail(strict=True)
def test_request_passes_the_decision_json_schema() -> None:
    """The request carries the decision's JSON schema, the model and the `tailor` step name."""
    client = FakeLLMClient([_response("backend-python")])
    _run(client)
    request = client.requests[0]
    assert request["step"] == "tailor"
    assert request["model"] == "fake-model"
    assert request["json_schema"] == TailoringDecision.model_json_schema()


@pytest.mark.xfail(strict=True)
def test_invalid_response_is_retried_with_the_error_sent_back() -> None:
    """An invalid reply is retried with its error in the next request; a valid reply then wins."""
    client = FakeLLMClient([GHOST, _response("backend-python")])
    decision = _run(client)
    assert decision.id == "backend-python"
    assert len(client.requests) == 2
    first, second = client.requests
    assert ERROR_MARKER not in _text(first)
    assert second["messages"][: len(first["messages"])] == first["messages"]
    assert second["messages"][-1]["role"] == "user"
    assert ERROR_MARKER in second["messages"][-1]["content"]
    assert "ghost-bullet" in second["messages"][-1]["content"]


@pytest.mark.xfail(strict=True)
def test_malformed_json_is_retried() -> None:
    """A reply that is not JSON counts as invalid and is retried."""
    client = FakeLLMClient(["not json at all", _response("team-lead")])
    assert _run(client).id == "team-lead"
    assert len(client.requests) == 2


@pytest.mark.xfail(strict=True)
def test_gives_up_after_two_failed_retries() -> None:
    """Three invalid replies raise TailoringError naming the last error, after exactly 3 calls."""
    client = FakeLLMClient([_ghost(n) for n in range(1, MAX_RETRIES + 2)])
    with pytest.raises(TailoringError, match=f"ghost-{MAX_RETRIES + 1}"):
        _run(client)
    assert len(client.requests) == MAX_RETRIES + 1
