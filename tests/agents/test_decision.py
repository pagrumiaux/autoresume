"""Tests for the tailoring decision model (P1.S5, to be made green by P1.S6).

Contract: `TailoringDecision.model_validate(data, context={"bank": bank, "archetypes": archetypes})`
raises a pydantic `ValidationError` naming the offending id when the decision references an id
missing from the bank, names a missing base, or drifts more than `MAX_BULLET_SWAPS` bullets from
the base. A valid decision exposes `resolved(archetypes)`. See
docs/decisions/2026-12-01-tailoring-decision.md.
"""

from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from autoresume.agents.decision import MAX_BULLET_SWAPS, TailoringDecision
from autoresume.bank import Archetype, Bank, load_bank

FIXTURES = Path(__file__).parent.parent / "fixtures" / "bank"
ALL_IDS = [f"b{i}" for i in range(12)]
BASE_IDS = ALL_IDS[:8]


def _bullet(id_: str) -> dict[str, Any]:
    return {"id": id_, "tags": ["python"], "text": {"fr": "Un.", "en": "One."}}


def _big_bank() -> Bank:
    """A bank with 12 bullets (b0..b11), one skill and one project, to exceed the drift cap."""
    return Bank.model_validate(
        {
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
    )


def _validate(data: dict[str, Any]) -> TailoringDecision:
    context = {"bank": _big_bank(), "archetypes": {"base": _base()}}
    payload = {"id": "job-1", "extends": "base", **data}
    return TailoringDecision.model_validate(payload, context=context)


@pytest.mark.xfail(strict=True)
def test_unknown_bullet_in_add_is_rejected() -> None:
    """An id in `bullets.add` that is not in the bank raises, naming the id."""
    with pytest.raises(ValidationError, match="ghost-bullet"):
        _validate({"bullets": {"add": ["ghost-bullet"]}})


@pytest.mark.xfail(strict=True)
def test_removed_bullet_outside_base_is_rejected() -> None:
    """A `remove` id that is not in the resolved base raises, naming the id."""
    with pytest.raises(ValidationError, match="b10"):
        _validate({"bullets": {"remove": ["b10"]}})  # in the bank, not in the base


@pytest.mark.xfail(strict=True)
def test_unknown_skill_is_rejected() -> None:
    """An id in `skills_order` that is not a bank skill raises, naming the id."""
    with pytest.raises(ValidationError, match="ghost-skill"):
        _validate({"skills_order": ["python", "ghost-skill"]})


@pytest.mark.xfail(strict=True)
def test_unknown_project_is_rejected() -> None:
    """An id in `projects` that is not a bank project raises, naming the id."""
    with pytest.raises(ValidationError, match="ghost-project"):
        _validate({"projects": ["ghost-project"]})


@pytest.mark.xfail(strict=True)
def test_missing_extends_is_rejected() -> None:
    """A decision without `extends` (a root archetype) raises."""
    context = {"bank": _big_bank(), "archetypes": {"base": _base()}}
    with pytest.raises(ValidationError):
        TailoringDecision.model_validate(_base().model_dump() | {"id": "job-1"}, context=context)


@pytest.mark.xfail(strict=True)
def test_unknown_extends_is_rejected() -> None:
    """An `extends` naming no loaded archetype raises, naming it."""
    with pytest.raises(ValidationError, match="no-such-base"):
        _validate({"extends": "no-such-base"})


@pytest.mark.xfail(strict=True)
def test_more_swaps_than_the_cap_is_rejected() -> None:
    """Replacing more bullets than MAX_BULLET_SWAPS raises."""
    n = MAX_BULLET_SWAPS + 1
    swaps = {"add": ALL_IDS[8 : 8 + n], "remove": BASE_IDS[:n]}
    with pytest.raises(ValidationError):
        _validate({"bullets": swaps})


@pytest.mark.xfail(strict=True)
def test_too_many_additions_for_one_page_is_rejected() -> None:
    """Adding three bullets without removing any (within the cap) exceeds base + 2 and raises."""
    with pytest.raises(ValidationError):
        _validate({"bullets": {"add": ALL_IDS[8:11]}})


@pytest.mark.xfail(strict=True)
def test_swaps_at_the_cap_are_accepted() -> None:
    """Exactly MAX_BULLET_SWAPS swaps is accepted and resolved."""
    swaps = {"add": ALL_IDS[8 : 8 + MAX_BULLET_SWAPS], "remove": BASE_IDS[:MAX_BULLET_SWAPS]}
    decision = _validate({"bullets": swaps})
    resolved = decision.resolved({"base": _base()})
    assert set(resolved.bullets or []) == set(BASE_IDS[MAX_BULLET_SWAPS:]) | set(swaps["add"])


@pytest.mark.xfail(strict=True)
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
