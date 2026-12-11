"""The results of a run as plain data, ready for any output format.

Pipeline:  Snapshot (raw GitHub data) + HealthReport (verdict)  ->  RepoSummary  ->  renderer

Every output format (table, JSON, Markdown) reads the same RunSummary, so they can never
disagree with each other. The JSON output is simply this model serialised, which makes it
a stable, documented shape that other programs can rely on.
"""

from datetime import datetime

from pydantic import BaseModel

from repopulse import __version__
from repopulse.errors import RepopulseError
from repopulse.health import HealthReport, Thresholds, count_stale_prs
from repopulse.models import RepoRef, Snapshot


class FindingSummary(BaseModel):
    level: str  # good / warn / bad
    message: str
    penalty: int


class ReleaseSummary(BaseModel):
    tag: str
    published_at: datetime | None
    url: str


class CISummary(BaseModel):
    conclusion: str | None  # None = still running
    url: str


class RepoSummary(BaseModel):
    full_name: str
    url: str
    description: str | None
    score: int
    archived: bool
    stars: int
    forks: int
    open_issues: int | None  # None if there were too many PRs to count issues exactly
    open_prs: int
    open_prs_capped: bool
    stale_prs: int
    default_branch: str
    license: str | None
    pushed_at: datetime | None
    latest_release: ReleaseSummary | None
    ci: CISummary | None
    findings: list[FindingSummary]


class ErrorSummary(BaseModel):
    repo: str
    error: str


class RunSummary(BaseModel):
    tool: str = f"repopulse {__version__}"
    generated_at: datetime
    repos: list[RepoSummary]  # healthiest first
    errors: list[ErrorSummary] = []


def summarize(
    snap: Snapshot, report: HealthReport, now: datetime, thresholds: Thresholds
) -> RepoSummary:
    repo = snap.repo
    release = snap.latest_release
    run = snap.latest_ci_run
    return RepoSummary(
        full_name=repo.full_name,
        url=repo.html_url,
        description=repo.description,
        score=report.score,
        archived=report.archived,
        stars=repo.stars,
        forks=repo.forks,
        open_issues=snap.open_issues,
        open_prs=len(snap.open_prs),
        open_prs_capped=snap.open_prs_capped,
        stale_prs=count_stale_prs(snap, now, thresholds),
        default_branch=repo.default_branch,
        license=(repo.license.spdx_id or repo.license.name) if repo.license else None,
        pushed_at=repo.pushed_at,
        latest_release=(
            ReleaseSummary(
                tag=release.tag_name, published_at=release.published_at, url=release.html_url
            )
            if release
            else None
        ),
        ci=CISummary(conclusion=run.conclusion, url=run.html_url) if run else None,
        findings=[
            FindingSummary(level=f.level.value, message=f.message, penalty=f.penalty)
            for f in report.findings
        ],
    )


def build_run(
    scored: list[tuple[Snapshot, HealthReport]],
    errors: list[tuple[RepoRef, RepopulseError]],
    now: datetime,
    thresholds: Thresholds,
) -> RunSummary:
    ranked = sorted(scored, key=lambda pair: pair[1], reverse=True)  # uses HealthReport.__lt__
    return RunSummary(
        generated_at=now,
        repos=[summarize(snap, report, now, thresholds) for snap, report in ranked],
        errors=[ErrorSummary(repo=str(ref), error=str(err)) for ref, err in errors],
    )
