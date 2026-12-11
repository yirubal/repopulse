import asyncio

import httpx
import pytest
import respx

from repopulse import service
from repopulse.errors import GitHubAPIError, RepoNotFoundError
from repopulse.github import GitHubClient
from repopulse.models import RepoRef, Snapshot
from repopulse.service import fetch_snapshot
from tests.conftest import REPO_PATH, make_repo, make_snapshot

REF = RepoRef.parse("encode/httpx")


async def test_fetch_snapshot_combines_all_endpoints(github_api: respx.MockRouter) -> None:
    async with GitHubClient() as github:
        snap = await fetch_snapshot(github, REF)
    assert snap.repo.full_name == "encode/httpx"
    assert snap.latest_release is not None
    assert snap.latest_ci_run is not None
    assert snap.open_issues == snap.repo.open_issues_and_prs - len(snap.open_prs)
    # the CI request asked for the repo's real default branch, and push events only
    runs_request = github_api.routes[3].calls.last.request
    assert runs_request.url.params["branch"] == snap.repo.default_branch
    assert runs_request.url.params["event"] == "push"


async def test_one_failing_subtask_raises_a_normal_error(github_api: respx.MockRouter) -> None:
    github_api.get(path=f"{REPO_PATH}/pulls").mock(return_value=httpx.Response(500))
    async with GitHubClient() as github:
        with pytest.raises(GitHubAPIError):  # not an ExceptionGroup
            await fetch_snapshot(github, REF)


async def test_no_release_and_no_ci_are_fine(github_api: respx.MockRouter) -> None:
    github_api.get(path=f"{REPO_PATH}/releases/latest").mock(return_value=httpx.Response(404))
    github_api.get(path=f"{REPO_PATH}/actions/runs").mock(
        return_value=httpx.Response(200, json={"total_count": 0, "workflow_runs": []})
    )
    async with GitHubClient() as github:
        snap = await fetch_snapshot(github, REF)
    assert snap.latest_release is None
    assert snap.latest_ci_run is None


# ---- fetch_many: we replace fetch_snapshot with a fake so these tests are about
# ---- concurrency and error handling only, not HTTP.


def _refs(*names: str) -> list[RepoRef]:
    return [RepoRef.parse(n) for n in names]


async def test_fetch_many_keeps_order_and_isolates_failures(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def fake(github: object, ref: RepoRef) -> Snapshot:
        if ref.name == "missing":
            raise RepoNotFoundError("nope")
        await asyncio.sleep(0.01 if ref.name == "slow" else 0)
        return make_snapshot(repo=make_repo(full_name=str(ref)))

    monkeypatch.setattr(service, "fetch_snapshot", fake)
    done: list[str] = []
    results = await service.fetch_many(
        object(),  # type: ignore[arg-type]  # the fake never uses it
        _refs("a/slow", "a/missing", "a/fast"),
        on_done=lambda ref: done.append(str(ref)),
    )
    assert [str(r.ref) for r in results] == ["a/slow", "a/missing", "a/fast"]  # input order
    assert results[0].snapshot is not None and results[2].snapshot is not None
    assert isinstance(results[1].error, RepoNotFoundError)
    assert sorted(done) == ["a/fast", "a/missing", "a/slow"]  # progress called for every repo


async def test_fetch_many_removes_duplicates(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[str] = []

    async def fake(github: object, ref: RepoRef) -> Snapshot:
        calls.append(str(ref))
        return make_snapshot()

    monkeypatch.setattr(service, "fetch_snapshot", fake)
    refs = _refs("a/x", "https://github.com/a/x", "a/y")
    results = await service.fetch_many(object(), refs)  # type: ignore[arg-type]
    assert len(results) == 2
    assert sorted(calls) == ["a/x", "a/y"]


async def test_fetch_many_respects_concurrency_limit(monkeypatch: pytest.MonkeyPatch) -> None:
    in_flight = 0
    peak = 0

    async def fake(github: object, ref: RepoRef) -> Snapshot:
        nonlocal in_flight, peak
        in_flight += 1
        peak = max(peak, in_flight)
        await asyncio.sleep(0.01)
        in_flight -= 1
        return make_snapshot()

    monkeypatch.setattr(service, "fetch_snapshot", fake)
    refs = _refs(*(f"org/repo{i}" for i in range(10)))
    await service.fetch_many(object(), refs, max_concurrency=3)  # type: ignore[arg-type]
    assert peak == 3
