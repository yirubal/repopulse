"""The "judge": turns a Snapshot into a score out of 100 and a list of findings.

Everything here is a *pure function*: no network, no files, no clock. The current
time is passed in as `now`. That makes every rule easy to test with made-up data.

How scoring works: start at 100, each rule may subtract a penalty, clamp to 0..100.
"""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from functools import total_ordering

from repopulse.models import Snapshot


class Level(StrEnum):
    GOOD = "good"
    WARN = "warn"
    BAD = "bad"


@dataclass(frozen=True)
class Finding:
    level: Level
    message: str
    penalty: int = 0


@dataclass(frozen=True)
class Thresholds:
    """The numbers that decide what counts as "stale". Configurable later (M4)."""

    stale_pr_days: int = 14
    inactive_days: int = 180
    release_stale_days: int = 365


@total_ordering  # we define == and <, Python fills in <=, >, >=
@dataclass(frozen=True, eq=False)
class HealthReport:
    full_name: str
    score: int
    findings: tuple[Finding, ...]
    archived: bool = False

    def __eq__(self, other: object) -> bool:
        if not isinstance(other, HealthReport):
            return NotImplemented
        return (self.score, self.full_name) == (other.score, other.full_name)

    def __lt__(self, other: object) -> bool:
        # Lower score sorts first; ties are broken alphabetically so order is stable.
        if not isinstance(other, HealthReport):
            return NotImplemented
        return (self.score, self.full_name) < (other.score, other.full_name)

    def __hash__(self) -> int:
        return hash((self.score, self.full_name))


Rule = Callable[[Snapshot, datetime, Thresholds], list[Finding]]


def _days_since(moment: datetime, now: datetime) -> int:
    return (now - moment).days


def _days(count: int) -> str:
    """'1 day', '2 days' (and 'today' for 0)."""
    if count == 0:
        return "today"
    return f"{count} day{'s' if count != 1 else ''}"


def _ago(count: int) -> str:
    return "today" if count == 0 else f"{_days(count)} ago"


def check_activity(snap: Snapshot, now: datetime, t: Thresholds) -> list[Finding]:
    pushed = snap.repo.pushed_at
    if pushed is None:
        return [Finding(Level.BAD, "Nothing has ever been pushed", 30)]
    days = _days_since(pushed, now)
    if days > t.inactive_days:
        return [Finding(Level.BAD, f"No pushes for {_days(days)}", 30)]
    if days > t.inactive_days // 2:
        return [Finding(Level.WARN, f"Last push was {_ago(days)}", 10)]
    return [Finding(Level.GOOD, f"Active: last push {_ago(days)}")]


def check_release(snap: Snapshot, now: datetime, t: Thresholds) -> list[Finding]:
    release = snap.latest_release
    if release is None or release.published_at is None:
        return [Finding(Level.WARN, "No releases published", 10)]
    days = _days_since(release.published_at, now)
    if days > t.release_stale_days:
        return [Finding(Level.WARN, f"Latest release {release.tag_name} is {_days(days)} old", 15)]
    return [Finding(Level.GOOD, f"Recent release: {release.tag_name} ({_ago(days)})")]


def count_stale_prs(snap: Snapshot, now: datetime, t: Thresholds) -> int:
    """Open, non-draft PRs nobody has touched for more than `stale_pr_days`."""
    # Draft PRs are work in progress, so nobody is "ignoring" them.
    return sum(
        1
        for pr in snap.open_prs
        if not pr.draft and _days_since(pr.updated_at, now) > t.stale_pr_days
    )


def check_stale_prs(snap: Snapshot, now: datetime, t: Thresholds) -> list[Finding]:
    count = count_stale_prs(snap, now, t)
    if count == 0:
        return [Finding(Level.GOOD, "No stale pull requests")]
    level = Level.WARN if count < 5 else Level.BAD
    message = (
        f"{count} pull request{'s' if count != 1 else ''} untouched for {t.stale_pr_days}+ days"
    )
    return [Finding(level, message, min(25, 3 * count))]


CI_FAILED = {"failure", "timed_out", "startup_failure"}


def check_ci(snap: Snapshot, now: datetime, t: Thresholds) -> list[Finding]:
    run = snap.latest_ci_run
    branch = snap.repo.default_branch
    if run is None:
        return [Finding(Level.WARN, f"No CI runs found on {branch}", 5)]
    if run.conclusion == "success":
        return [Finding(Level.GOOD, f"CI passing on {branch}")]
    if run.conclusion is None:
        return [Finding(Level.GOOD, f"CI running on {branch}")]
    if run.conclusion in CI_FAILED:
        return [Finding(Level.BAD, f"CI failing on {branch}", 25)]
    return [Finding(Level.WARN, f"Last CI run on {branch} was {run.conclusion}", 5)]


def check_license(snap: Snapshot, now: datetime, t: Thresholds) -> list[Finding]:
    if snap.repo.license is None:
        return [Finding(Level.WARN, "No license: legally unsafe to reuse", 5)]
    return []


RULES: tuple[Rule, ...] = (check_activity, check_release, check_stale_prs, check_ci, check_license)


def score(snap: Snapshot, now: datetime, thresholds: Thresholds | None = None) -> HealthReport:
    """Run every rule and add up the penalties."""
    t = thresholds or Thresholds()
    name = snap.repo.full_name
    if snap.repo.archived:
        archived = Finding(Level.BAD, "Archived: read-only, no longer maintained", 100)
        return HealthReport(name, 0, (archived,), archived=True)

    findings = tuple(finding for rule in RULES for finding in rule(snap, now, t))
    total = 100 - sum(f.penalty for f in findings)
    return HealthReport(name, max(0, min(100, total)), findings)
