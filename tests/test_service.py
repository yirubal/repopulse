import httpx
import pytest
import respx

from repopulse.errors import GitHubAPIError
from repopulse.github import GitHubClient
from repopulse.models import RepoRef
from repopulse.service import fetch_snapshot
from tests.conftest import REPO_PATH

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
