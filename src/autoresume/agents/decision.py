"""The tailoring decision: what the model returns for one job description.

A variant `Archetype` whose `extends` names a base archetype, with `ListDelta` for the lists.
"""

from typing import Self

from pydantic import ValidationInfo, model_validator

from autoresume.bank.loader import merge_archetype
from autoresume.bank.schema import Archetype, Bank, ListDelta, referenced_ids

# Starting value, to tune with evals. Lives here (config), never in the model's JSON.
MAX_BULLET_SWAPS = 5


class TailoringDecision(Archetype):
    """A variant archetype proposed by the model, checked against the bank.

    TODO(PA): implement. Expected behaviour, validated with
    `TailoringDecision.model_validate(data, context={"bank": bank, "archetypes": archetypes})`
    where `bank` is a `Bank` and `archetypes` the dict returned by `load_bank`:

    - `extends` must be set and name an archetype in `archetypes`;
    - every id in `bullets` (including `add`), `skills_order` and `projects` exists in the bank;
    - every id in a `remove` delta is in the resolved base archetype's bullets;
    - drift = `max(len(added), len(removed))` of the resolved bullet list against the base's;
      it must be `<= MAX_BULLET_SWAPS`, and the resolved list must stay within
      `len(base) + 2` bullets (one page);
    - `headline`, `summary`, `description` and `signals` must be unset (any value, plain list or
      `ListDelta`): they always come from the base archetype;
    - every failure raises a pydantic `ValidationError` whose message names the offending id.

    `resolved(archetypes)` returns the resolved `Archetype` (every field set, no `ListDelta`).
    """

    def _extends_is_set(self) -> bool:
        return self.extends is not None

    def _check_no_free_text(self) -> None:
        """headline, summary, description, signals are never set: inherited from the base."""
        set_fields = [
            name
            for name in ("headline", "summary", "description", "signals")
            if getattr(self, name) is not None
        ]
        if set_fields:
            raise ValueError(f"{set_fields!r} must not be set: inherited from the base archetype")

    def _check_remove_in_base(self, archetypes: dict[str, Archetype]) -> None:
        """Every id in a remove delta is in the resolved base archetype's bullets."""
        if self.bullets is None or not isinstance(self.bullets, ListDelta):
            return
        base_archetype = archetypes[self.extends]
        if base_archetype.bullets is None:
            raise ValueError("base archetype has no bullets to remove from")
        base_bullets = referenced_ids(base_archetype.bullets)
        non_existing = []
        for id_ in self.bullets.remove:
            if id_ not in base_bullets:
                non_existing.append(id_)
        if non_existing:
            raise ValueError(f"remove delta references unknown ids: {non_existing!r}")

    def _check_drift(self, archetypes: dict[str, Archetype]) -> None:
        """Drift = max(len(added), len(removed)) of the resolved bullet list against the base's.

        It must be <= MAX_BULLET_SWAPS, and the resolved list must stay within len(base) + 2 bullets
        (one page).
        """
        if self.bullets is None:
            return

        base_archetype = archetypes[self.extends]
        resolved_archetype = self.resolved(archetypes)

        # check drift against the base archetype
        base_bullets = referenced_ids(base_archetype.bullets)
        resolved_bullets = referenced_ids(resolved_archetype.bullets)
        added = set(resolved_bullets) - set(base_bullets)
        removed = set(base_bullets) - set(resolved_bullets)
        drift = max(len(added), len(removed))
        if drift > MAX_BULLET_SWAPS:
            raise ValueError(
                f"drift {drift} exceeds MAX_BULLET_SWAPS {MAX_BULLET_SWAPS}: "
                f"added {sorted(added)}, removed {sorted(removed)}"
            )

        # check that the resolved list stays within len(base) + 2 bullets (one page)
        if len(resolved_bullets) > len(base_bullets) + 2:
            raise ValueError(
                f"resolved bullet list has {len(resolved_bullets)} bullets, "
                f"exceeding base + 2 = {len(base_bullets) + 2}"
            )

    def _check_projects_show_bullets(self, bank: Bank, archetypes: dict[str, Archetype]) -> None:
        """Every resolved project has at least one of its bullets in the resolved bullet list."""
        resolved = self.resolved(archetypes)
        shown = set(referenced_ids(resolved.bullets))
        projects = {p.id: p for p in bank.projects}
        for project_id in resolved.projects or []:
            project = projects[project_id]
            if not shown & {b.id for b in project.bullets}:
                raise ValueError(
                    f"project {project_id!r} has none of its bullets in the resolved bullet "
                    f"list, so it would show an empty heading: add at least one of its "
                    f"bullet ids in `bullets.add`: {[b.id for b in project.bullets]}"
                )

    @model_validator(mode="after")
    def _check_archetype_variant(self, info: ValidationInfo) -> Self:
        if info.context is None:
            raise ValueError("context must include 'bank' and 'archetypes'")
        else:
            bank = info.context.get("bank")
            archetypes = info.context.get("archetypes")
        if bank is None or archetypes is None:
            raise ValueError("context must include 'bank' and 'archetypes'")

        # extends is set and name an archetype in `archetypes`
        if self._extends_is_set():
            if self.extends not in archetypes:
                raise ValueError(f"extends unknown archetype {self.extends!r}")
        else:
            raise ValueError("extends is not set")

        # headline, summary, description and signals are inherited from the base
        self._check_no_free_text()

        # every id in bullets (including add), skills_order and projects exists in the bank
        bank.check_archetype(self)

        # every id in a remove delta is in the resolved base archetype's bullets
        self._check_remove_in_base(archetypes)

        # check drift against the base archetype
        self._check_drift(archetypes)

        # a project must show at least one bullet
        self._check_projects_show_bullets(bank, archetypes)

        # return self to allow chaining validators
        return self

    def resolved(self, archetypes: dict[str, Archetype]) -> Archetype:
        """Return this decision with inheritance applied."""
        if self.extends is None:
            raise ValueError("cannot resolve a root archetype (no extends)")
        base = archetypes[self.extends]
        return merge_archetype(self, base)
