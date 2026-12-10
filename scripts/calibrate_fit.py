"""Render dense-to-sparse variants of each archetype and tabulate their fit numbers.

Reads the bank from AUTORESUME_DATA_DIR and writes only under
`$AUTORESUME_DATA_DIR/calibration/<YYYY-MM-DD>/`: one PDF per archetype, language and variant
(`<archetype>-<lang>-<variant>.pdf`, with a red line at the bottom of each column) and `fit.csv`
with an empty `label` column to fill in by hand.

Reading the red lines: each marks the bottom of its column's grid cell, which includes the 1.2cm
bottom inset, so the line sits about 1.2cm below the last line of text.
"""

import csv
import os
import sys
from datetime import date
from pathlib import Path

from autoresume.bank.loader import BankLoadError, load_bank
from autoresume.bank.schema import Archetype, Bank
from autoresume.render.render import body_size, column_blanks, page_count, render

LANGS = ("fr", "en")
MAX_ADD = 4
MAX_REMOVE = 4
COLUMNS = [
    "file",
    "archetype",
    "lang",
    "variant",
    "pages",
    "body_size",
    "blank_main",
    "blank_side",
    "label",
]


def variants(bank: Bank, archetype: Archetype) -> list[tuple[str, Archetype]]:
    """Return (variant name, archetype): base, add1.., remove1.. (drift limit ignored)."""
    selected = list(archetype.bullets or [])
    extra = [b.id for b in bank.bullets() if b.id not in selected]
    result = [("base", archetype)]
    for n in range(1, min(MAX_ADD, len(extra)) + 1):
        result.append((f"add{n}", archetype.model_copy(update={"bullets": selected + extra[:n]})))
    for n in range(1, min(MAX_REMOVE, len(selected)) + 1):
        result.append(
            (f"remove{n}", archetype.model_copy(update={"bullets": selected[: len(selected) - n]}))
        )
    return result


def main() -> int:
    """Write the calibration PDFs and fit.csv; return the exit code."""
    raw = os.environ.get("AUTORESUME_DATA_DIR")
    if not raw:
        print("AUTORESUME_DATA_DIR is not set: it must name the data directory.", file=sys.stderr)
        return 1
    data_dir = Path(raw).expanduser()
    try:
        bank, archetypes = load_bank(data_dir)
    except (BankLoadError, OSError) as err:
        print(f"Cannot load the bank from {data_dir}: {err}", file=sys.stderr)
        return 1
    out_dir = data_dir / "calibration" / date.today().isoformat()
    out_dir.mkdir(parents=True, exist_ok=True)
    rows = []
    for arch_id, archetype in archetypes.items():
        for lang in LANGS:
            for variant, arch in variants(bank, archetype):
                name = f"{arch_id}-{lang}-{variant}.pdf"
                render(bank, arch, lang, out_dir / name, mark_columns=True)
                blank_main, blank_side = column_blanks(bank, arch, lang)
                rows.append(
                    {
                        "file": name,
                        "archetype": arch_id,
                        "lang": lang,
                        "variant": variant,
                        "pages": page_count(out_dir / name),
                        "body_size": body_size(bank, arch, lang),
                        "blank_main": blank_main,
                        "blank_side": blank_side,
                        "label": "",
                    }
                )
    with (out_dir / "fit.csv").open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=COLUMNS)
        writer.writeheader()
        writer.writerows(rows)
    print(f"Wrote {len(rows)} PDFs and fit.csv to {out_dir}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
