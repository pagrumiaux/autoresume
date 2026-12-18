"""Tests for a loop that never submits: it must still end with its best draft and a stop reason.

Goal: when the model never calls `submit_decision` (it cannot reach the fit range), `tailor_loop`
returns the rendered one-page draft with the least blank instead of raising.

Interface assumed: `LoopTrace.stop_reason` is one of "submitted", "turn_limit" or "cost_limit".
The best draft is chosen among the one-page renders made by `render_draft` calls, by the least
total blank (`blank_main + blank_side`); its decision, page numbers and fit flag ("cramped",
"too_empty" or None) are returned as for an accepted submission. With no one-page render,
`LoopLimitError` is still raised. The model is scripted with `FakeLLMClient` and the render is
replaced by a fake report per call, in order.
"""

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from autoresume.agents.decision import MAX_BULLET_SWAPS
from autoresume.agents.loop import LoopLimitError, LoopLimits, tailor_loop
from autoresume.agents.tools import BULLET_GROWTH_LIMIT, TOOL_DESCRIPTIONS
from autoresume.bank import load_bank
from autoresume.llm.client import FakeLLMClient, LLMResult, ToolCall

FIXTURES = Path(__file__).parent.parent / "fixtures"

EMPTY_20 = {"pages": 1, "body_size": 10.0, "blank_main": 0.20, "blank_side": 0.05}
EMPTY_10 = {"pages": 1, "body_size": 10.0, "blank_main": 0.10, "blank_side": 0.02}
EMPTY_15 = {"pages": 1, "body_size": 10.0, "blank_main": 0.15, "blank_side": 0.10}
OK = {"pages": 1, "body_size": 10.0, "blank_main": 0.01, "blank_side": 0.02}
CRAMPED_0 = {"pages": 1, "body_size": 8.0, "blank_main": 0.0, "blank_side": 0.0}
TWO_PAGES = {"pages": 2, "body_size": 10.0, "blank_main": 0.0, "blank_side": 0.0}


@pytest.fixture
def bank_and_base():
    bank, archetypes = load_bank(FIXTURES / "render" / "bank")
    return bank, archetypes["developer"]


@pytest.fixture
def renders(monkeypatch):
    """Fake render: each render returns the next report of `renders`, set by the test."""
    reports: list[dict] = []
    monkeypatch.setattr(
        "autoresume.agents.tools.render_decision_report",
        lambda *args, **kwargs: SimpleNamespace(**reports.pop(0)),
    )
    return reports


def render_call(name: str, cost: float = 0.01) -> LLMResult:
    """A reply that renders the decision `name` and nothing else."""
    decision = {"id": name, "extends": "developer"}
    raw = json.dumps({"decision": decision})
    call = ToolCall(f"c-{name}", "render_draft", {"decision": decision}, raw)
    return LLMResult("", 10, 5, cost, 0.1, tool_calls=(call,), finish_reason="tool_calls")


def run(bank_and_base, names, limits, cost=0.01):
    bank, base = bank_and_base
    client = FakeLLMClient([render_call(n, cost) for n in names])
    return tailor_loop("A job.", bank, base, client, "m", limits)


@pytest.mark.xfail(strict=True)
def test_turn_limit_returns_the_draft_with_the_least_blank(bank_and_base, renders):
    """At the turn limit, the one-page draft with the least blank is returned with its flag."""
    renders += [EMPTY_20, EMPTY_10, EMPTY_15, TWO_PAGES]
    result = run(bank_and_base, ["d1", "d2", "d3", "d4"], LoopLimits(max_turns=4))
    assert result.decision.id == "d2"
    assert result.trace.fit_flag == "too_empty"
    assert result.trace.final_pages == 1
    assert result.trace.blank_main == EMPTY_10["blank_main"]
    assert result.trace.stop_reason == "turn_limit"


@pytest.mark.xfail(strict=True)
def test_cost_limit_returns_the_best_draft_and_its_flag(bank_and_base, renders):
    """At the cost limit, the best draft is returned, with no flag when it is in the range."""
    renders += [EMPTY_20, OK, EMPTY_10]
    limits = LoopLimits(max_turns=10, max_cost=0.5)
    result = run(bank_and_base, ["d1", "d2", "d3"], limits, cost=0.2)
    assert result.decision.id == "d2"
    assert result.trace.fit_flag is None
    assert result.trace.stop_reason == "cost_limit"


@pytest.mark.xfail(strict=True)
def test_an_in_range_draft_wins_over_a_cramped_one_with_less_blank(bank_and_base, renders):
    """An in-range draft is returned even when a cramped draft has less blank."""
    renders += [CRAMPED_0, OK]
    result = run(bank_and_base, ["d1", "d2"], LoopLimits(max_turns=2))
    assert result.decision.id == "d2"
    assert result.trace.fit_flag is None


@pytest.mark.xfail(strict=True)
def test_an_accepted_submission_has_the_submitted_stop_reason(bank_and_base, renders):
    """A run ended by an accepted `submit_decision` records the stop reason "submitted"."""
    renders += [OK]
    decision = {"id": "d1", "extends": "developer"}
    raw = json.dumps({"decision": decision})
    call = ToolCall("s1", "submit_decision", {"decision": decision}, raw)
    reply = LLMResult("", 10, 5, 0.01, 0.1, tool_calls=(call,), finish_reason="tool_calls")
    bank, base = bank_and_base
    result = tailor_loop("A job.", bank, base, FakeLLMClient([reply]), "m", LoopLimits())
    assert result.trace.stop_reason == "submitted"


@pytest.mark.xfail(strict=True)
def test_no_one_page_draft_still_raises(bank_and_base, renders):
    """With only 2-page renders there is no draft to return: `LoopLimitError` is raised."""
    renders += [TWO_PAGES, TWO_PAGES]
    with pytest.raises(LoopLimitError) as error:
        run(bank_and_base, ["d1", "d2"], LoopLimits(max_turns=2))
    assert error.value.trace.turns == 2
    assert error.value.trace.stop_reason == "turn_limit"


@pytest.mark.xfail(strict=True)
def test_tool_descriptions_name_both_limits_and_allow_giving_up():
    """The descriptions name the swap and growth limits and say to submit the best draft."""
    drift = TOOL_DESCRIPTIONS["check_drift"].lower()
    assert str(MAX_BULLET_SWAPS) in drift
    assert str(BULLET_GROWTH_LIMIT) in drift
    assert "growth" in drift
    submit = TOOL_DESCRIPTIONS["submit_decision"].lower()
    assert "best draft" in submit
    assert "fit range" in submit or "cannot" in submit or "can't" in submit
