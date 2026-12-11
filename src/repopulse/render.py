"""The "presenter": turns our data into something nice to look at in the terminal."""

from datetime import datetime

from rich.console import Group
from rich.panel import Panel
from rich.table import Table
from rich.text import Text

from repopulse.health import HealthReport, Level, Thresholds, count_stale_prs
from repopulse.models import Snapshot, WorkflowRun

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


def short_age(moment: datetime | None, now: datetime) -> str:
    """Compact age for tables, e.g. '9h', '3d', '2mo', '1y' (like `docker ps`)."""
    if moment is None:
        return "–"
    seconds = int((now - moment).total_seconds())
    for suffix, size in (("y", 365 * 86400), ("mo", 30 * 86400), ("d", 86400), ("h", 3600)):
        if seconds >= size:
            return f"{seconds // size}{suffix}"
    return "now"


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


def ci_cell(run: WorkflowRun | None) -> str:
    if run is None:
        return "[dim]?[/]"
    if run.conclusion == "success":
        return "[green]✔[/]"
    if run.conclusion is None:
        return "[cyan]…[/]"  # still running
    if run.conclusion in {"failure", "timed_out", "startup_failure"}:
        return "[red]✖[/]"
    return f"[yellow]{run.conclusion}[/]"


def compare_table(
    scored: list[tuple[Snapshot, HealthReport]],
    now: datetime,
    thresholds: Thresholds | None = None,
) -> Table:
    """One row per repo, healthiest first. `scored` holds (snapshot, report) pairs."""
    t = thresholds or Thresholds()
    table = Table(title="Repository health", title_justify="left")
    table.add_column("#", justify="right", style="dim")
    table.add_column("Repo", style="bold", no_wrap=True)  # never split a repo name
    table.add_column("Score", justify="right")
    table.add_column("Stars", justify="right")
    table.add_column("Pushed", justify="right")
    table.add_column("Release", justify="right")
    table.add_column("Open PRs", justify="right")
    table.add_column("Stale PRs", justify="right")
    table.add_column("CI", justify="center")

    ranked = sorted(scored, key=lambda pair: pair[1], reverse=True)  # uses HealthReport.__lt__
    for rank, (snap, report) in enumerate(ranked, start=1):
        if report.archived:
            score = "[bold red]archived[/]"
        else:
            score = f"[{score_style(report.score)}]{report.score}[/]"
        release = snap.latest_release
        stale = count_stale_prs(snap, now, t)
        table.add_row(
            str(rank),
            snap.repo.full_name,
            score,
            f"{snap.repo.stars:,}",
            short_age(snap.repo.pushed_at, now),
            short_age(release.published_at, now) if release else "[dim]none[/]",
            f"{len(snap.open_prs):,}{'+' if snap.open_prs_capped else ''}",
            f"[yellow]{stale}[/]" if stale else "0",
            ci_cell(snap.latest_ci_run),
        )
    return table
