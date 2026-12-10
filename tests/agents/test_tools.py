"""Tests for the read-only tools of the tailoring loop (P2.S3).

Goal: The functions the model may call to look around (search the bank, render a draft and report
its fit, check drift), their argument schemas, their OpenAI-format definitions and a dispatcher,
so the loop you write only routes calls and results.

Interface assumed (the task does not name it): `autoresume.agents.tools` exposes
`ToolContext(bank=, base=, fit_range=, lang="en")` (`base` is the base Archetype), `tool_specs()`,
`TOOL_DESCRIPTIONS` and `run_tool(name, arguments, context)` where `arguments` is the JSON string
the model sends. `render_draft` and `check_drift` take `{"decision": {...TailoringDecision...}}`.
Result keys: search_bank -> `matches` (list of `{id, text}`); render_draft -> `pages`,
`body_size`, `blank_main`, `blank_side`, `status`, `column`, `hint`; check_drift -> `added`,
`removed`, `drift`, `limit`; failures -> `{"error": str}`.
"""

import json
from pathlib import Path

import pytest

from autoresume.agents.decision import MAX_BULLET_SWAPS
from autoresume.agents.tools import TOOL_DESCRIPTIONS, ToolContext, run_tool, tool_specs
from autoresume.bank import Bank, load_bank
from autoresume.render.fit import FitRange

FIXTURES = Path(__file__).parent.parent / "fixtures"
NAMES = {"search_bank", "render_draft", "check_drift"}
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


# search_bank


def test_search_python_matches_bullets_and_skill_by_tag_and_text():
    result = _call("search_bank", {"query": "python"}, _context())
    assert _ids(result) == ["acme-script", "python", "toy-bullet"]


def test_search_is_case_insensitive():
    result = _call("search_bank", {"query": "PyThOn"}, _context())
    assert _ids(result) == ["acme-script", "python", "toy-bullet"]


def test_search_matches_a_substring_of_the_text():
    result = _call("search_bank", {"query": "colleagues"}, _context())
    assert _ids(result) == ["acme-team"]


def test_search_matches_a_skill_label_and_a_bullet_tag():
    result = _call("search_bank", {"query": "teamwork"}, _context())
    assert _ids(result) == ["acme-team", "teamwork"]


def test_search_returns_the_text_of_each_match():
    result = _call("search_bank", {"query": "demo game"}, _context())
    assert [m["id"] for m in result["matches"]] == ["toy-bullet"]
    assert "demo game" in result["matches"][0]["text"]


def test_search_without_match_returns_an_empty_list():
    assert _call("search_bank", {"query": "zzzz-nothing"}, _context())["matches"] == []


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
        ("search_bank", {}, "query"),
        ("search_bank", {"query": 3}, "query"),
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
    result = _call("submit_decision", {}, _context())
    assert "submit_decision" in result["error"]


def test_results_are_json_serialisable():
    json.dumps(_call("search_bank", {"query": "python"}, _context()))
    json.dumps(_call("check_drift", {"decision": SHORT}, _context()))


# specs


def test_descriptions_cover_the_three_tools_as_todo_placeholders():
    assert set(TOOL_DESCRIPTIONS) == NAMES
    assert all("TODO(PA)" in text for text in TOOL_DESCRIPTIONS.values())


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
    assert params["search_bank"]["required"] == ["query"]
    assert "query" in params["search_bank"]["properties"]
    for name in ("render_draft", "check_drift"):
        assert "decision" in params[name]["properties"]


def test_render_draft_of_an_overflowing_draft_is_an_overflow_with_a_page_count_hint():
    decision = json.loads((FIXTURES / "render" / "overflow.json").read_text())
    result = _call("render_draft", {"decision": decision}, _context(render=True))
    assert "error" not in result
    assert result["pages"] >= 2
    assert (result["status"], result["column"]) == ("overflow", None)
    assert str(result["pages"]) in result["hint"]
    assert "remove" in result["hint"].lower()
    assert "\n" not in result["hint"]


def _ml_context() -> ToolContext:
    """The fake bank plus a skill `ml` (id differs from its label) tagging a new bullet."""
    context = _context()
    data = context.bank.model_dump(mode="json")
    data["skills"].append(
        {
            "id": "ml",
            "label": {"fr": "Apprentissage automatique", "en": "Machine learning"},
            "category": "ai",
        }
    )
    data["projects"][0]["bullets"].append(
        {
            "id": "toy-ml",
            "tags": ["ml"],
            "text": {"fr": "Entraîné un modèle.", "en": "Trained a model."},
        }
    )
    return ToolContext(bank=Bank.model_validate(data), base=context.base, fit_range=FitRange())


def test_search_matches_french_text_in_an_english_context_and_returns_english_text():
    result = _call("search_bank", {"query": "collègues"}, _context())
    assert [(m["id"], m["text"]) for m in result["matches"]] == [
        ("acme-team", "Worked with three colleagues on an internal redesign.")
    ]


def test_search_matches_the_french_label_of_a_skill():
    result = _call("search_bank", {"query": "travail en équipe"}, _context())
    assert _ids(result) == ["acme-team", "teamwork"]
    assert {m["text"] for m in result["matches"] if m["id"] == "teamwork"} == {"Teamwork"}


@pytest.mark.parametrize("query", ["machine learning", "apprentissage automatique"])
def test_search_finds_bullets_through_the_label_of_their_tag_skill(query):
    result = _call("search_bank", {"query": query}, _ml_context())
    assert _ids(result) == ["ml", "toy-ml"]


def test_empty_query_returns_an_error_dict():
    assert "error" in _call("search_bank", {"query": ""}, _context())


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


@pytest.mark.parametrize("query", ["", " ", "  \t\n"])
def test_blank_query_returns_an_error_dict(query):
    result = _call("search_bank", {"query": query}, _context())
    assert "query" in result["error"]


def test_search_ignores_whitespace_around_the_query():
    padded = _call("search_bank", {"query": "  python "}, _context())
    assert _ids(padded) == ["acme-script", "python", "toy-bullet"]


def test_an_unexpected_failure_is_logged_and_returned_as_an_error(monkeypatch, caplog):
    def boom(*args, **kwargs):
        raise RuntimeError("typst exploded")

    monkeypatch.setattr("autoresume.agents.tools.render_decision_report", boom)
    result = _call("render_draft", {"decision": SHORT}, _context())
    assert "typst exploded" in result["error"]
    assert "RuntimeError" in result["error"]
    assert "typst exploded" in caplog.text
