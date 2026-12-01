"""The tailoring decision: what the model returns for one job description.

Shape chosen in P1.S4 (docs/decisions/2026-12-01-tailoring-decision.md): a variant
`Archetype` whose `extends` names a base archetype, with `ListDelta` for the lists.
"""

from autoresume.bank.schema import Archetype

# Starting value, to tune with evals. Lives here (config), never in the model's JSON.
MAX_BULLET_SWAPS = 5


class TailoringDecision(Archetype):
    """A variant archetype proposed by the model, checked against the bank.

    TODO(PA): implement in P1.S6. Expected behaviour, validated with
    `TailoringDecision.model_validate(data, context={"bank": bank, "archetypes": archetypes})`
    where `bank` is a `Bank` and `archetypes` the dict returned by `load_bank`:

    - `extends` must be set and name an archetype in `archetypes`;
    - every id in `bullets` (including `add`), `skills_order` and `projects` exists in the bank;
    - every id in a `remove` delta is in the resolved base archetype's bullets;
    - drift = `max(len(added), len(removed))` of the resolved bullet list against the base's;
      it must be `<= MAX_BULLET_SWAPS`, and the resolved list must stay within
      `len(base) + 2` bullets (one page);
    - every failure raises a pydantic `ValidationError` whose message names the offending id.

    `resolved(archetypes)` returns the resolved `Archetype` (every field set, no `ListDelta`).
    """

    def resolved(self, archetypes: dict[str, Archetype]) -> Archetype:
        """Return this decision with inheritance applied. TODO(PA)."""
        raise NotImplementedError("TODO(PA)")
