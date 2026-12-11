"""Tests for the tailoring loop (P2.S5, written by you in P2.S6).

Goal: the hand-written tool loop that turns a job description into a one-page decision.

Interface assumed: `autoresume.agents.loop` exposes `tailor_loop(jd, bank, archetype, client,
model, limits, lang="en") -> TailorResult(decision, trace)`,
`LoopLimits(max_turns=12, max_cost=0.50,
fit_range=FitRange(), max_refusals=2)`, `LoopTrace(turns, tool_calls, total_cost, final_pages,
body_size, blank_main, blank_side, fit_flag)` and `LoopLimitError` with a `.trace`. The model is
scripted with `FakeLLMClient`; the render is replaced by a fake report so no Typst call is made.
`tool_calls` of the trace lists tool names in call order.
"""

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from autoresume.agents.decision import TailoringDecision
from autoresume.agents.loop import LoopLimitError, LoopLimits, tailor_loop
from autoresume.agents.tools import tool_specs
from autoresume.bank import load_bank
from autoresume.llm.client import FakeLLMClient, LLMResult, ToolCall

FIXTURES = Path(__file__).parent.parent / "fixtures"
XFAIL = pytest.mark.xfail(strict=True, reason="TODO(PA): tailor_loop is written in P2.S6")
DECISION = {"id": "d", "extends": "developer"}
GOOD = {"pages": 1, "body_size": 10.5, "blank_main": 0.02, "blank_side": 0.03}
CRAMPED = {"pages": 1, "body_size": 9.0, "blank_main": 0.0, "blank_side": 0.0}


@pytest.fixture
def bank_and_base():
    bank, archetypes = load_bank(FIXTURES / "render" / "bank")
    return bank, archetypes["developer"]


@pytest.fixture
def render(monkeypatch):
    """Replace the Typst render of the tools; `render["report"]` is the report it returns."""
    state = {"report": GOOD}
    monkeypatch.setattr(
        "autoresume.agents.tools.render_decision_report",
        lambda *args, **kwargs: SimpleNamespace(**state["report"]),
    )
    return state


def call(id_: str, name: str, args: dict | str) -> ToolCall:
    raw = args if isinstance(args, str) else json.dumps(args)
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError:
        parsed = None
    return ToolCall(id_, name, parsed, raw)


def reply(*calls: ToolCall, cost: float | None = 0.01) -> LLMResult:
    return LLMResult("", 10, 5, cost, 0.1, tool_calls=calls, finish_reason="tool_calls")


def submit(id_: str = "s1") -> ToolCall:
    return call(id_, "submit_decision", {"decision": DECISION})


def search(id_: str, query: str = "python") -> ToolCall:
    return call(id_, "search_bank", {"query": query})


def run(bank_and_base, responses, limits=None):
    bank, base = bank_and_base
    client = FakeLLMClient(list(responses))
    result = tailor_loop("A job.", bank, base, client, "m", limits or LoopLimits())
    return result, client


def tool_messages(client: FakeLLMClient) -> list[dict]:
    return [m for m in client.requests[-1]["messages"] if m["role"] == "tool"]


@XFAIL
def test_each_tool_call_gets_a_tool_message_with_its_call_id(bank_and_base, render):
    """Both calls of one reply are answered by tool messages carrying their ids, in order."""
    _, client = run(
        bank_and_base,
        [reply(search("c1"), search("c2", "teamwork")), reply(submit())],
    )
    messages = client.requests[1]["messages"]
    assistant = [m for m in messages if m["role"] == "assistant"][-1]
    assert [c["id"] for c in assistant["tool_calls"]] == ["c1", "c2"]
    tools = tool_messages(client)
    assert [m["tool_call_id"] for m in tools] == ["c1", "c2"]
    assert messages.index(assistant) < messages.index(tools[0])
    assert "matches" in json.loads(tools[0]["content"])


@XFAIL
def test_the_requests_offer_the_tool_specs(bank_and_base, render):
    """Every request sends the tool definitions of `tool_specs()`."""
    _, client = run(bank_and_base, [reply(search("c1")), reply(submit())])
    assert [r["tools"] for r in client.requests] == [tool_specs(), tool_specs()]


@XFAIL
def test_a_tool_error_goes_back_to_the_model_and_is_not_raised(bank_and_base, render):
    """An unknown tool and unparsable arguments are answered with an error, then the run goes on."""
    _, client = run(
        bank_and_base,
        [reply(call("c1", "nope", {}), call("c2", "search_bank", "{not json")), reply(submit())],
    )
    tools = tool_messages(client)
    assert [m["tool_call_id"] for m in tools] == ["c1", "c2"]
    assert all("error" in json.loads(m["content"]) for m in tools)


@XFAIL
def test_the_loop_stops_on_an_accepted_submit(bank_and_base, render):
    """An accepted `submit_decision` ends the run: no further model call."""
    result, client = run(bank_and_base, [reply(submit()), reply(search("c9"))])
    assert len(client.requests) == 1
    assert isinstance(result.decision, TailoringDecision)


@XFAIL
def test_a_refused_submit_does_not_stop_the_loop(bank_and_base, render):
    """A refused one-page submission goes back to the model, which can submit again."""
    render["report"] = CRAMPED
    limits = LoopLimits(max_refusals=1)
    _, client = run(bank_and_base, [reply(submit("s1")), reply(submit("s2"))], limits)
    assert len(client.requests) == 2
    assert json.loads(tool_messages(client)[0]["content"])["status"] == "refused"


@XFAIL
def test_the_turn_limit_raises_an_error_carrying_the_trace(bank_and_base, render):
    """With `max_turns=2` and no submission, `LoopLimitError` is raised after 2 model calls."""
    bank, base = bank_and_base
    client = FakeLLMClient([reply(search(f"c{i}")) for i in range(5)])
    with pytest.raises(LoopLimitError) as error:
        tailor_loop("A job.", bank, base, client, "m", LoopLimits(max_turns=2))
    assert len(client.requests) == 2
    assert error.value.trace.turns == 2
    assert error.value.trace.tool_calls == ["search_bank", "search_bank"]


@XFAIL
def test_the_cost_limit_raises_an_error_carrying_the_trace(bank_and_base, render):
    """Calls costing 0.30 each with `max_cost=0.50` stop the run after the second call."""
    bank, base = bank_and_base
    client = FakeLLMClient([reply(search(f"c{i}"), cost=0.30) for i in range(5)])
    with pytest.raises(LoopLimitError) as error:
        tailor_loop("A job.", bank, base, client, "m", LoopLimits(max_cost=0.50))
    assert len(client.requests) == 2
    assert error.value.trace.total_cost == pytest.approx(0.60)


@XFAIL
def test_the_result_has_the_decision_and_the_trace(bank_and_base, render):
    """The result holds the decision and a trace: turns, tool calls, cost and the final fit."""
    result, _ = run(bank_and_base, [reply(search("c1"), cost=0.01), reply(submit(), cost=None)])
    assert result.decision.extends == "developer"
    trace = result.trace
    assert trace.turns == 2
    assert trace.tool_calls == ["search_bank", "submit_decision"]
    assert trace.total_cost == pytest.approx(0.01)
    assert (trace.final_pages, trace.body_size) == (1, 10.5)
    assert (trace.blank_main, trace.blank_side) == (0.02, 0.03)
    assert trace.fit_flag is None


@XFAIL
def test_a_flagged_acceptance_is_kept_in_the_trace(bank_and_base, render):
    """After the refusal budget is spent, a cramped page is accepted and flagged in the trace."""
    render["report"] = CRAMPED
    result, _ = run(
        bank_and_base,
        [reply(submit("s1")), reply(submit("s2"))],
        LoopLimits(max_refusals=1),
    )
    assert result.trace.fit_flag == "cramped"
    assert result.trace.body_size == 9.0
    assert result.trace.turns == 2


@XFAIL
def test_the_refusal_budget_is_fresh_in_each_run(bank_and_base, render):
    """Two runs with `max_refusals=1` each refuse their first cramped submission."""
    render["report"] = CRAMPED
    limits = LoopLimits(max_refusals=1)
    for _ in range(2):
        result, _ = run(bank_and_base, [reply(submit("s1")), reply(submit("s2"))], limits)
        assert result.trace.turns == 2


@XFAIL
def test_the_language_reaches_the_render(bank_and_base, monkeypatch):
    """`lang="fr"` is passed on to `render_decision_report` by the fit render."""
    seen = []

    def fake_render(bank, base, decision, lang, path):
        seen.append(lang)
        return SimpleNamespace(**GOOD)

    monkeypatch.setattr("autoresume.agents.tools.render_decision_report", fake_render)
    bank, base = bank_and_base
    client = FakeLLMClient([reply(submit())])
    tailor_loop("A job.", bank, base, client, "m", LoopLimits(), lang="fr")
    assert seen and set(seen) == {"fr"}
