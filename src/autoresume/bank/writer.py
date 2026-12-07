"""Bank YAML writer: saves a confirmed interview draft into `bank.yaml`.

The file is edited with ruamel.yaml's round-trip mode so other entries and comments are kept. If
the result does not load, the original bytes are put back and the error is raised.
"""

from pathlib import Path
from typing import TYPE_CHECKING, Any

from pydantic import BaseModel
from ruamel.yaml import YAML

from autoresume.bank.loader import load_bank
from autoresume.bank.schema import Bullet

if TYPE_CHECKING:
    from autoresume.agents.interview import Draft


def write_draft(bank_dir: Path, draft: "Draft") -> None:
    """Write `draft` into `bank_dir/bank.yaml`, keeping everything else and its comments.

    A new experience or project is appended to its list, new bullets go at the end of the
    `bullets` of their parent, and new skills are appended to `skills`. The result is checked with
    `load_bank`; if that fails the file is restored byte for byte and the error is re-raised.
    """
    bank_file = Path(bank_dir) / "bank.yaml"
    original = bank_file.read_bytes()
    yaml = YAML()  # round-trip mode keeps comments
    yaml.preserve_quotes = True
    yaml.width = 4096
    yaml.indent(mapping=2, sequence=4, offset=2)
    data = yaml.load(original.decode("utf-8"))

    try:
        _apply(data, draft)
        with bank_file.open("w", encoding="utf-8", newline="") as out:
            yaml.dump(data, out)
        load_bank(Path(bank_dir))
    except BaseException:
        bank_file.write_bytes(original)
        raise


def _plain(model: BaseModel) -> dict[str, Any]:
    """Dump a model to plain YAML-ready data; dates stay dates so they are written unquoted."""
    return model.model_dump(exclude_none=True)


def _apply(data: Any, draft: "Draft") -> None:
    """Insert the draft into the parsed YAML tree."""
    for skill in draft.new_skills:
        data["skills"].append(_plain(skill))
    entry = draft.entry
    if isinstance(entry, list):
        parent = next(
            e
            for key in ("experiences", "projects")
            for e in data[key]
            if e["id"] == draft.parent_id
        )
        for bullet in entry:
            assert isinstance(bullet, Bullet)
            parent["bullets"].append(_plain(bullet))
        return
    key = "experiences" if hasattr(entry, "org") else "projects"
    data[key].append(_plain(entry))
