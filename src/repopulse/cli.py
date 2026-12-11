"""Command-line interface: the "front desk" that reads commands and shows results."""

import asyncio
from collections.abc import Callable, Coroutine, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated, Any

import typer
from rich.console import Console
from rich.progress import BarColumn, MofNCompleteColumn, Progress, TextColumn

from repopulse import __version__, config, health
from repopulse.auth import resolve_token
from repopulse.cache import DiskCache
from repopulse.errors import RepopulseError
from repopulse.formats import RENDERERS, OutputFormat
from repopulse.github import GitHubClient
from repopulse.models import RepoRef, Snapshot
from repopulse.service import FetchResult, fetch_many, fetch_snapshot
from repopulse.summary import RunSummary, build_run

app = typer.Typer(
    help="Check the health (the 'pulse') of GitHub repositories.",
    no_args_is_help=True,
)
watchlist_app = typer.Typer(help="Manage the repos that `repopulse status` checks.")
cache_app = typer.Typer(help="Manage saved GitHub answers.")
app.add_typer(watchlist_app, name="watchlist")
app.add_typer(cache_app, name="cache")

console = Console()  # results  -> stdout
err_console = Console(stderr=True)  # warnings/errors/progress -> stderr (keeps stdout clean)


@dataclass
class Options:
    """Global options, set once in `main` and handed to every command via ctx.obj."""

    use_cache: bool = True


def _version_callback(value: bool) -> None:
    # Typer calls this as soon as it sees --version; we print and stop.
    if value:
        typer.echo(f"repopulse {__version__}")
        raise typer.Exit()


@app.callback()
def main(
    ctx: typer.Context,
    version: bool = typer.Option(
        False,
        "--version",
        help="Show the version and exit.",
        callback=_version_callback,
        is_eager=True,  # handle --version before anything else
    ),
    no_cache: bool = typer.Option(
        False, "--no-cache", help="Ignore saved answers and ask GitHub again."
    ),
) -> None:
    """Check the health (the 'pulse') of GitHub repositories."""
    ctx.obj = Options(use_cache=not no_cache)


# Options shared by repo / compare / status. `Annotated` lets us define them once.
FormatOption = Annotated[
    OutputFormat,
    typer.Option("--format", "-f", case_sensitive=False, help="How to print the results."),
]
OutOption = Annotated[
    Path | None,
    typer.Option("--out", "-o", dir_okay=False, help="Write to this file instead of the screen."),
]


# ---------- shared helpers ----------


@contextmanager
def _friendly_errors() -> Iterator[None]:
    """Turn our own errors into a one-line message and the right exit code."""
    try:
        yield
    except RepopulseError as exc:
        err_console.print(f"[bold red]error:[/] {exc}")
        raise typer.Exit(code=exc.exit_code) from exc


def _run[T](coro: Coroutine[Any, Any, T]) -> T:
    """Run async code from a normal (sync) Typer command."""
    with _friendly_errors():
        return asyncio.run(coro)


def _parse_repo_ref(text: str) -> RepoRef:
    """Turn typed text into a RepoRef (bad input -> Typer usage error, exit code 2)."""
    try:
        return RepoRef.parse(text)
    except ValueError as exc:
        raise typer.BadParameter(str(exc)) from exc


def _load_settings() -> config.Settings:
    with _friendly_errors():
        return config.load_settings()


def _get_token() -> str | None:
    token = resolve_token()
    if token is None:
        err_console.print(
            "[yellow]warning:[/] no GitHub login found, using anonymous mode "
            "(60 requests/hour). Run `gh auth login` or set GITHUB_TOKEN."
        )
    return token


def _make_cache(ctx: typer.Context, settings: config.Settings) -> DiskCache | None:
    options: Options = ctx.obj
    if not options.use_cache or settings.cache_ttl_seconds == 0:
        return None
    return DiskCache(config.cache_dir(), settings.cache_ttl_seconds)


def _check_many(
    refs: list[RepoRef],
    settings: config.Settings,
    cache: DiskCache | None,
    concurrency: int,
) -> tuple[RunSummary, list[tuple[RepoRef, RepopulseError]]]:
    """Fetch and score many repos. Shared by `compare` and `status`."""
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
            _fetch_all(refs, token, cache, concurrency, on_done=lambda _: progress.advance(bar))
        )

    now = datetime.now(UTC)
    scored = [
        (r.snapshot, health.score(r.snapshot, now, settings.thresholds))
        for r in results
        if r.snapshot is not None
    ]
    errors = [(r.ref, r.error) for r in results if r.error is not None]
    for ref, error in errors:
        err_console.print(f"[bold red]✖ {ref}:[/] {error}")
    return build_run(scored, errors, now, settings.thresholds), errors


def _emit(run: RunSummary, fmt: OutputFormat, out: Path | None, *, detailed: bool) -> None:
    """Render the results in the chosen format and send them to the screen or a file."""
    output = RENDERERS[fmt].render(run, detailed=detailed)
    if out is None:
        if isinstance(output, str):
            typer.echo(output)  # plain text (JSON/Markdown): no colours, no line wrapping
        else:
            console.print(output)
        return
    try:
        with out.open("w", encoding="utf-8") as file:
            if isinstance(output, str):
                file.write(output + "\n")
            else:  # a Rich table into a file: wide enough, and without colour codes
                Console(file=file, width=120, color_system=None).print(output)
    except OSError as exc:
        err_console.print(f"[bold red]error:[/] could not write {out}: {exc.strerror}")
        raise typer.Exit(code=2) from exc
    err_console.print(f"[green]✔[/] Wrote {out}")


# ---------- commands ----------


@app.command()
def repo(
    ctx: typer.Context,
    ref: Annotated[
        RepoRef,
        typer.Argument(
            parser=_parse_repo_ref,
            metavar="OWNER/NAME",
            help="Repository, e.g. encode/httpx or a github.com URL.",
        ),
    ],
    fmt: FormatOption = OutputFormat.TABLE,
    out: OutOption = None,
) -> None:
    """Show a health snapshot of one repository."""
    settings = _load_settings()
    token = _get_token()
    snapshot = _run(_fetch_one(ref, token, _make_cache(ctx, settings)))
    now = datetime.now(UTC)  # read the clock once, here, and pass it down
    report = health.score(snapshot, now, settings.thresholds)
    run = build_run([(snapshot, report)], [], now, settings.thresholds)
    _emit(run, fmt, out, detailed=True)


@app.command()
def compare(
    ctx: typer.Context,
    repos: Annotated[
        list[str],
        typer.Argument(metavar="OWNER/NAME...", help="Repositories to compare."),
    ],
    concurrency: Annotated[
        int | None,
        typer.Option("--concurrency", "-c", min=1, max=32, help="Repos fetched at the same time."),
    ] = None,
    fmt: FormatOption = OutputFormat.TABLE,
    out: OutOption = None,
) -> None:
    """Compare several repositories side by side, healthiest first.

    Example: repopulse compare encode/httpx psf/requests aio-libs/aiohttp
    """
    refs = [_parse_repo_ref(text) for text in repos]
    settings = _load_settings()
    run, errors = _check_many(
        refs, settings, _make_cache(ctx, settings), concurrency or settings.max_concurrency
    )
    _emit(run, fmt, out, detailed=False)
    if errors:
        # Some repos could not be checked: tell scripts something went wrong.
        raise typer.Exit(code=max(error.exit_code for _, error in errors))


@app.command()
def status(
    ctx: typer.Context,
    fail_under: Annotated[
        int | None,
        typer.Option(
            "--fail-under",
            min=0,
            max=100,
            help="Exit with code 1 if any repo scores below this (handy in CI).",
        ),
    ] = None,
    fmt: FormatOption = OutputFormat.TABLE,
    out: OutOption = None,
) -> None:
    """Check every repository on your watchlist."""
    settings = _load_settings()
    if not settings.watchlist:
        err_console.print(
            "Your watchlist is empty. Add repos with: [bold]repopulse watchlist add OWNER/NAME[/]"
        )
        raise typer.Exit(code=2)

    refs = [RepoRef.parse(name) for name in settings.watchlist]  # already validated
    run, errors = _check_many(refs, settings, _make_cache(ctx, settings), settings.max_concurrency)
    _emit(run, fmt, out, detailed=False)
    if errors:
        raise typer.Exit(code=max(error.exit_code for _, error in errors))

    if fail_under is not None:
        below = [r for r in run.repos if r.score < fail_under]
        if below:
            names = ", ".join(f"{r.full_name} ({r.score})" for r in below)
            err_console.print(f"[bold red]✖ Below {fail_under}:[/] {names}")
            raise typer.Exit(code=1)
        err_console.print(f"[green]✔ Every repo scored {fail_under} or more.[/]")


# ---------- watchlist ----------


@watchlist_app.command("add")
def watchlist_add(
    repos: Annotated[list[str], typer.Argument(metavar="OWNER/NAME...")],
) -> None:
    """Add repositories to the watchlist."""
    refs = [_parse_repo_ref(text) for text in repos]
    with _friendly_errors():
        added = config.add_to_watchlist(refs)
    for ref in refs:
        if ref in added:
            console.print(f"[green]+[/] {ref}")
        else:
            console.print(f"[dim]= {ref} (already on the list)[/]")


@watchlist_app.command("remove")
def watchlist_remove(
    repos: Annotated[list[str], typer.Argument(metavar="OWNER/NAME...")],
) -> None:
    """Remove repositories from the watchlist."""
    refs = [_parse_repo_ref(text) for text in repos]
    with _friendly_errors():
        removed = config.remove_from_watchlist(refs)
    for ref in refs:
        if ref in removed:
            console.print(f"[red]-[/] {ref}")
        else:
            console.print(f"[dim]? {ref} (was not on the list)[/]")


@watchlist_app.command("show")
def watchlist_show() -> None:
    """List the repositories on the watchlist."""
    settings = _load_settings()
    if not settings.watchlist:
        console.print("The watchlist is empty.")
    for number, name in enumerate(settings.watchlist, start=1):
        console.print(f"{number:>3}. {name}")
    err_console.print(f"[dim]Saved in {config.config_file()}[/]")


# ---------- cache ----------


@cache_app.command("clear")
def cache_clear() -> None:
    """Delete all saved GitHub answers."""
    removed = DiskCache(config.cache_dir(), ttl_seconds=0).clear()
    console.print(f"Removed {removed} saved answer{'s' if removed != 1 else ''}.")


# ---------- async glue ----------


async def _fetch_one(ref: RepoRef, token: str | None, cache: DiskCache | None) -> Snapshot:
    # `async with` opens the client and guarantees it is closed afterwards.
    async with GitHubClient(token, cache=cache) as github:
        return await fetch_snapshot(github, ref)


async def _fetch_all(
    refs: list[RepoRef],
    token: str | None,
    cache: DiskCache | None,
    concurrency: int,
    on_done: Callable[[RepoRef], None],
) -> list[FetchResult]:
    async with GitHubClient(token, cache=cache) as github:
        return await fetch_many(github, refs, max_concurrency=concurrency, on_done=on_done)
