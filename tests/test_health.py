from datetime import timedelta

import pytest

from repopulse.health import (
    HealthReport,
    Level,
    Thresholds,
    check_activity,
    check_ci,
    check_license,
    check_release,
    check_stale_prs,
    score,
)
from repopulse.models import PullRequest, Release, WorkflowRun
from tests.conftest import NOW, make_repo, make_snapshot


def days_ago(days: int) -> str:
    return (NOW - timedelta(days=days)).isoformat()


def pr(number: int, updated_days_ago: int, draft: bool = False) -> PullRequest:
    return PullRequest(
        number=number,
        title=f"PR {number}",
        updated_at=NOW - timedelta(days=updated_days_ago),
        draft=draft,
        html_url=f"https://github.com/acme/widget/pull/{number}",
    )


def run(conclusion: str | None) -> WorkflowRun:
    return WorkflowRun(conclusion=conclusion, html_url="https://x", created_at=NOW)


T = Thresholds()  # defaults: stale PR 14d, inactive 180d, release 365d


@pytest.mark.parametrize(
    ("pushed_days_ago", "level", "penalty"),
    [(1, Level.GOOD, 0), (100, Level.WARN, 10), (200, Level.BAD, 30)],
)
def test_activity(pushed_days_ago: int, level: Level, penalty: int) -> None:
    snap = make_snapshot(repo=make_repo(pushed_at=days_ago(pushed_days_ago)))
    [finding] = check_activity(snap, NOW, T)
    assert (finding.level, finding.penalty) == (level, penalty)


def test_activity_never_pushed() -> None:
    [finding] = check_activity(make_snapshot(repo=make_repo(pushed_at=None)), NOW, T)
    assert finding.level is Level.BAD


@pytest.mark.parametrize(
    ("release_days_ago", "level", "penalty"),
    [(None, Level.WARN, 10), (30, Level.GOOD, 0), (400, Level.WARN, 15)],
)
def test_release(release_days_ago: int | None, level: Level, penalty: int) -> None:
    release = (
        None
        if release_days_ago is None
        else Release(
            tag_name="v1.0",
            published_at=NOW - timedelta(days=release_days_ago),
            html_url="https://x",
        )
    )
    [finding] = check_release(make_snapshot(release=release), NOW, T)
    assert (finding.level, finding.penalty) == (level, penalty)


def test_stale_prs_ignores_fresh_and_draft() -> None:
    prs = [pr(1, updated_days_ago=2), pr(2, updated_days_ago=60, draft=True)]
    [finding] = check_stale_prs(make_snapshot(prs=prs), NOW, T)
    assert finding.level is Level.GOOD


@pytest.mark.parametrize(
    ("stale_count", "level", "penalty"),
    [(1, Level.WARN, 3), (4, Level.WARN, 12), (5, Level.BAD, 15), (20, Level.BAD, 25)],
)
def test_stale_prs_penalty_grows_then_caps(stale_count: int, level: Level, penalty: int) -> None:
    prs = [pr(n, updated_days_ago=30) for n in range(stale_count)]
    [finding] = check_stale_prs(make_snapshot(prs=prs), NOW, T)
    assert (finding.level, finding.penalty) == (level, penalty)


@pytest.mark.parametrize(
    ("conclusion", "level", "penalty"),
    [
        ("success", Level.GOOD, 0),
        (None, Level.GOOD, 0),  # still running
        ("failure", Level.BAD, 25),
        ("timed_out", Level.BAD, 25),
        ("cancelled", Level.WARN, 5),
    ],
)
def test_ci(conclusion: str | None, level: Level, penalty: int) -> None:
    [finding] = check_ci(make_snapshot(ci=run(conclusion)), NOW, T)
    assert (finding.level, finding.penalty) == (level, penalty)


def test_ci_missing() -> None:
    [finding] = check_ci(make_snapshot(ci=None), NOW, T)
    assert (finding.level, finding.penalty) == (Level.WARN, 5)


def test_license() -> None:
    assert check_license(make_snapshot(), NOW, T) == []
    [finding] = check_license(make_snapshot(repo=make_repo(license=None)), NOW, T)
    assert finding.level is Level.WARN


def test_perfect_repo_scores_100() -> None:
    release = Release(tag_name="v1", published_at=NOW, html_url="https://x")
    report = score(make_snapshot(release=release, ci=run("success")), NOW)
    assert report.score == 100
    assert all(f.level is Level.GOOD for f in report.findings)


def test_everything_wrong_scores_5() -> None:
    # 30 (inactive) + 10 (no release) + 25 (stale PRs, capped) + 25 (CI failing) + 5 (license)
    snap = make_snapshot(
        repo=make_repo(pushed_at=days_ago(999), license=None),
        prs=[pr(n, 99) for n in range(30)],
        ci=run("failure"),
    )
    assert score(snap, NOW).score == 5


def test_archived_short_circuits() -> None:
    report = score(make_snapshot(repo=make_repo(archived=True)), NOW)
    assert report.archived and report.score == 0
    assert len(report.findings) == 1


def test_custom_thresholds_change_the_verdict() -> None:
    snap = make_snapshot(prs=[pr(1, updated_days_ago=5)])
    [finding] = check_stale_prs(snap, NOW, Thresholds(stale_pr_days=3))
    assert finding.level is Level.WARN


def test_reports_sort_worst_first() -> None:
    reports = [HealthReport("b", 90, ()), HealthReport("a", 40, ()), HealthReport("c", 90, ())]
    assert [r.full_name for r in sorted(reports)] == ["a", "b", "c"]
    assert HealthReport("x", 50, ()) <= HealthReport("x", 50, ())


@pytest.mark.parametrize(
    ("pushed_days_ago", "text"),
    [(0, "last push today"), (1, "last push 1 day ago"), (5, "last push 5 days ago")],
)
def test_messages_use_correct_plurals(pushed_days_ago: int, text: str) -> None:
    snap = make_snapshot(repo=make_repo(pushed_at=days_ago(pushed_days_ago)))
    [finding] = check_activity(snap, NOW, T)
    assert text in finding.message
