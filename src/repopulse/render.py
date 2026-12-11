"""The "presenter": turns our data into something nice to look at in the terminal."""

from datetime import datetime

from rich.panel import Panel
from rich.table import Table

from repopulse.models import Repo


def time_ago(moment: datetime | None, now: datetime) -> str:
    """Human-friendly age, e.g. '3 days ago'. `now` is passed in so tests are predictable."""
    if moment is None:
        return "never"
    seconds = int((now - moment).total_seconds())
    for unit, size in (
        ("year", 365 * 86400),
        ("month", 30 * 86400),
        ("day", 86400),
        ("hour", 3600),
        ("minute", 60),
    ):
        if seconds >= size:
            count = seconds // size
            return f"{count} {unit}{'s' if count != 1 else ''} ago"
    return "just now"


def repo_panel(repo: Repo, now: datetime) -> Panel:
    """A boxed summary of one repository."""
    grid = Table.grid(padding=(0, 2))
    grid.add_column(style="bold cyan", justify="right")
    grid.add_column()

    if repo.description:
        grid.add_row("About", repo.description)
    grid.add_row("Stars", f"{repo.stars:,}")
    grid.add_row("Forks", f"{repo.forks:,}")
    grid.add_row("Open issues + PRs", f"{repo.open_issues_and_prs:,}")
    grid.add_row("Last push", time_ago(repo.pushed_at, now))
    grid.add_row("Default branch", repo.default_branch)
    grid.add_row("License", repo.license.spdx_id or repo.license.name if repo.license else "none")
    if repo.archived:
        grid.add_row("Status", "[bold red]ARCHIVED (read-only, no longer maintained)[/]")

    return Panel(grid, title=f"[bold]{repo.full_name}[/]", subtitle=repo.html_url, expand=False)
