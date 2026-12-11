"""Command-line interface: the "front desk" that reads commands and shows results."""

import asyncio
from collections.abc import Callable, Coroutine
from datetime import UTC, datetime
from typing import Annotated, Any

import typer
from rich.console import Console
from rich.progress import BarColumn, MofNCompleteColumn, Progress, TextColumn

from repopulse import __version__, health, render
from repopulse.auth import resolve_token
from repopulse.errors import RepopulseError
from repopulse.github import GitHubClient
from repopulse.models import RepoRef, Snapshot
from repopulse.service import FetchResult, fetch_many, fetch_snapshot

app = typer.Typer(
    help="Check the health (the 'pulse') of GitHub repositories.",
    no_args_is_help=True,
)
console = Console()  # results  -> stdout
err_console = Console(stderr=True)  # warnings/errors/progress -> stderr (keeps stdout clean)


def _version_callback(value: bool) -> None:
    # Typer calls this as soon as it sees --version; we print and stop.
    if value:
        typer.echo(f"repopulse {__version__}")
        raise typer.Exit()


@app.callback()
def main(
    version: bool = typer.Option(
        False,
        "--version",
        help="Show the version and exit.",
        callback=_version_callback,
        is_eager=True,  # handle --version before anything else
    ),
) -> None:
    """Check the health (the 'pulse') of GitHub repositories."""


# ---------- shared helpers ----------


def _parse_repo_ref(text: str) -> RepoRef:
    """Turn typed text into a RepoRef (bad input -> Typer usage error, exit code 2)."""
    try:
        return RepoRef.parse(text)
    except ValueError as exc:
        raise typer.BadParameter(str(exc)) from exc


def _get_token() -> str | None:
    token = resolve_token()
    if token is None:
        err_console.print(
            "[yellow]warning:[/] no GitHub login found, using anonymous mode "
            "(60 requests/hour). Run `gh auth login` or set GITHUB_TOKEN."
        )
    return token


def _run[T](coro: Coroutine[Any, Any, T]) -> T:
    """Run async code from a normal (sync) Typer command; show our errors nicely."""
    try:
        return asyncio.run(coro)
    except RepopulseError as exc:
        err_console.print(f"[bold red]error:[/] {exc}")
        raise typer.Exit(code=exc.exit_code) from exc


# ---------- commands ----------


@app.command()
def repo(
    ref: Annotated[
        RepoRef,
        typer.Argument(
            parser=_parse_repo_ref,
            metavar="OWNER/NAME",
            help="Repository, e.g. encode/httpx or a github.com URL.",
        ),
    ],
) -> None:
    """Show a health snapshot of one repository."""
    token = _get_token()
    snapshot = _run(_fetch_one(ref, token))
    now = datetime.now(UTC)  # read the clock once, here, and pass it down
    report = health.score(snapshot, now)
    console.print(render.snapshot_view(snapshot, report, now))


@app.command()
def compare(
    repos: Annotated[
        list[str],
        typer.Argument(metavar="OWNER/NAME...", help="Two or more repositories to compare."),
    ],
    concurrency: Annotated[
        int,
        typer.Option("--concurrency", "-c", min=1, max=32, help="Repos fetched at the same time."),
    ] = 8,
) -> None:
    """Compare several repositories side by side, healthiest first.

    Example: repopulse compare encode/httpx psf/requests aio-libs/aiohttp
    """
    refs = [_parse_repo_ref(text) for text in repos]
    token = _get_token()

    # Progress bar on stderr; `transient` makes it disappear once finished.
    with Progress(
        TextColumn("Fetching"),
        BarColumn(),
        MofNCompleteColumn(),
        console=err_console,
        transient=True,
    ) as progress:
        bar = progress.add_task("fetch", total=len(set(refs)))
        results = _run(
            _fetch_all(refs, token, concurrency, on_done=lambda _: progress.advance(bar))
        )

    now = datetime.now(UTC)
    scored = [(r.snapshot, health.score(r.snapshot, now)) for r in results if r.snapshot]
    if scored:
        console.print(render.compare_table(scored, now))

    errors = [(r.ref, r.error) for r in results if r.error is not None]
    for ref, error in errors:
        err_console.print(f"[bold red]✖ {ref}:[/] {error}")
    if errors:
        # Some repos could not be checked: tell scripts something went wrong.
        raise typer.Exit(code=max(error.exit_code for _, error in errors))


# ---------- async glue ----------


async def _fetch_one(ref: RepoRef, token: str | None) -> Snapshot:
    # `async with` opens the client and guarantees it is closed afterwards.
    async with GitHubClient(token) as github:
        return await fetch_snapshot(github, ref)


async def _fetch_all(
    refs: list[RepoRef],
    token: str | None,
    concurrency: int,
    on_done: Callable[[RepoRef], None],
) -> list[FetchResult]:
    async with GitHubClient(token) as github:
        return await fetch_many(github, refs, max_concurrency=concurrency, on_done=on_done)
