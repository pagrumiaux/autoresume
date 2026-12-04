"""Command-line entry point."""

import os
import shutil
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Annotated, NoReturn

import typer

from autoresume.agents.tailor import TailoringError, tailor
from autoresume.bank.loader import BankLoadError, load_bank
from autoresume.llm.client import LLMClient, LLMResult
from autoresume.render.render import render as render_pdf
from autoresume.render.tailored import render_decision

DEFAULT_MODEL = "anthropic/claude-sonnet-4.5"

app = typer.Typer(help="Tailor your resume to a job description.", no_args_is_help=True)


@app.callback()
def main() -> None:
    """Tailor your resume to a job description."""


def _fail(message: str) -> NoReturn:
    typer.echo(message, err=True)
    raise SystemExit(1)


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
    if lang not in ("en", "fr"):
        _fail(f"Invalid --lang {lang!r}: expected 'en' or 'fr'.")
    if bank is None:
        env = os.environ.get("AUTORESUME_DATA_DIR")
        if not env:
            _fail("No bank given: pass --bank or set AUTORESUME_DATA_DIR.")
        bank = Path(env)
    try:
        loaded, archetypes = load_bank(bank)
    except BankLoadError as exc:
        _fail(f"Invalid bank: {exc}")
    if archetype not in archetypes:
        _fail(f"Unknown archetype {archetype!r}. Available: {', '.join(sorted(archetypes))}")
    render_pdf(loaded, archetypes[archetype], lang, out)
    typer.echo(f"Wrote {out}")


@dataclass
class _UsageClient:
    """Wraps an LLM client and sums the tokens and cost of every call."""

    inner: LLMClient
    calls: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    cost_usd: float = 0.0

    def complete(self, messages: Sequence[dict], **kwargs) -> LLMResult:
        """Forward the request and add its usage to the totals."""
        result = self.inner.complete(messages, **kwargs)
        self.calls += 1
        self.input_tokens += result.input_tokens or 0
        self.output_tokens += result.output_tokens or 0
        self.cost_usd += result.cost_usd or 0.0
        return result


def _make_client() -> LLMClient:
    """Build the real client (a seam for tests)."""
    return LLMClient()


@app.command(name="tailor")
def tailor_command(
    jd: Annotated[Path, typer.Option(help="Job description file.")],
    archetype: Annotated[str, typer.Option(help="Base archetype id.")],
    name: Annotated[str, typer.Option(help="Slug of the application folder.")],
    lang: Annotated[str, typer.Option(help="Language: en or fr.")] = "en",
    model: Annotated[str, typer.Option(help="Model id.")] = DEFAULT_MODEL,
) -> None:
    """Tailor an archetype to a job description and save a new application folder."""
    if lang not in ("en", "fr"):
        _fail(f"Invalid --lang {lang!r}: expected 'en' or 'fr'.")
    env = os.environ.get("AUTORESUME_DATA_DIR")
    if not env:
        _fail("AUTORESUME_DATA_DIR is not set.")
    data_dir = Path(env)
    if not jd.is_file():
        _fail(f"Job description not found: {jd}")
    try:
        loaded, archetypes = load_bank(data_dir)
    except BankLoadError as exc:
        _fail(f"Invalid bank: {exc}")
    if archetype not in archetypes:
        _fail(f"Unknown archetype {archetype!r}. Available: {', '.join(sorted(archetypes))}")

    client = _UsageClient(_make_client())  # before the folder: a missing API key leaves nothing
    folder = data_dir / "applications" / f"{date.today().isoformat()}_{name}"
    try:
        folder.mkdir(parents=True)
    except FileExistsError:
        _fail(f"Application folder already exists: {folder}")

    jd_text = jd.read_text(encoding="utf-8")
    (folder / "job_description.md").write_text(jd_text, encoding="utf-8")

    try:
        decision = tailor(jd_text, loaded, archetypes[archetype], client, model)
    except TailoringError as exc:
        shutil.rmtree(folder)  # nothing worth keeping yet: let the user retry with the same name
        _fail(f"Tailoring failed: {exc}")
    (folder / "decision.json").write_text(
        decision.model_dump_json(exclude_none=True, indent=2), encoding="utf-8"
    )
    typer.echo(
        f"Model {model}: {client.input_tokens} input tokens, "
        f"{client.output_tokens} output tokens, cost ${client.cost_usd:.4f}"
    )
    pages = render_decision(loaded, archetypes[archetype], decision, lang, folder / "resume.pdf")
    if pages != 1:
        _fail(f"Resume is {pages} pages, expected 1. Files kept in {folder}")
    typer.echo(f"Wrote {folder}")
