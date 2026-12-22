"""Tests for the tailoring decision model.

Contract: `TailoringDecision.model_validate(data, context={"bank": bank, "archetypes": archetypes})`
raises a pydantic `ValidationError` naming the offending id when the decision references an id
missing from the bank, names a missing base, or drifts more than `MAX_BULLET_SWAPS` bullets from
the base. A valid decision exposes `resolved(archetypes)`.
"""

from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from autoresume.agents import loop, tailor
from autoresume.agents.decision import MAX_BULLET_SWAPS, TailoringDecision
from autoresume.bank import Archetype, Bank, load_bank

FIXTURES = Path(__file__).parent.parent / "fixtures" / "bank"
ALL_IDS = [f"b{i}" for i in range(16)]
BASE_IDS = ALL_IDS[:8]


def _bullet(id_: str) -> dict[str, Any]:
    return {"id": id_, "tags": ["python"], "text": {"fr": "Un.", "en": "One."}}


def _big_bank() -> Bank:
    """A bank with 16 bullets (b0..b15), one skill and one project, to exceed the drift cap."""
    return Bank.model_validate(
        {
            "profile": {"name": "Test Person"},
            "skills": [
                {"id": "python", "label": {"fr": "Python", "en": "Python"}, "category": "l"}
            ],
            "education": [],
            "experiences": [
                {
                    "id": "job",
                    "org": "Acme",
                    "role": {"fr": "Dev", "en": "Dev"},
                    "start": "2022-01-01",
                    "bullets": [_bullet(i) for i in ALL_IDS[:6]],
                }
            ],
            "projects": [
                {"id": "proj", "name": "Proj", "bullets": [_bullet(i) for i in ALL_IDS[6:]]}
            ],
        }
    )


def _base() -> Archetype:
    return Archetype(
        id="base",
        description="Base.",
        headline={"fr": "Dev", "en": "Dev"},
        skills_order=["python"],
        bullets=BASE_IDS,
        projects=["proj"],
        signals=["python"],
        profile_links=["github"],
    )


def _validate(data: dict[str, Any]) -> TailoringDecision:
    context = {"bank": _big_bank(), "archetypes": {"base": _base()}}
    payload = {"id": "job-1", "extends": "base", **data}
    return TailoringDecision.model_validate(payload, context=context)


def test_unknown_bullet_in_add_is_rejected() -> None:
    """An id in `bullets.add` that is not in the bank raises, naming the id."""
    with pytest.raises(ValidationError, match="ghost-bullet"):
        _validate({"bullets": {"add": ["ghost-bullet"]}})


def test_removed_bullet_outside_base_is_rejected() -> None:
    """A `remove` id that is not in the resolved base raises, naming the id."""
    with pytest.raises(ValidationError, match="b10"):
        _validate({"bullets": {"remove": ["b10"]}})  # in the bank, not in the base


def test_unknown_skill_is_rejected() -> None:
    """An id in `skills_order` that is not a bank skill raises, naming the id."""
    with pytest.raises(ValidationError, match="ghost-skill"):
        _validate({"skills_order": ["python", "ghost-skill"]})


def test_unknown_project_is_rejected() -> None:
    """An id in `projects` that is not a bank project raises, naming the id."""
    with pytest.raises(ValidationError, match="ghost-project"):
        _validate({"projects": ["ghost-project"]})


def test_missing_extends_is_rejected() -> None:
    """A decision without `extends` (a root archetype) raises."""
    context = {"bank": _big_bank(), "archetypes": {"base": _base()}}
    with pytest.raises(ValidationError, match="extends is not set"):
        TailoringDecision.model_validate(_base().model_dump() | {"id": "job-1"}, context=context)


def test_unknown_extends_is_rejected() -> None:
    """An `extends` naming no loaded archetype raises, naming it."""
    with pytest.raises(ValidationError, match="no-such-base"):
        _validate({"extends": "no-such-base"})


def test_more_swaps_than_the_cap_is_rejected() -> None:
    """Replacing more bullets than MAX_BULLET_SWAPS raises."""
    n = MAX_BULLET_SWAPS + 1
    swaps = {"add": ALL_IDS[8 : 8 + n], "remove": BASE_IDS[:n]}
    assert len(swaps["add"]) == n
    with pytest.raises(ValidationError, match="exceeds MAX_BULLET_SWAPS"):
        _validate({"bullets": swaps})


def test_plain_list_swapping_more_than_the_cap_is_rejected() -> None:
    """A plain `bullets` list replacing more than MAX_BULLET_SWAPS base bullets raises."""
    n = MAX_BULLET_SWAPS + 1
    bullets = BASE_IDS[n:] + ALL_IDS[8 : 8 + n]
    assert len(bullets) == len(BASE_IDS)
    with pytest.raises(ValidationError, match="exceeds MAX_BULLET_SWAPS"):
        _validate({"bullets": bullets})


def test_too_many_additions_for_one_page_is_rejected() -> None:
    """Adding three bullets without removing any (within the cap) exceeds base + 2 and raises."""
    with pytest.raises(ValidationError, match=r"exceeding base \+ 2"):
        _validate({"bullets": {"add": ALL_IDS[8:11]}})


def test_swaps_at_the_cap_are_accepted() -> None:
    """Exactly MAX_BULLET_SWAPS swaps is accepted and resolved."""
    swaps = {"add": ALL_IDS[8 : 8 + MAX_BULLET_SWAPS], "remove": BASE_IDS[:MAX_BULLET_SWAPS]}
    assert len(swaps["add"]) == MAX_BULLET_SWAPS
    decision = _validate({"bullets": swaps})
    resolved = decision.resolved({"base": _base()})
    assert set(resolved.bullets or []) == set(BASE_IDS[MAX_BULLET_SWAPS:]) | set(swaps["add"])


def test_valid_decision_from_the_fake_bank_is_accepted() -> None:
    """A one-swap variant of the fixture `developer` archetype is accepted and resolved."""
    bank, archetypes = load_bank(FIXTURES)
    data = {
        "id": "job-1",
        "extends": "developer",
        "bullets": {"add": ["toy-bullet"], "remove": ["acme-team"]},
    }
    decision = TailoringDecision.model_validate(
        data, context={"bank": bank, "archetypes": archetypes}
    )
    resolved = decision.resolved(archetypes)
    assert resolved.extends == "developer"
    assert set(resolved.bullets or []) == {"acme-script", "toy-bullet"}


def test_decision_setting_headline_is_rejected() -> None:
    """A decision that sets `headline` raises, naming the field (inherited from the base)."""
    with pytest.raises(ValidationError, match="headline"):
        _validate({"headline": {"fr": "Inventé", "en": "Made up"}})


def test_decision_setting_description_is_rejected() -> None:
    """A decision that sets `description` raises, naming the field."""
    with pytest.raises(ValidationError, match="description"):
        _validate({"description": "Invented description."})


def test_decision_setting_signals_as_a_list_is_rejected() -> None:
    """A decision that sets `signals` as a plain list raises, naming the field."""
    with pytest.raises(ValidationError, match="signals"):
        _validate({"signals": ["invented"]})


def test_decision_setting_signals_as_a_delta_is_rejected() -> None:
    """A decision that sets `signals` as an `{add, remove}` delta raises, naming the field."""
    with pytest.raises(ValidationError, match="signals"):
        _validate({"signals": {"add": ["invented"], "remove": ["python"]}})


def test_valid_decision_inherits_headline_description_and_signals() -> None:
    """A bullets-only decision resolves with the base headline, description and signals."""
    decision = _validate({"bullets": {"add": ["b8"], "remove": ["b0"]}})
    resolved = decision.resolved({"base": _base()})
    base = _base()
    assert resolved.headline == base.headline
    assert resolved.description == base.description
    assert resolved.signals == base.signals


def test_decision_setting_summary_is_rejected() -> None:
    """A decision that sets `summary` raises, naming the field (inherited from the base)."""
    with pytest.raises(ValidationError, match="summary"):
        _validate({"summary": {"fr": "Inventé", "en": "Made up"}})


def test_valid_decision_inherits_the_base_summary() -> None:
    """A bullets-only decision resolves with the base summary."""
    base = _base().model_copy(update={"summary": {"fr": "Résumé", "en": "Summary"}})
    context = {"bank": _big_bank(), "archetypes": {"base": base}}
    decision = TailoringDecision.model_validate(
        {"id": "job-1", "extends": "base", "bullets": {"add": ["b8"], "remove": ["b0"]}},
        context=context,
    )
    assert decision.resolved({"base": base}).summary == base.summary


def _base_without_project() -> Archetype:
    return _base().model_copy(update={"projects": []})


def _validate_empty_project(data: dict[str, Any]) -> TailoringDecision:
    context = {"bank": _big_bank(), "archetypes": {"base": _base_without_project()}}
    return TailoringDecision.model_validate(
        {"id": "job-1", "extends": "base", **data}, context=context
    )


def test_project_added_without_its_bullets_is_rejected() -> None:
    """Adding a project none of whose bullets are listed raises, naming it and `bullets.add`."""
    with pytest.raises(ValidationError, match=r"project 'proj'.*at least one.*bullets\.add.*b9"):
        _validate_empty_project({"projects": ["proj"], "bullets": {"remove": ["b6", "b7"]}})


def test_project_added_with_a_bullet_is_accepted() -> None:
    """Adding a project together with one of its bullets validates."""
    decision = _validate_empty_project(
        {"projects": ["proj"], "bullets": {"remove": ["b6", "b7"], "add": ["b9"]}}
    )
    assert decision.resolved({"base": _base_without_project()}).projects == ["proj"]


def test_base_projects_with_bullets_stay_valid() -> None:
    """A decision that leaves the archetype's own projects (with bullets) unchanged validates."""
    assert _validate({}).resolved({"base": _base()}).projects == ["proj"]


def test_both_system_prompts_say_a_project_needs_bullets() -> None:
    """The loop and single-call prompts tell the model a project shows only its listed bullets."""
    for prompt in (loop._SYSTEM_PROMPT, tailor._SYSTEM_PROMPT):
        assert "A project shows only the bullets listed in" in prompt
        assert "`bullets.add`" in prompt
