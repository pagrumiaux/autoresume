"""Run the single call and the tool loop on the same job descriptions, and print them side by side.

For each `--jd` file, writes two application folders under `$AUTORESUME_DATA_DIR/applications`:
`<date>_compare-single-<stem>-<tag>` and `<date>_compare-loop-<stem>-<tag>`. The tag is `--tag`, or
the time of the run (HHMM) when it is not given, so repeat runs on the same day do not collide.
Each folder holds `transcript.jsonl` (every model call), `job_description.md`, `decision.json` and
`resume.pdf`; the loop's folder also holds `trace.json`. Both runs are measured the same way:
`render_decision_report` and `FitRange().check`.

`--max-turns` and `--max-cost` set the loop's limits as `tailor --loop` does; unset, the
`LoopLimits` defaults apply. The effective limits are printed once before the first run.

Each row is printed as soon as its run finishes. A run that raises an unexpected error is printed
as a `failed` row and the other runs go on.

The printed table holds folder names and numbers only, never resume or job description text.

Usage: uv run python scripts/compare_tailor.py --archetype <id> --jd <file> [--jd <file> ...]
"""

import argparse
import dataclasses
import os
import sys
from collections.abc import Callable
from datetime import date, datetime
from pathlib import Path
from typing import NamedTuple

from autoresume import cli
from autoresume.agents.loop import LoopLimitError, LoopLimits, LoopTrace, tailor_loop
from autoresume.agents.tailor import TailoringError, tailor
from autoresume.bank.loader import BankLoadError, load_bank
from autoresume.bank.schema import Archetype, Bank
from autoresume.llm.client import LLMClient, Transcript
from autoresume.render.fit import FitRange
from autoresume.render.tailored import render_decision_report

MODES = ("single", "loop")
NO_DECISION = "no decision"
NOT_ONE_PAGE = "not one page"
FAILED = "failed"


class Row(NamedTuple):
    """One run: its folder, the fit numbers of its PDF, the verdict status, turns and cost."""

    folder: str
    mode: str
    pages: int | None
    body_size: float | None
    blank_main: float | None
    blank_side: float | None
    status: str
    turns: int
    cost: float


def _loop_limits(max_turns: int | None, max_cost: float | None, fit: FitRange) -> LoopLimits:
    """The loop's limits: the `tailor --loop` options over the `LoopLimits` defaults."""
    limits = cli._loop_limits(max_turns, max_cost, None, None)
    return dataclasses.replace(limits, fit_range=fit)


def _folder(data_dir: Path, mode: str, stem: str, tag: str) -> Path:
    """The application folder of one run: `<date>_compare-<mode>-<stem>-<tag>`."""
    return data_dir / "applications" / f"{date.today().isoformat()}_compare-{mode}-{stem}-{tag}"


def _no_decision(folder: Path, mode: str, turns: int, cost: float) -> Row:
    """The row of a run that produced no decision."""
    return Row(folder.name, mode, None, None, None, None, NO_DECISION, turns, cost)


def _run_mode(
    mode: str,
    folder: Path,
    client: cli._UsageClient,
    jd_text: str,
    bank: Bank,
    base: Archetype,
    model: str,
    lang: str,
    limits: LoopLimits,
) -> Row:
    """Run one mode, writing into `folder`, and return its row."""
    trace: LoopTrace | None = None
    try:
        if mode == "single":
            decision = tailor(jd_text, bank, base, client, model)
        else:
            result = tailor_loop(jd_text, bank, base, client, model, limits, lang)
            decision, trace = result.decision, result.trace
    except LoopLimitError as exc:
        cli._write_trace(folder, exc.trace)
        return _no_decision(folder, mode, exc.trace.turns, client.cost_usd)
    except TailoringError:
        return _no_decision(folder, mode, client.calls, client.cost_usd)

    if trace is not None:
        cli._write_trace(folder, trace)
    (folder / "decision.json").write_text(
        decision.model_dump_json(exclude_none=True, indent=2), encoding="utf-8"
    )
    report = render_decision_report(bank, base, decision, lang, folder / "resume.pdf")
    status = NOT_ONE_PAGE if report.pages != 1 else limits.fit_range.check(report).status
    turns = trace.turns if trace is not None else client.calls
    return Row(
        folder.name,
        mode,
        report.pages,
        report.body_size,
        report.blank_main,
        report.blank_side,
        status,
        turns,
        client.cost_usd,
    )


def _run_one(
    mode: str,
    folder: Path,
    inner: LLMClient,
    jd_text: str,
    bank: Bank,
    base: Archetype,
    model: str,
    lang: str,
    limits: LoopLimits,
) -> Row:
    """Create the run's folder and run it; an unexpected error becomes a `failed` row."""
    client = cli._UsageClient(inner)  # one wrapper per run: its own usage totals and transcript
    try:
        folder.mkdir(parents=True)
        client.transcript = Transcript(folder / "transcript.jsonl")
        (folder / "job_description.md").write_text(jd_text, encoding="utf-8")
        return _run_mode(mode, folder, client, jd_text, bank, base, model, lang, limits)
    except Exception as exc:  # keep the rows already paid for: report this run and go on
        print(f"{folder.name}: run failed ({type(exc).__name__})", file=sys.stderr)
        return Row(folder.name, mode, None, None, None, None, FAILED, client.calls, client.cost_usd)


def compare(
    data_dir: Path,
    archetype_id: str,
    jd_paths: list[Path],
    model: str,
    lang: str = "en",
    fit: FitRange | None = None,
    tag: str | None = None,
    emit: Callable[[Row], None] | None = None,
    max_turns: int | None = None,
    max_cost: float | None = None,
) -> list[Row]:
    """Run both modes on each job description; return the rows in run order.

    `emit` is called with each row as soon as its run finishes. `tag` names the folders; it is
    read from the clock (HHMM) once per call when not given. `max_turns` and `max_cost` override
    the loop's limits when given.

    Raises:
        BankLoadError: if the bank under `data_dir` does not load.
        KeyError: if `archetype_id` is not an archetype of the bank.
        FileExistsError: if one of the application folders already exists. Checked before any
            folder is created or model call is made.
        Exception: whatever `cli._make_client` raises (for example a missing API key), before any
            folder is created.
    """
    limits = _loop_limits(max_turns, max_cost, fit or FitRange())
    tag = tag or datetime.now().strftime("%H%M")
    emit = emit or (lambda row: None)
    bank, archetypes = load_bank(data_dir)
    base = archetypes[archetype_id]

    jobs = [(path.read_text(encoding="utf-8"), path.stem) for path in jd_paths]
    runs = [
        (mode, _folder(data_dir, mode, stem, tag), jd_text)
        for jd_text, stem in jobs
        for mode in MODES
    ]
    folders = [folder for _, folder, _ in runs]
    taken = [folder for folder in folders if folder.exists()]
    if taken or len(set(folders)) != len(folders):
        raise FileExistsError(taken[0] if taken else "two job descriptions share a file name")

    inner = cli._make_client()
    rows = []
    for mode, folder, jd_text in runs:
        row = _run_one(mode, folder, inner, jd_text, bank, base, model, lang, limits)
        emit(row)
        rows.append(row)
    return rows


def _format_row(row: Row) -> str:
    """One table line; a missing number shows as '-'."""

    def cell(value: object, fmt: str) -> str:
        return "-" if value is None else format(value, fmt)

    return (
        f"{row.folder:<60} {row.mode:<7} {cell(row.pages, 'd'):>5} "
        f"{cell(row.body_size, '.1f'):>6} {cell(row.blank_main, '.3f'):>10} "
        f"{cell(row.blank_side, '.3f'):>10} {row.status:<13} {row.turns:>5} "
        f"${row.cost:.4f}"
    )


HEADER = (
    f"{'folder':<60} {'mode':<7} {'pages':>5} {'body':>6} {'blank_main':>10} "
    f"{'blank_side':>10} {'status':<13} {'turns':>5} cost"
)


def main(argv: list[str] | None = None) -> int:
    """Parse the arguments, run the comparison and print the rows; return the exit code."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--archetype", required=True, help="Base archetype id.")
    parser.add_argument(
        "--jd", type=Path, action="append", required=True, help="Job description file (repeatable)."
    )
    parser.add_argument("--lang", default="en", choices=("en", "fr"), help="Resume language.")
    parser.add_argument("--model", default=cli.DEFAULT_MODEL, help="Model id.")
    parser.add_argument("--tag", help="Folder tag (default: the time, HHMM).")
    parser.add_argument("--max-turns", type=int, help="Loop: max model calls.")
    parser.add_argument("--max-cost", type=float, help="Loop: max cost in USD.")
    args = parser.parse_args(argv)

    raw = os.environ.get("AUTORESUME_DATA_DIR")
    if not raw:
        print("AUTORESUME_DATA_DIR is not set.", file=sys.stderr)
        return 1
    data_dir = Path(raw)
    missing = [path for path in args.jd if not path.is_file()]
    if missing:
        print(f"Job description not found: {missing[0]}", file=sys.stderr)
        return 1

    limits = _loop_limits(args.max_turns, args.max_cost, FitRange())
    print(f"Loop limits: max_turns={limits.max_turns}, max_cost=${limits.max_cost:.2f}")

    printed_header = False

    def emit(row: Row) -> None:
        nonlocal printed_header
        if not printed_header:
            print(HEADER, flush=True)
            printed_header = True
        print(_format_row(row), flush=True)

    try:
        compare(
            data_dir,
            args.archetype,
            args.jd,
            args.model,
            args.lang,
            tag=args.tag,
            emit=emit,
            max_turns=args.max_turns,
            max_cost=args.max_cost,
        )
    except BankLoadError as exc:
        print(f"Invalid bank: {exc}", file=sys.stderr)
        return 1
    except KeyError:
        print(f"Unknown archetype {args.archetype!r}.", file=sys.stderr)
        return 1
    except FileExistsError as exc:
        print(f"Application folder already exists: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
