"""The "presenter": turns our data into something nice to look at in the terminal."""

from datetime import datetime

from rich.console import Group
from rich.panel import Panel
from rich.table import Table
from rich.text import Text

from repopulse.health import HealthReport, Level
from repopulse.models import Snapshot

_ICONS = {Level.GOOD: "[green]✔[/]", Level.WARN: "[yellow]⚠[/]", Level.BAD: "[red]✖[/]"}


def time_ago(moment: datetime | None, now: datetime) -> str:
    """Human-friendly age, e.g. '3 days ago'. `now` is passed in so tests are predictable."""
    if moment is None:
        return "never"
    seconds = int((now - moment).total_seconds())
    units = (
        ("year", 365 * 86400),
        ("month", 30 * 86400),
        ("day", 86400),
        ("hour", 3600),
        ("minute", 60),
    )
    for unit, size in units:
        if seconds >= size:
            count = seconds // size
            return f"{count} {unit}{'s' if count != 1 else ''} ago"
    return "just now"


def score_style(score: int) -> str:
    """Traffic-light colour for a score."""
    if score >= 80:
        return "bold green"
    if score >= 50:
        return "bold yellow"
    return "bold red"


def snapshot_view(snap: Snapshot, report: HealthReport, now: datetime) -> Panel:
    """A boxed summary of one repository: facts on top, score and findings below."""
    repo = snap.repo
    facts = Table.grid(padding=(0, 2))
    facts.add_column(style="bold cyan", justify="right")
    facts.add_column()

    if repo.description:
        facts.add_row("About", repo.description)
    facts.add_row("Stars", f"{repo.stars:,}")
    facts.add_row("Forks", f"{repo.forks:,}")
    issues = snap.open_issues
    facts.add_row("Open issues", f"{issues:,}" if issues is not None else "unknown")
    prs = f"{len(snap.open_prs):,}{'+' if snap.open_prs_capped else ''}"
    facts.add_row("Open PRs", prs)
    facts.add_row("Last push", time_ago(repo.pushed_at, now))
    release = snap.latest_release
    facts.add_row(
        "Latest release",
        f"{release.tag_name} ({time_ago(release.published_at, now)})" if release else "none",
    )
    facts.add_row("Default branch", repo.default_branch)
    facts.add_row("License", repo.license.spdx_id or repo.license.name if repo.license else "none")

    score_line = Text.assemble(
        ("Health score: ", "bold"), (f"{report.score}/100", score_style(report.score))
    )
    findings = Table.grid(padding=(0, 1))
    for finding in report.findings:
        findings.add_row(_ICONS[finding.level], finding.message)

    return Panel(
        Group(facts, Text(), score_line, findings),
        title=f"[bold]{repo.full_name}[/]",
        subtitle=repo.html_url,
        expand=False,
    )
