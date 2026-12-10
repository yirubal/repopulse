"""Command-line interface: the "front desk" that reads commands and shows results."""

import asyncio
from datetime import UTC, datetime
from typing import Annotated

import typer
from rich.console import Console

from repopulse import __version__, render
from repopulse.auth import resolve_token
from repopulse.errors import RepopulseError
from repopulse.github import GitHubClient
from repopulse.models import Repo, RepoRef

app = typer.Typer(
    help="Check the health (the 'pulse') of GitHub repositories.",
    no_args_is_help=True,
)
console = Console()  # results  -> stdout
err_console = Console(stderr=True)  # warnings/errors -> stderr (keeps stdout clean for piping)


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


def _parse_repo_ref(text: str) -> RepoRef:
    """Typer calls this to turn the typed text into a RepoRef (bad input -> exit code 2)."""
    try:
        return RepoRef.parse(text)
    except ValueError as exc:
        raise typer.BadParameter(str(exc)) from exc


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
    token = resolve_token()
    if token is None:
        err_console.print(
            "[yellow]warning:[/] no GitHub login found, using anonymous mode "
            "(60 requests/hour). Run `gh auth login` or set GITHUB_TOKEN."
        )
    try:
        data = asyncio.run(_fetch_repo(ref, token))
    except RepopulseError as exc:
        err_console.print(f"[bold red]error:[/] {exc}")
        raise typer.Exit(code=exc.exit_code) from exc

    console.print(render.repo_panel(data, now=datetime.now(UTC)))


async def _fetch_repo(ref: RepoRef, token: str | None) -> Repo:
    # `async with` opens the client and guarantees it is closed afterwards.
    async with GitHubClient(token) as github:
        return await github.get_repo(ref)
