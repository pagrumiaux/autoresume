"""Tests for the read-only tools of the tailoring loop.

Goal: The functions the model may call to look around (render a draft and report its fit, check
drift), their argument schemas, their OpenAI-format definitions and a dispatcher, so the loop
only routes calls and results.

Interface assumed (the task does not name it): `autoresume.agents.tools` exposes
`ToolContext(bank=, base=, fit_range=, lang="en")` (`base` is the base Archetype), `tool_specs()`,
`TOOL_DESCRIPTIONS` and `run_tool(name, arguments, context)` where `arguments` is the JSON string
the model sends. `render_draft` and `check_drift` take `{"decision": {...TailoringDecision...}}`.
Result keys: render_draft -> `pages`, `body_size`, `blank_main`, `blank_side`, `status`,
`column`, `hint`; check_drift -> `added`, `removed`, `drift`, `limit`; failures -> `{"error": str}`.
"""

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from autoresume.agents.decision import MAX_BULLET_SWAPS, TailoringDecision
from autoresume.agents.tools import (
    BULLET_GROWTH_LIMIT,
    TOOL_DESCRIPTIONS,
    ToolContext,
    run_tool,
    tool_specs,
)
from autoresume.bank import Bank, load_bank
from autoresume.render.fit import FitRange

FIXTURES = Path(__file__).parent.parent / "fixtures"
NAMES = {"render_draft", "check_drift", "submit_decision"}
SHORT = {"id": "d", "extends": "developer"}


def _context(fit_range: FitRange | None = None, render: bool = False) -> ToolContext:
    path = FIXTURES / "render" / "bank" if render else FIXTURES / "bank"
    bank, archetypes = load_bank(path)
    return ToolContext(
        bank=bank, base=archetypes["developer"], fit_range=fit_range or FitRange(), lang="en"
    )


def _call(name: str, args: dict, context: ToolContext) -> dict:
    return run_tool(name, json.dumps(args), context)


def _ids(result: dict) -> list[str]:
    return sorted(m["id"] for m in result["matches"])


# render_draft


def test_render_draft_reports_pages_size_and_blanks_of_a_short_draft():
    result = _call("render_draft", {"decision": SHORT}, _context())
    assert result["pages"] == 1
    assert result["body_size"] == 11
    assert isinstance(result["blank_main"], float)
    assert isinstance(result["blank_side"], float)
    json.dumps(result)


def test_render_draft_inside_the_range_is_ok_with_no_column():
    loose = FitRange(min_body_size=1.0, max_blank_main=1.0, max_blank_side=1.0)
    result = _call("render_draft", {"decision": SHORT}, _context(loose))
    assert (result["status"], result["column"]) == ("ok", None)


def test_render_draft_too_cramped_hints_to_remove_content_and_names_the_column():
    result = _call("render_draft", {"decision": SHORT}, _context(FitRange(min_body_size=99.0)))
    assert result["status"] == "cramped"
    assert result["column"] in {"main", "side"}
    assert "remove" in result["hint"].lower()
    assert result["column"] in result["hint"]
    assert "\n" not in result["hint"]


def test_render_draft_too_empty_hints_to_add_content_to_the_named_column():
    strict = FitRange(min_body_size=1.0, max_blank_main=-1.0, max_blank_side=-1.0)
    result = _call("render_draft", {"decision": SHORT}, _context(strict))
    assert (result["status"], result["column"]) == ("too_empty", "main")
    assert "add" in result["hint"].lower()
    assert "main" in result["hint"]
    assert "\n" not in result["hint"]


# check_drift


def test_check_drift_reports_added_removed_drift_and_limit():
    decision = {**SHORT, "bullets": {"add": ["toy-bullet"], "remove": ["acme-team"]}}
    result = _call("check_drift", {"decision": decision}, _context())
    assert result["added"] == ["toy-bullet"]
    assert result["removed"] == ["acme-team"]
    assert result["drift"] == 1
    assert result["limit"] == MAX_BULLET_SWAPS


def test_check_drift_of_an_unchanged_draft_is_zero():
    result = _call("check_drift", {"decision": SHORT}, _context())
    assert (result["added"], result["removed"], result["drift"]) == ([], [], 0)


# argument validation and errors


@pytest.mark.parametrize(
    ("name", "args", "fragment"),
    [
        ("render_draft", {}, "decision"),
        ("render_draft", {"decision": "not an object"}, "decision"),
        ("check_drift", {}, "decision"),
        ("check_drift", {"decision": {"id": "d", "extends": "no-such-base"}}, "extends"),
    ],
)
def test_invalid_arguments_return_an_error_dict(name, args, fragment):
    assert fragment in _call(name, args, _context())["error"]


@pytest.mark.parametrize("name", sorted(NAMES))
def test_malformed_json_returns_an_error_dict(name):
    result = run_tool(name, "{not json", _context())
    assert "json" in result["error"].lower()


def test_unknown_tool_name_returns_an_error_dict():
    result = _call("finish_everything", {}, _context())
    assert "submit_decision" in result["error"]


def test_results_are_json_serialisable():
    json.dumps(_call("render_draft", {"decision": SHORT}, _context()))
    json.dumps(_call("check_drift", {"decision": SHORT}, _context()))


# specs


def test_descriptions_cover_the_three_tools_and_are_written():
    assert set(TOOL_DESCRIPTIONS) == NAMES
    for description in TOOL_DESCRIPTIONS.values():
        assert description.strip()
        assert "TODO" not in description


def test_tool_specs_are_openai_function_definitions_built_from_the_descriptions():
    specs = tool_specs()
    assert {s["function"]["name"] for s in specs} == NAMES
    for spec in specs:
        assert spec["type"] == "function"
        function = spec["function"]
        assert function["description"] == TOOL_DESCRIPTIONS[function["name"]]
        assert function["parameters"]["type"] == "object"
    json.dumps(specs)


def test_tool_specs_name_the_arguments_of_each_tool():
    params = {s["function"]["name"]: s["function"]["parameters"] for s in tool_specs()}
    for name in ("render_draft", "check_drift"):
        assert "decision" in params[name]["properties"]


def test_tool_specs_are_exactly_the_three_tools_and_no_search():
    names = [s["function"]["name"] for s in tool_specs()]
    assert names == ["render_draft", "check_drift", "submit_decision"]
    assert "search_bank" not in TOOL_DESCRIPTIONS
    assert "unknown tool" in run_tool("search_bank", "{}", _context())["error"]


def test_render_draft_of_an_overflowing_draft_is_an_overflow_with_a_page_count_hint():
    decision = json.loads((FIXTURES / "render" / "overflow.json").read_text())
    result = _call("render_draft", {"decision": decision}, _context(render=True))
    assert "error" not in result
    assert result["pages"] >= 2
    assert (result["status"], result["column"]) == ("overflow", None)
    assert str(result["pages"]) in result["hint"]
    assert "remove" in result["hint"].lower()
    assert "\n" not in result["hint"]


def test_check_drift_over_the_limit_returns_the_numbers_not_an_error():
    ids = [f"b{i}" for i in range(MAX_BULLET_SWAPS + 1)]
    context = _context()
    data = context.bank.model_dump(mode="json")
    data["projects"][0]["bullets"] += [
        {"id": i, "tags": [], "text": {"fr": "x", "en": "x"}} for i in ids
    ]
    context = ToolContext(bank=Bank.model_validate(data), base=context.base, fit_range=FitRange())
    decision = {**SHORT, "bullets": {"add": ids, "remove": []}}
    result = _call("check_drift", {"decision": decision}, context)
    assert "error" not in result
    assert result["added"] == ids
    assert (result["drift"], result["limit"]) == (MAX_BULLET_SWAPS + 1, MAX_BULLET_SWAPS)
    assert result["over_limit"] is True


def test_check_drift_within_the_limit_is_not_over_limit():
    assert _call("check_drift", {"decision": SHORT}, _context())["over_limit"] is False


def test_wrong_extends_error_names_the_expected_base():
    result = _call("check_drift", {"decision": {"id": "d", "extends": "other"}}, _context())
    assert "developer" in result["error"]


def test_render_draft_with_an_unknown_language_returns_an_error_dict():
    context = _context()
    context.lang = "xx"
    result = _call("render_draft", {"decision": SHORT}, context)
    assert "unknown language" in result["error"]
    assert "'xx'" in result["error"]


def test_check_drift_counts_distinct_ids_like_the_decision_rule():
    decision = {**SHORT, "bullets": {"add": ["toy-bullet", "toy-bullet"], "remove": []}}
    result = _call("check_drift", {"decision": decision}, _context())
    assert result["added"] == ["toy-bullet"]
    assert result["drift"] == 1


def test_an_unexpected_failure_is_logged_and_returned_as_an_error(monkeypatch, caplog):
    def boom(*args, **kwargs):
        raise RuntimeError("typst exploded")

    monkeypatch.setattr("autoresume.agents.tools.render_decision_report", boom)
    result = _call("render_draft", {"decision": SHORT}, _context())
    assert "typst exploded" in result["error"]
    assert "RuntimeError" in result["error"]
    assert "typst exploded" in caplog.text


# submit_decision
#
# Goal: The `submit_decision` tool, which validates the final decision and applies the stop rule
# (a fit range and a refusal budget), so the loop knows when the model is done.
#
# Interface assumed (the task does not name it): `ToolContext` gains `refusals: int = 0` and
# `max_refusals: int = 2`. `submit_decision` takes `{"decision": {...}}` and returns
# `{"status": "accepted", "flag": None | "cramped" | "too_empty"}` when accepted, and
# `{"status": "refused", "verdict": "cramped" | "too_empty" | "overflow", "column", "pages",
# "hint"}` when refused; an invalid decision returns `{"error": str}`.

_CRAMPED = FitRange(min_body_size=99.0)
_TOO_EMPTY = FitRange(min_body_size=1.0, max_blank_main=-1.0, max_blank_side=-1.0)
_LOOSE = FitRange(min_body_size=1.0, max_blank_main=1.0, max_blank_side=1.0)


def _submit(context: ToolContext, decision: dict | None = None) -> dict:
    return _call("submit_decision", {"decision": decision or SHORT}, context)


def _overflow() -> dict:
    return json.loads((FIXTURES / "render" / "overflow.json").read_text())


def test_submit_decision_is_registered_with_a_decision_parameter():
    """The tool is in `tool_specs()` and takes a `decision` argument."""
    names = {s["function"]["name"] for s in tool_specs()}
    assert "submit_decision" in names
    params = {s["function"]["name"]: s["function"]["parameters"] for s in tool_specs()}
    assert "decision" in params["submit_decision"]["properties"]


def test_submit_decision_with_an_unknown_bullet_id_returns_the_validation_error():
    """An invalid decision returns an error naming the problem, not an acceptance."""
    bad = {**SHORT, "bullets": {"add": ["no-such-bullet"]}}
    result = _submit(_context(_LOOSE), bad)
    assert "error" in result
    assert "no-such-bullet" in result["error"]


def test_submit_decision_with_the_wrong_extends_returns_an_error():
    """A decision extending something other than the base is invalid."""
    result = _submit(_context(_LOOSE), {"id": "d", "extends": "nope"})
    assert "error" in result
    assert "developer" in result["error"]


def _fake_render(monkeypatch, body_size: float, blank_main: float, blank_side: float) -> None:
    """Replace the Typst render of the fit with a one-page report holding these numbers."""
    report = SimpleNamespace(
        pages=1, body_size=body_size, blank_main=blank_main, blank_side=blank_side
    )
    monkeypatch.setattr(
        "autoresume.agents.tools.render_decision_report", lambda *args, **kwargs: report
    )


def test_submit_decision_accepted_carries_the_fit_numbers_of_its_report(monkeypatch):
    """An accepted one-page submit returns the pages, body size and blanks it was judged on."""
    _fake_render(monkeypatch, body_size=10.5, blank_main=0.02, blank_side=0.03)
    result = _submit(_context(_LOOSE))
    assert result == {
        "status": "accepted",
        "flag": None,
        "pages": 1,
        "body_size": 10.5,
        "blank_main": 0.02,
        "blank_side": 0.03,
    }


def test_forced_acceptance_carries_the_fit_numbers_and_its_flag(monkeypatch):
    """A submit accepted after the refusal budget is spent carries its flag and the same numbers."""
    _fake_render(monkeypatch, body_size=10.5, blank_main=0.2, blank_side=0.3)
    context = _context(_TOO_EMPTY)
    context.refusals = context.max_refusals
    result = _submit(context)
    assert result == {
        "status": "accepted",
        "flag": "too_empty",
        "pages": 1,
        "body_size": 10.5,
        "blank_main": 0.2,
        "blank_side": 0.3,
    }


def test_submit_decision_on_two_pages_is_refused_with_its_page_count():
    """A decision on 2 or more pages is refused and the refusal names the page count."""
    context = _context(_LOOSE, render=True)
    result = _submit(context, _overflow())
    assert result["status"] == "refused"
    assert result["pages"] >= 2
    assert str(result["pages"]) in result["hint"]


def test_submit_decision_on_two_pages_is_refused_even_when_the_budget_is_spent():
    """The refusal budget never lets a 2+ page decision through."""
    context = _context(_LOOSE, render=True)
    context.refusals = context.max_refusals
    result = _submit(context, _overflow())
    assert result["status"] == "refused"
    assert result["pages"] >= 2


def test_submit_decision_inside_the_range_is_accepted_with_no_flag():
    """A valid one-page decision inside the fit range is accepted with flag None."""
    context = _context(_LOOSE)
    result = _submit(context)
    assert result["status"] == "accepted"
    assert result["flag"] is None
    assert context.refusals == 0
    json.dumps(result)


def test_submit_decision_too_cramped_is_refused_with_verdict_column_and_hint():
    """A cramped one-page decision is refused with the verdict, the column and the hint."""
    context = _context(_CRAMPED)
    result = _submit(context)
    assert result["status"] == "refused"
    assert result["verdict"] == "cramped"
    assert result["column"] in {"main", "side"}
    assert "remove" in result["hint"].lower()
    assert result["column"] in result["hint"]
    assert context.refusals == 1


def test_submit_decision_too_empty_is_refused_with_verdict_column_and_hint():
    """A too-empty one-page decision is refused with the verdict, the column and the hint."""
    context = _context(_TOO_EMPTY)
    result = _submit(context)
    assert result["status"] == "refused"
    assert result["verdict"] == "too_empty"
    assert result["column"] == "main"
    assert "add" in result["hint"].lower()
    assert context.refusals == 1


def test_a_refusal_says_how_many_refusals_are_left_and_what_follows_the_last_one():
    """A refused submit names the refusals left and that an out-of-range draft is then flagged."""
    context = _context(_CRAMPED)
    first = _submit(context)
    assert first["refusals_left"] == 1
    assert "Refusals left: 1" in first["hint"]
    assert "flagged" in first["hint"]
    assert "\n" not in first["hint"]
    second = _submit(context)
    assert second["refusals_left"] == 0
    assert "No refusal left" in second["hint"]


def test_a_refusal_hint_still_names_the_too_empty_column_fix():
    """The hint of a refused too-empty submit keeps the advice for the column it names."""
    result = _submit(_context(_TOO_EMPTY))
    assert result["refusals_left"] == 1
    assert "add" in result["hint"].lower()


def test_too_empty_main_hint_says_skills_do_not_fill_it_and_names_bullets_and_projects():
    """The main-column too_empty hint warns that skills shrink the body and names what fills it."""
    strict = FitRange(min_body_size=1.0, max_blank_main=-1.0, max_blank_side=-1.0)
    result = _call("render_draft", {"decision": SHORT}, _context(strict))
    assert "skills" in result["hint"].lower()
    assert "body" in result["hint"].lower()
    assert "bullets" in result["hint"].lower()
    assert "projects" in result["hint"].lower()


def test_too_empty_side_hint_is_unchanged():
    """The side-column too_empty hint still asks to add content to the side column."""
    from autoresume.agents.tools import _hint

    assert _hint(1, "too_empty", "side") == (
        "The side column has too much blank: add content to the side column."
    )


def test_max_refusals_defaults_to_two_and_refusals_to_zero():
    """A fresh context has refusals 0 and max_refusals 2."""
    context = _context()
    assert context.refusals == 0
    assert context.max_refusals == 2


def test_three_out_of_range_submissions_in_a_row_refuse_twice_then_accept_with_a_flag():
    """Two refusals, then the third out-of-range submission is accepted flagged cramped."""
    context = _context(_CRAMPED)
    results = [_submit(context) for _ in range(3)]
    assert [r["status"] for r in results] == ["refused", "refused", "accepted"]
    assert results[2]["flag"] == "cramped"
    assert context.refusals == 2


def test_the_flag_of_a_forced_acceptance_is_the_too_empty_verdict():
    """After the budget is spent a too-empty page is accepted with flag too_empty."""
    context = _context(_TOO_EMPTY)
    context.refusals = context.max_refusals
    result = _submit(context)
    assert (result["status"], result["flag"]) == ("accepted", "too_empty")


def test_max_refusals_comes_from_the_context():
    """With max_refusals 0 the first out-of-range submission is accepted with its flag."""
    context = _context(_CRAMPED)
    context.max_refusals = 0
    result = _submit(context)
    assert (result["status"], result["flag"]) == ("accepted", "cramped")


def test_an_invalid_decision_does_not_use_up_the_refusal_budget():
    """Validation errors are not refusals: the count stays where it was."""
    context = _context(_CRAMPED)
    _submit(context, {"id": "d", "extends": "nope"})
    assert context.refusals == 0


def test_each_context_starts_at_zero_refusals_whatever_a_previous_run_did():
    """Refusals live in the context: a new context is not affected by an earlier run."""
    first = _context(_CRAMPED)
    _submit(first)
    _submit(first)
    second = _context(_CRAMPED)
    assert second.refusals == 0
    assert _submit(second)["status"] == "refused"
    assert second.refusals == 1


def test_a_refused_two_page_decision_does_not_use_up_the_refusal_budget():
    """2+ pages are always refused and never count toward `refusals`."""
    context = _context(_LOOSE, render=True)
    result = _submit(context, _overflow())
    assert result["verdict"] == "overflow"
    assert context.refusals == 0


def _context_with_new_bullets(ids: list[str]) -> ToolContext:
    """The developer context, with one bank bullet per id so a decision can add them."""
    context = _context()
    data = context.bank.model_dump(mode="json")
    data["projects"][0]["bullets"] += [
        {"id": i, "tags": [], "text": {"fr": "x", "en": "x"}} for i in ids
    ]
    return ToolContext(bank=Bank.model_validate(data), base=context.base, fit_range=FitRange())


def test_check_drift_reports_net_growth_and_its_limit_over_the_growth_limit():
    ids = ["g1", "g2", "g3"]
    context = _context_with_new_bullets(ids)
    decision = {**SHORT, "bullets": {"add": ids, "remove": []}}
    result = _call("check_drift", {"decision": decision}, context)
    assert "error" not in result
    assert (result["drift"], result["growth"], result["growth_limit"]) == (
        3,
        3,
        BULLET_GROWTH_LIMIT,
    )
    assert result["drift"] <= MAX_BULLET_SWAPS
    assert result["over_limit"] is True


@pytest.mark.parametrize("ids", [["g1"], ["g1", "g2"]])
def test_check_drift_at_or_under_the_growth_limit_is_not_over_limit(ids):
    context = _context_with_new_bullets(ids)
    decision = {**SHORT, "bullets": {"add": ids, "remove": []}}
    result = _call("check_drift", {"decision": decision}, context)
    assert result["growth"] == len(ids)
    assert result["over_limit"] is False


def test_check_drift_and_the_decision_validator_reject_the_same_growth():
    ids = ["g1", "g2", "g3"]
    context = _context_with_new_bullets(ids)
    decision = {**SHORT, "bullets": {"add": ids, "remove": []}}
    assert _call("check_drift", {"decision": decision}, context)["over_limit"] is True
    with pytest.raises(ValueError, match="exceeding base"):
        TailoringDecision.model_validate(
            decision,
            context={"bank": context.bank, "archetypes": {context.base.id: context.base}},
        )


def test_check_drift_growth_nets_removals_against_additions():
    ids = ["g1", "g2", "g3"]
    context = _context_with_new_bullets(ids)
    decision = {**SHORT, "bullets": {"add": ids, "remove": ["acme-script"]}}
    result = _call("check_drift", {"decision": decision}, context)
    assert (result["growth"], result["over_limit"]) == (2, False)


def test_check_drift_growth_reaches_the_limit_through_removals_too():
    ids = ["g1", "g2", "g3", "g4"]
    context = _context_with_new_bullets(ids)
    decision = {**SHORT, "bullets": {"add": ids, "remove": ["acme-script"]}}
    result = _call("check_drift", {"decision": decision}, context)
    assert (result["growth"], result["over_limit"]) == (3, True)


def test_check_drift_counts_a_repeated_id_in_a_plain_list_like_the_validator():
    context = _context_with_new_bullets(["g1", "g2"])
    decision = {**SHORT, "bullets": ["acme-script", "acme-team", "g1", "g1", "g2"]}
    result = _call("check_drift", {"decision": decision}, context)
    assert "error" not in result
    assert (result["drift"], result["growth"], result["over_limit"]) == (2, 3, True)
    with pytest.raises(ValueError, match="exceeding base"):
        TailoringDecision.model_validate(
            decision,
            context={"bank": context.bank, "archetypes": {context.base.id: context.base}},
        )


def test_a_repeated_render_returns_the_earlier_result_with_a_note():
    """Same decision, keys in another order: the earlier result comes back with a note."""
    context = _context()
    first = _call("render_draft", {"decision": SHORT}, context)
    reordered = {"extends": "developer", "id": "d"}
    second = _call("render_draft", {"decision": reordered}, context)
    assert "note" not in first
    assert "already rendered" in second["note"]
    assert {k: v for k, v in second.items() if k != "note"} == first


def test_a_decision_differing_by_one_id_is_rendered_normally():
    context = _context()
    _call("render_draft", {"decision": SHORT}, context)
    result = _call("render_draft", {"decision": {"id": "e", "extends": "developer"}}, context)
    assert "error" not in result
    assert "note" not in result


def _count_renders(monkeypatch) -> list[int]:
    """Replace the Typst render with a counter; returns the list whose length is the call count."""
    calls: list[int] = []

    def fake(*args, **kwargs):
        calls.append(1)
        return SimpleNamespace(pages=1, body_size=10.0, blank_main=0.02, blank_side=0.03)

    monkeypatch.setattr("autoresume.agents.tools.render_decision_report", fake)
    return calls


def test_a_repeat_does_not_render_again_and_a_one_id_difference_does(monkeypatch):
    calls = _count_renders(monkeypatch)
    context = _context()
    _call("render_draft", {"decision": SHORT}, context)
    _call("render_draft", {"decision": SHORT}, context)
    assert len(calls) == 1
    _call("render_draft", {"decision": {"id": "e", "extends": "developer"}}, context)
    assert len(calls) == 2


def test_an_invalid_decision_is_an_error_both_times_with_no_note():
    context = _context()
    bad = {**SHORT, "bullets": {"add": ["no-such-bullet"], "remove": []}}
    first = _call("render_draft", {"decision": bad}, context)
    second = _call("render_draft", {"decision": bad}, context)
    for result in (first, second):
        assert "error" in result
        assert "note" not in result


def test_a_nested_dict_in_another_key_order_is_the_same_decision(monkeypatch):
    calls = _count_renders(monkeypatch)
    context = _context()
    first = {**SHORT, "bullets": {"add": [], "remove": []}}
    reordered = {"bullets": {"remove": [], "add": []}, "id": "d", "extends": "developer"}
    _call("render_draft", {"decision": first}, context)
    second = _call("render_draft", {"decision": reordered}, context)
    assert len(calls) == 1
    assert "already rendered" in second["note"]
