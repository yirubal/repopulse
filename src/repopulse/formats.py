"""Output formats: the same RunSummary, printed three different ways.

Each format is a small class with a `render(run, detailed)` method. They all follow
the `Renderer` *Protocol*: any class with a matching `render` method counts as a
Renderer; no inheritance needed (this is "structural typing", checked by mypy).
"""

from enum import StrEnum
from typing import Protocol

from rich.console import Group, RenderableType

from repopulse import render
from repopulse.health import CI_FAILED
from repopulse.summary import CISummary, RepoSummary, RunSummary


class OutputFormat(StrEnum):
    TABLE = "table"
    JSON = "json"
    MARKDOWN = "markdown"


class Renderer(Protocol):
    def render(self, run: RunSummary, *, detailed: bool) -> RenderableType:
        """`detailed=True` for one repo (`repopulse repo`), False for a list of repos."""
        ...


class TableRenderer:
    """Coloured boxes and tables for humans in a terminal."""

    def render(self, run: RunSummary, *, detailed: bool) -> RenderableType:
        if detailed:
            return Group(*(render.repo_panel(repo, run.generated_at) for repo in run.repos))
        return render.compare_table(run.repos, run.generated_at)


class JsonRenderer:
    """Machine-readable output for scripts, e.g. `repopulse status -f json | jq`."""

    def render(self, run: RunSummary, *, detailed: bool) -> str:
        return run.model_dump_json(indent=2)  # same shape for one repo or many


_MD_LEVEL = {"good": "✅", "warn": "⚠️", "bad": "❌"}


def _md_escape(text: str) -> str:
    """A `|` inside a table cell would start a new column, so escape it."""
    return text.replace("|", "\\|")


def _md_score(score: int) -> str:
    dot = "🟢" if score >= 80 else "🟡" if score >= 50 else "🔴"
    return f"{dot} {score}"


def _md_ci(ci: CISummary | None) -> str:
    if ci is None:
        return "–"
    if ci.conclusion == "success":
        return "✅"
    if ci.conclusion is None:
        return "⏳"
    return "❌" if ci.conclusion in CI_FAILED else ci.conclusion


class MarkdownRenderer:
    """A report to paste into a README, a GitHub issue or Slack."""

    def render(self, run: RunSummary, *, detailed: bool) -> str:
        now = run.generated_at
        lines = [
            "# Repository health",
            "",
            f"_Generated {now:%Y-%m-%d %H:%M} UTC by {run.tool}_",
            "",
        ]
        if run.repos:
            lines += [
                "| # | Repo | Score | Stars | Pushed | Release | Open PRs | Stale PRs | CI |",
                "|--:|---|--:|--:|--:|--:|--:|--:|:-:|",
            ]
            for rank, repo in enumerate(run.repos, start=1):
                release = repo.latest_release
                score = "archived" if repo.archived else _md_score(repo.score)
                lines.append(
                    f"| {rank} | [{repo.full_name}]({repo.url}) | {score} | {repo.stars:,} "
                    f"| {render.short_age(repo.pushed_at, now)} "
                    f"| {render.short_age(release.published_at, now) if release else 'none'} "
                    f"| {repo.open_prs:,}{'+' if repo.open_prs_capped else ''} "
                    f"| {repo.stale_prs} | {_md_ci(repo.ci)} |"
                )
            lines.append("")
            for repo in run.repos:
                lines += self._details(repo)
        if run.errors:
            lines += ["## Could not check", ""]
            lines += [f"- `{e.repo}`: {_md_escape(e.error)}" for e in run.errors]
            lines.append("")
        return "\n".join(lines)

    @staticmethod
    def _details(repo: RepoSummary) -> list[str]:
        lines = [f"## {repo.full_name}: {repo.score}/100", ""]
        if repo.description:
            lines += [f"> {repo.description}", ""]
        lines += [f"- {_MD_LEVEL[f.level]} {_md_escape(f.message)}" for f in repo.findings]
        lines.append("")
        return lines


RENDERERS: dict[OutputFormat, Renderer] = {
    OutputFormat.TABLE: TableRenderer(),
    OutputFormat.JSON: JsonRenderer(),
    OutputFormat.MARKDOWN: MarkdownRenderer(),
}
