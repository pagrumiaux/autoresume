"""Command-line entry point."""

import dataclasses
import json
import os
import shutil
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Annotated, Literal, NoReturn

import typer

from autoresume.agents.interview import (
    MAX_ROUNDS,
    Draft,
    InterviewError,
    ReadyToDraft,
    draft,
    next_question,
)
from autoresume.agents.interview_areas import InterviewAreasError, load_interview_areas
from autoresume.agents.loop import LoopLimitError, LoopLimits, LoopTrace, tailor_loop
from autoresume.agents.tailor import TailoringError, tailor
from autoresume.bank.loader import BankLoadError, load_bank
from autoresume.bank.schema import Archetype, Bank, Experience, Project
from autoresume.bank.writer import write_draft
from autoresume.llm.client import LLMClient, LLMResult, Transcript
from autoresume.render.fit import FitRange
from autoresume.render.render import render as render_pdf
from autoresume.render.tailored import render_decision

DEFAULT_MODEL = "anthropic/claude-haiku-5.5"

app = typer.Typer(help="Tailor your resume to a job description.", no_args_is_help=True)


@app.callback()
def main() -> None:
    """Tailor your resume to a job description."""


def _fail(message: str) -> NoReturn:
    typer.echo(message, err=True)
    raise SystemExit(1)


def _check_lang(lang: str) -> None:
    """Exit unless `lang` is 'en' or 'fr'."""
    if lang not in ("en", "fr"):
        _fail(f"Invalid --lang {lang!r}: expected 'en' or 'fr'.")


def _data_dir() -> Path:
    """Return $AUTORESUME_DATA_DIR, or exit if it is not set."""
    env = os.environ.get("AUTORESUME_DATA_DIR")
    if not env:
        _fail("AUTORESUME_DATA_DIR is not set.")
    return Path(env)


def _load_archetype(data_dir: Path, archetype: str) -> tuple[Bank, Archetype]:
    """Load the bank and pick `archetype`, exiting with a message on any failure."""
    try:
        loaded, archetypes = load_bank(data_dir)
    except BankLoadError as exc:
        _fail(f"Invalid bank: {exc}")
    if archetype not in archetypes:
        _fail(f"Unknown archetype {archetype!r}. Available: {', '.join(sorted(archetypes))}")
    return loaded, archetypes[archetype]


@app.command()
def render(
    archetype: Annotated[str, typer.Option(help="Archetype id to render.")],
    out: Annotated[Path, typer.Option(help="Output PDF path.")],
    lang: Annotated[str, typer.Option(help="Language: en or fr.")] = "en",
    bank: Annotated[
        Path | None, typer.Option(help="Bank directory (default: $AUTORESUME_DATA_DIR).")
    ] = None,
) -> None:
    """Render the resume of an archetype to a PDF."""
    _check_lang(lang)
    if bank is None:
        env = os.environ.get("AUTORESUME_DATA_DIR")
        if not env:
            _fail("No bank given: pass --bank or set AUTORESUME_DATA_DIR.")
        bank = Path(env)
    loaded, chosen = _load_archetype(bank, archetype)
    render_pdf(loaded, chosen, lang, out)
    typer.echo(f"Wrote {out}")


@dataclass
class _UsageClient:
    """Wraps an LLM client and sums the tokens and cost of every call."""

    inner: LLMClient
    transcript: Transcript | None = None
    calls: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    cost_usd: float = 0.0

    def complete(self, messages: Sequence[dict], **kwargs) -> LLMResult:
        """Forward the request and add its usage to the totals."""
        result = self.inner.complete(messages, **kwargs)
        if self.transcript is not None:
            self.transcript.record(
                messages, model=kwargs["model"], step=kwargs["step"], reply=result
            )
        self.calls += 1
        self.input_tokens += result.input_tokens or 0
        self.output_tokens += result.output_tokens or 0
        self.cost_usd += result.cost_usd or 0.0
        return result


def _make_client() -> LLMClient:
    """Build the real client (a seam for tests)."""
    return LLMClient()


def _loop_limits(
    max_turns: int | None, max_cost: float | None, min_size: float | None, max_refusals: int | None
) -> LoopLimits:
    """`LoopLimits` defaults, overridden by the options that were given."""
    limits = LoopLimits()
    if max_turns is not None:
        limits = dataclasses.replace(limits, max_turns=max_turns)
    if max_cost is not None:
        limits = dataclasses.replace(limits, max_cost=max_cost)
    if min_size is not None:
        limits = dataclasses.replace(limits, fit_range=FitRange(min_body_size=min_size))
    if max_refusals is not None:
        limits = dataclasses.replace(limits, max_refusals=max_refusals)
    return limits


def _write_trace(folder: Path, trace: LoopTrace) -> None:
    """Write `trace.json`: the `LoopTrace` fields, `tool_calls` as the ordered list of names."""
    (folder / "trace.json").write_text(
        json.dumps(dataclasses.asdict(trace), indent=2), encoding="utf-8"
    )


@app.command(name="tailor")
def tailor_command(
    jd: Annotated[Path, typer.Option(help="Job description file.")],
    archetype: Annotated[str, typer.Option(help="Base archetype id.")],
    name: Annotated[str, typer.Option(help="Slug of the application folder.")],
    lang: Annotated[str, typer.Option(help="Language: en or fr.")] = "en",
    model: Annotated[str, typer.Option(help="Model id.")] = DEFAULT_MODEL,
    loop: Annotated[
        bool, typer.Option("--loop", help="Use the tool-calling loop (the default).")
    ] = False,
    single: Annotated[
        bool, typer.Option("--single", help="Use the single call instead of the loop.")
    ] = False,
    max_turns: Annotated[int | None, typer.Option(help="Loop: max model calls.")] = None,
    max_cost: Annotated[float | None, typer.Option(help="Loop: max cost in USD.")] = None,
    min_size: Annotated[float | None, typer.Option(help="Loop: min body size (pt).")] = None,
    max_refusals: Annotated[
        int | None, typer.Option(help="Loop: out-of-range submissions refused.")
    ] = None,
    transcript: Annotated[
        bool, typer.Option("--transcript", help="Write transcript.jsonl: every model call.")
    ] = False,
) -> None:
    """Tailor an archetype to a job description and save a new application folder."""
    _check_lang(lang)
    if loop and single:
        _fail("--loop and --single are exclusive: the loop is the default, --single the other mode")
    loop_options = [
        option
        for option, value in (
            ("--max-turns", max_turns),
            ("--max-cost", max_cost),
            ("--min-size", min_size),
            ("--max-refusals", max_refusals),
        )
        if value is not None
    ]
    if single and loop_options:
        _fail(f"Loop limit options ({', '.join(loop_options)}) cannot be used with --single")
    data_dir = _data_dir()
    if not jd.is_file():
        _fail(f"Job description not found: {jd}")
    loaded, base = _load_archetype(data_dir, archetype)

    client = _UsageClient(_make_client())  # before the folder: a missing API key leaves nothing
    folder = data_dir / "applications" / f"{date.today().isoformat()}_{name}"
    try:
        folder.mkdir(parents=True)
    except FileExistsError:
        _fail(f"Application folder already exists: {folder}")
    if transcript:
        client.transcript = Transcript(folder / "transcript.jsonl")

    jd_text = jd.read_text(encoding="utf-8")
    (folder / "job_description.md").write_text(jd_text, encoding="utf-8")

    trace: LoopTrace | None = None
    try:
        if not single:
            limits = _loop_limits(max_turns, max_cost, min_size, max_refusals)
            result = tailor_loop(jd_text, loaded, base, client, model, limits, lang)
            decision, trace = result.decision, result.trace
        else:
            decision = tailor(jd_text, loaded, base, client, model)
    except LoopLimitError as exc:
        _write_trace(folder, exc.trace)  # keep the partial run for comparison
        _fail(f"Tailoring loop stopped: {exc}. Trace kept in {folder}")
    except TailoringError as exc:
        if transcript:  # the calls made so far are worth reading: keep them with the folder
            _fail(f"Tailoring failed: {exc}. Folder and transcript kept in {folder}")
        shutil.rmtree(folder)  # nothing worth keeping yet: let the user retry with the same name
        _fail(f"Tailoring failed: {exc}")
    if trace is not None:
        _write_trace(folder, trace)
    (folder / "decision.json").write_text(
        decision.model_dump_json(exclude_none=True, indent=2), encoding="utf-8"
    )
    typer.echo(
        f"Model {model}: {client.input_tokens} input tokens, "
        f"{client.output_tokens} output tokens, cost ${client.cost_usd:.4f}"
    )
    pages = render_decision(loaded, base, decision, lang, folder / "resume.pdf")
    if pages != 1:
        _fail(f"Resume is {pages} pages, expected 1. Files kept in {folder}")
    typer.echo(f"Wrote {folder}")


add_app = typer.Typer(help="Grow the experience bank through an interview.", no_args_is_help=True)
app.add_typer(add_app, name="add")

MAX_TYPE_MISMATCHES = 2


def _show_draft(draft_: Draft) -> None:
    """Print the draft entry and its new skills, in FR and EN."""
    entry = draft_.entry
    if isinstance(entry, list):
        typer.echo(f"New bullets for {draft_.parent_id}:")
        bullets = entry
    else:
        if isinstance(entry, Experience):
            typer.echo(f"Experience {entry.id}: {entry.org}")
            typer.echo(f"  FR: {entry.role.fr}")
            typer.echo(f"  EN: {entry.role.en}")
            typer.echo(f"  {entry.start} -> {entry.end or 'ongoing'}")
        else:
            typer.echo(f"Project {entry.id}: {entry.name}")
        bullets = entry.bullets
    for bullet in bullets:
        typer.echo(f"- {bullet.id} [{', '.join(bullet.tags)}]")
        typer.echo(f"    FR: {bullet.text.fr}")
        typer.echo(f"    EN: {bullet.text.en}")
    if draft_.new_skills:
        typer.echo("New skills:")
        for skill in draft_.new_skills:
            typer.echo(
                f"- {skill.id} ({skill.category}): FR {skill.label.fr} | EN {skill.label.en}"
            )


def _ask_choice(prompt: str, choices: str) -> str:
    """Prompt until the answer's first letter is one of `choices`."""
    while True:
        answer = typer.prompt(prompt).strip().lower()[:1]
        if answer and answer in choices:
            return answer


def _read_text(label: str) -> str:
    """Read multi-line text: lines until an empty line; empty input asks again."""
    typer.echo(f"{label} (finish with an empty line):")
    lines: list[str] = []
    while True:
        line = typer.prompt(">", default="", show_default=False, prompt_suffix=" ").rstrip()
        if line:
            lines.append(line)
        elif lines:
            return "\n".join(lines)


def _add_interview(kind: type[Experience] | type[Project], model: str) -> None:
    """Run the interview for one entry type, then draft, revise and save."""
    data_dir = _data_dir()
    try:
        loaded, _ = load_bank(data_dir)
        areas = load_interview_areas(data_dir)
    except (BankLoadError, InterviewAreasError) as exc:
        _fail(f"Invalid data: {exc}")
    client = _make_client()
    entry_type: Literal["experience", "project"] = "experience" if kind is Experience else "project"

    history: list[dict] = [{"role": "user", "content": _read_text("Summary")}]
    try:
        while True:
            step = next_question(history, loaded, client, model, areas=areas, kind=entry_type)
            if isinstance(step, ReadyToDraft):
                typer.echo(f"Ready to draft: {step.reason}")
                rounds = sum(1 for m in history if m["role"] == "assistant")
                if rounds >= MAX_ROUNDS:
                    typer.echo("Round cap reached: drafting now.")
                    break
                if _ask_choice("Draft now? [y/n]", "yn") == "y":
                    break
                continue
            typer.echo(step.text)
            answer = _read_text("Answer (or just `done` to stop the questions)")
            if answer.lower() == "done":
                break
            history.append({"role": "assistant", "content": step.text})
            history.append({"role": "user", "content": answer})

        history.append(
            {
                "role": "system",
                "content": f"The draft entry must be a new {kind.__name__}, or bullets only.",
            }
        )
        mismatches = 0
        while True:
            result = draft(history, loaded, client, model)
            if not isinstance(result.entry, list) and not isinstance(result.entry, kind):
                mismatches += 1
                message = (
                    f"Wrong entry type: got {type(result.entry).__name__}, "
                    f"expected {kind.__name__}."
                )
                typer.echo(message, err=True)
                if mismatches >= MAX_TYPE_MISMATCHES:
                    _fail("The model keeps drafting the wrong entry type.")
                history.append({"role": "assistant", "content": result.model_dump_json()})
                history.append({"role": "user", "content": message})
                continue
            _show_draft(result)
            choice = _ask_choice("[s]ave, [r]evise or [c]ancel", "src")
            if choice == "c":
                typer.echo("Cancelled, nothing written.")
                return
            if choice == "s":
                try:
                    write_draft(data_dir, result)
                except Exception as exc:
                    _fail(f"Could not save the draft: {exc}")
                typer.echo(f"Saved to {data_dir / 'bank.yaml'}")
                return
            feedback = _read_text("Feedback")
            history.append({"role": "assistant", "content": result.model_dump_json()})
            history.append({"role": "user", "content": feedback})
    except InterviewError as exc:
        _fail(f"Interview failed: {exc}")


@add_app.command(name="experience")
def add_experience(
    model: Annotated[str, typer.Option(help="Model id.")] = DEFAULT_MODEL,
) -> None:
    """Interview you about a job and add it (or new bullets for it) to the bank."""
    _add_interview(Experience, model)


@add_app.command(name="project")
def add_project(
    model: Annotated[str, typer.Option(help="Model id.")] = DEFAULT_MODEL,
) -> None:
    """Interview you about a project and add it (or new bullets for it) to the bank."""
    _add_interview(Project, model)
