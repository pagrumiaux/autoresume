"""Optional interview areas file: the "lens" the add-experience interview looks through.

`<data_dir>/interview_areas.yaml` is a YAML list of non-empty strings. The caller loads it and
passes the result to `next_question` as `areas`; None means "use the built-in default".
Every failure is raised as `InterviewAreasError` with a message that starts with the file path.
"""

from pathlib import Path
from typing import Any

import yaml

AREAS_FILENAME = "interview_areas.yaml"


class InterviewAreasError(ValueError):
    """Raised when the interview areas file exists but is malformed; the message names the file."""


def load_interview_areas(data_dir: Path) -> list[str] | None:
    """Load `<data_dir>/interview_areas.yaml`.

    Returns None when the file is missing (the caller then uses the default areas). Raises
    InterviewAreasError when the file is unreadable, is not valid YAML, is not a non-empty list,
    or has an item that is not a non-blank string. Items are returned stripped.
    """
    file = Path(data_dir) / AREAS_FILENAME
    if not file.is_file():
        return None
    try:
        data: Any = yaml.safe_load(file.read_text(encoding="utf-8"))
    except (yaml.YAMLError, OSError, UnicodeDecodeError) as exc:
        raise InterviewAreasError(f"{file}: cannot read file: {exc}") from exc
    if not isinstance(data, list):
        raise InterviewAreasError(f"{file}: expected a YAML list of strings")
    if not data:
        raise InterviewAreasError(f"{file}: the list is empty")
    areas: list[str] = []
    for index, item in enumerate(data, start=1):
        if not isinstance(item, str) or not item.strip():
            raise InterviewAreasError(f"{file}: item {index} must be a non-blank string")
        areas.append(item.strip())
    return areas
